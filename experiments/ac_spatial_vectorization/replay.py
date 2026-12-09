"""One supervised, separately authorized observer replay of large-surplus attempt 45."""

from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from time import monotonic, perf_counter, sleep
from unittest.mock import patch

import numpy as np

from . import binding, run, worker


PACKAGE = f"{run.PACKAGE}.replay"
HISTORICAL = run.RESULTS / "benchmark_001_continuation_001"
HISTORICAL_DIGEST = "7eafafe86d638592a5e9bba054389d51f3595d0611ba819c737705592490bdd7"
ATTEMPT = "attempt-000045"
ID = "solve:large-surplus:1:batched"
REPLAY_FILES = ("replay.py", "replay_analysis.py", "REPLAY.md")
ANCHOR_FILES = ("request.json", "completion.json", "supervision.json", "worker.log")
TRACE_FILES = ("iterates.f64", "iterations.jsonl", "returned.npy")
MARGINS = dict(cost=0.01, additional_ens_mwh=1e-6, curtailment_mwh=1.0)
TRACE_BYTES = 3 * 1024**3
HEADROOM_BYTES = 64 * 1024**2


def historical():
    digest = run.sha256_path(HISTORICAL / "binding.json")
    if digest != HISTORICAL_DIGEST:
        raise ValueError("Historical binding differs")
    old = run.read(HISTORICAL / "binding.json")
    unit, = (u for u in old["work"] if u["id"] == ID)
    directory = HISTORICAL / "attempts" / ATTEMPT
    if run.read(directory / "request.json") != dict(**unit, ordinal=45, binding_sha256=digest):
        raise ValueError("Historical attempt identity differs")
    endpoint = run.check_publication(directory, "solve")
    check_supervision(directory)
    if endpoint["outcome"] != "accepted":
        raise ValueError("Historical solve was not accepted")
    anchor = dict(binding_sha256=digest, attempt=ATTEMPT,
                  files={name: run.sha256_path(directory / name) for name in ANCHOR_FILES})
    return old, unit, directory, endpoint, anchor


def check_supervision(directory):
    sup = run.read(directory / "supervision.json")
    if (sup["disposition"] != "exited" or sup["returncode"] != 0 or sup["samples"] <= 0
            or sup.get("child_reaped") is not True):
        raise ValueError(f"No verified supervised exit: {directory.name}")


def replay_files():
    return {name: run.sha256_path(run.HERE / name) for name in REPLAY_FILES}


def protocol(old, unit, anchor, *, files=None):
    return dict(schema=1, historical=anchor, settings=old["settings"], work=[unit],
                margins=MARGINS, trace_bytes=TRACE_BYTES, replay_files=replay_files() if files is None else files)


def validate(bound):
    old, unit, directory, endpoint, anchor = historical()
    if bound != protocol(old, unit, anchor):
        raise ValueError("Replay policy, harness, or historical evidence changed")
    binding.verify_context(HISTORICAL, old)
    return old, directory, endpoint


def validate_archive(bound):
    """Validate the frozen scientific context without requiring the launch environment."""
    old, unit, directory, endpoint, anchor = historical()
    recorded = bound["replay_files"]
    if set(recorded) != set(REPLAY_FILES) or bound != protocol(old, unit, anchor, files=recorded):
        raise ValueError("Replay archive policy or historical evidence differs")
    binding.verify_harness(old["harness"])
    snapshot = HISTORICAL / "sources/batched"
    actual = {p.relative_to(snapshot).as_posix(): run.sha256_path(p)
              for p in (snapshot / "src/cvxopf").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    if actual != old["source_hashes"]["batched"]:
        raise ValueError("Archived batched model source differs")
    return old, directory, endpoint


def build_historical(old, endpoint):
    source = HISTORICAL / "sources/batched/src/cvxopf/ac_problem.py"
    actual = Path(worker.ac_problem.__file__).resolve()
    if actual != source.resolve() or run.sha256_path(actual) != old["source_hashes"]["batched"]["src/cvxopf/ac_problem.py"]:
        raise ValueError("Replay did not import the frozen batched model")
    _, metadata, kwargs = worker.fixture_inputs("large-surplus", HISTORICAL / "case500.m")
    if (metadata != endpoint["evidence"]["fixture"] or
            worker.e3.input_digest(kwargs) != old["fixtures"]["large-surplus"]["input_sha256"]):
        raise ValueError("Replay fixture or inputs differ")
    build = worker.build_model(kwargs)
    start = worker.named_start(build)
    if worker.e3.input_digest(start) != old["fixtures"]["large-surplus"]["named_start_sha256"]:
        raise ValueError("Replay physical start differs")
    return build, start, kwargs


def layout_key(layout):
    # CVXPY's process-local variable IDs and generated names are not identities.
    return [(tuple(row["shape"]), row["start"], row["stop"]) for row in layout]


def compare_handoff(actual, expected):
    if (layout_key(actual["full_canonical_layout"]) != layout_key(expected["full_canonical_layout"]) or
            not np.array_equal(actual["x0"], expected["x0"]) or
            actual["native_add_options"] != expected["native_add_options"] or
            actual["explicit_adapter_options"] != expected["explicit_adapter_options"] or
            any(not np.array_equal(actual["fixed"][k], expected["fixed"][k])
                for k in ("free", "fixed", "values"))):
        raise ValueError("Replay native handoff differs from attempt 45")


def trace_checksums(directory):
    digests = {}
    for name in TRACE_FILES:
        with (directory / name).open("rb") as stream:
            digests[name] = file_digest(stream, "sha256").hexdigest()
    return digests


class Trace:
    """Stream fixed-width little-endian primals; a missing primal still gets a row."""

    def __init__(self, vectors, rows, n, limit):
        self.vectors, self.rows, self.n, self.limit = vectors, rows, n, limit
        self.seq = self.offset = self.missing = 0
        self.capture_seconds = 0.

    def record(self, native, elapsed, phase, iteration, objective, inf_pr, inf_du):
        began = perf_counter()
        offset, reason = None, None
        if self.offset + self.n * 8 > self.limit:
            reason = "trace_byte_limit"
        else:
            point = native.get_current_iterate(scaled=False)
            vector = np.asarray(point["x"], dtype="<f8") if point is not None else None
            if vector is None or vector.shape != (self.n,) or not np.isfinite(vector).all():
                reason = "primal_unavailable"
            else:
                vector.tofile(self.vectors)
                offset = self.offset
                self.offset += self.n * 8
        row = dict(seq=self.seq, phase=int(phase), iteration=int(iteration), elapsed=elapsed,
                   offset=offset, missing=reason, **{key: float(value) if np.isfinite(value) else None
                   for key, value in (("native_objective", objective), ("inf_pr", inf_pr), ("inf_du", inf_du))})
        print(json.dumps(row, allow_nan=False), file=self.rows, flush=True)
        self.seq += 1
        self.missing += reason is not None
        self.capture_seconds += perf_counter() - began


class ObservingProblem:
    """Forward the existing adapter, changing only the intermediate observation."""

    def __init__(self, factory, trace, directory, *, problem_obj, **kwargs):
        self.trace, self.directory, self.oracles = trace, directory, problem_obj
        self.native = factory(problem_obj=self, **kwargs)
        self.clock = None

    def __getattr__(self, name):
        # Native objective/constraint and sparse derivative callbacks are unchanged.
        return getattr(self.oracles, name)

    def add_option(self, key, value):
        self.native.add_option(key, value)

    def intermediate(self, *values):
        began = perf_counter()
        self.trace.record(self.native, began - self.clock, *values[:5])
        original = getattr(self.oracles, "intermediate", None)
        return True if original is None else original(*values)

    def solve(self, x0):
        if self.clock is not None:
            raise ValueError("Diagnostic permits one native solve per attempt")
        self.clock = perf_counter()
        vector, info = self.native.solve(x0)
        self.native_elapsed = perf_counter() - self.clock
        self.final_native_cost = float(info["obj_val"]) if np.isfinite(info["obj_val"]) else None
        with (self.directory / "returned.npy").open("xb") as stream:
            np.save(stream, vector, allow_pickle=False)
        return vector, info


def replay_worker(root, directory, parent_fd):
    worker.watch_supervisor(parent_fd)
    bound = run.read(root / "binding.json")
    request = run.read(directory / "request.json")
    deadline = monotonic() + 5
    while not (directory / "launch.json").exists() and monotonic() < deadline:
        sleep(.01)
    if (run.read(directory / "launch.json")["pid"] != os.getpid() or
            request != dict(**bound["work"][0], ordinal=request["ordinal"],
                            binding_sha256=run.sha256_path(root / "binding.json"))):
        raise ValueError("Worker does not match its live supervisor or binding")
    old, anchor, endpoint = validate(bound)
    if any(os.environ.get(key) != value for key, value in run.THREADS.items()):
        raise ValueError("Replay worker thread environment differs")
    expected = run.read(anchor / "start.json.gz")
    expected_verified = run.read(anchor / "verified-start.json.gz")

    def phase(name):
        run.atomic_json(directory / "phase.json", dict(phase=name, utc=run.utc()))

    phase("construction")
    began = perf_counter()
    build, physical, kwargs = build_historical(old, endpoint)

    def handoff(data, opts, native_opts, cache):
        nonlocal receipt
        receipt = worker.start_receipt(data, opts, native_opts, cache)
        compare_handoff(receipt, expected)
        run.atomic_gzip_json(directory / "start.json.gz", worker.serializable(dict(
            iteration=request["ordinal"], **receipt, named_physical_start=physical)))
        phase("native_solve")

    phase("adapter")
    receipt = observer = None
    factory = worker.cyipopt.Problem
    with (directory / "iterates.f64").open("xb", buffering=0) as vectors, (directory / "iterations.jsonl").open("x") as rows:
        trace = Trace(vectors, rows, len(expected["x0"]), bound["trace_bytes"])

        def observed(**kwargs):
            nonlocal observer
            if observer is not None:
                raise ValueError("Replay attempted to open a second IPOPT problem")
            observer = ObservingProblem(factory, trace, directory, **kwargs)
            return observer

        with patch.object(worker.cyipopt, "Problem", observed):
            metrics = worker.solve(build, bound["settings"]["ipopt"], handoff)
    if receipt is None or observer is None:
        raise ValueError("Replay did not enter the native solver")
    evidence = dict(trace=trace_checksums(directory),
                    callbacks=trace.seq, missing=trace.missing, vector_bytes=trace.offset,
                    capture_seconds=trace.capture_seconds, native_elapsed=observer.native_elapsed,
                    final_native_cost=observer.final_native_cost)
    if metrics["native_status"] != 0:
        run.publish(directory, request, "native_rejection", metrics=metrics, evidence=evidence)
        return
    phase("normal_extraction")
    result = worker.extract_results(build)
    metrics["build_to_extraction_seconds"] = perf_counter() - began
    verified = worker.verify_start(build, physical, receipt)
    if verified["physical_start_sha256"] != expected_verified["physical_start_sha256"]:
        raise ValueError("Verified effective physical start differs from attempt 45")
    metrics["start_sha256"] = verified["physical_start_sha256"]
    run.atomic_gzip_json(directory / "verified-start.json.gz", worker.serializable(dict(
        iteration=request["ordinal"], **verified)))
    phase("endpoint_audit")
    audit = worker.audit(build, result, kwargs, "large-surplus", bound["settings"]["snapshot_tolerances"])
    run.publish(directory, request, "accepted" if audit["passed"] else "audit_rejection", metrics=metrics,
                evidence=evidence, result=worker.serializable(result), audit=audit)


def environment():
    source = HISTORICAL / "sources/batched/src"
    return dict(os.environ, **run.THREADS, PYTHONPATH=str(source), PYTHONDONTWRITEBYTECODE="1")


def command_for(root, directory, unit):
    bound = run.read(root / "binding.json")
    if shutil.disk_usage(root).free < bound["trace_bytes"] + HEADROOM_BYTES:
        raise ValueError("Not enough space for bounded iterate trace and final artifacts")
    return [sys.executable, "-B", "-m", PACKAGE, "_worker", str(root), directory.name], environment()


def launch(root, authorization, resume):
    if authorization is None or authorization != run.sha256_path(root / "binding.json"):
        raise ValueError("Start/resume requires separate approval of the replay binding digest")
    signal.signal(signal.SIGTERM, run.supervise_signals)
    return run.execute(root, authorization, resume=resume, command_for=command_for, validate=validate)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "bind", "start", "resume", "status", "stop", "analyze",
                                           "_verify", "_worker", "_analyze"))
    parser.add_argument("output", type=Path)
    parser.add_argument("_args", nargs="*")
    parser.add_argument("--authorize-execution")
    args = parser.parse_args()
    root = args.output.resolve()
    if root.parent != run.RESULTS.resolve() or not root.name.startswith("large_surplus_replay_"):
        parser.error("use a large_surplus_replay_* directory under this experiment's results/")
    action = args.action
    if action == "bind":
        old, unit, _, _, anchor = historical()
        bound = protocol(old, unit, anchor)
        validate(bound)
        subprocess.run([sys.executable, "-B", "-m", PACKAGE, "_verify", str(root)],
                       env=environment(), cwd=run.ROOT, check=True, stdout=subprocess.DEVNULL)
        root.mkdir(exist_ok=False)
        run.atomic_immutable_json(root / "binding.json", bound)
        print(run.sha256_path(root / "binding.json"))
    elif action in {"start", "resume"}:
        outcome = launch(root, args.authorize_execution, action == "resume")
        print(outcome)
        if outcome not in {"complete", "operator_stop"}:
            raise SystemExit(1)
    elif action == "stop":
        run.read(root / "binding.json")
        run.request_stop(root)
    elif action == "status":
        print(json.dumps(run.status(root), indent=2, allow_nan=False))
    elif action == "_worker":
        folder, parent_fd = args._args
        replay_worker(root, root / "attempts" / folder, int(parent_fd))
    elif action in {"verify", "analyze"}:
        subprocess.run([sys.executable, "-B", "-m", PACKAGE, "_" + action, str(root)],
                       env=environment(), cwd=run.ROOT, check=True)
    else:
        from . import replay_analysis

        if action == "_verify":
            print(json.dumps(replay_analysis.verify(), indent=2, allow_nan=False))
        else:
            print(replay_analysis.analyze(root))


if __name__ == "__main__":
    main()
