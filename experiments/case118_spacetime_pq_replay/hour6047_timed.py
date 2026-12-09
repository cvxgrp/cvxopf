"""Bind, supervise, and report the two hour-6047 arms after separate approval."""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import signal
import subprocess

from experiments.ac_spatial_vectorization import run

from . import prepare_historical as prep


MODULE = "experiments.case118_spacetime_pq_replay.hour6047_timed"
WORK = [dict(id=side, revision=side, fixture="hour-6047", repeat=1, phase="solve")
        for side in ("control", "combined")]
HISTORICAL_BINDING = prep.BASE / "solve-binding.json"
PREFLIGHT = prep.BASE / "thermal-sparse-preflight-004"
PREFLIGHT_SHA = "f00f599bd91cb500a01673ab2bac6f19736f3771b578f907de3981ca39adf55e"
START = PREFLIGHT / "control/start.json"
THREAD_KEYS = (*run.THREADS, "BLIS_NUM_THREADS")
HISTORICAL_RECEIPTS = ("start.json", "result.json", "native-result.json.gz")
EXECUTION_FILES = (
    Path(__file__), prep.EXPERIMENT / "hour6047_timed_worker.py",
    prep.EXPERIMENT / "hour6047_preflight.py", Path(prep.__file__), Path(run.__file__),
    prep.ROOT / "experiments/case118_annual_hierarchy/streaming_schema.py",
    prep.ROOT / "experiments/case118_annual_hierarchy/run_s4.py",
)


def expected_environment():
    """Restore the admitted process settings before a historical worker imports."""
    env = {k: v for k, v in os.environ.items() if k not in (*THREAD_KEYS, "PYTHONPATH", "PYTHONHOME")}
    for key, value in reference()["thread_environment"].items():
        if value is not None:
            env[key] = value
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def reference():
    return prep.read(prep.BASE / prep.read(HISTORICAL_BINDING)["preparations"]["b"] / "preparation.json")


def inputs():
    """Inventory the exact historical inputs and the reviewed handoff."""
    if prep.digest(PREFLIGHT / "comparison.json") != PREFLIGHT_SHA:
        raise ValueError("The retained reviewed preflight receipt changed")
    receipt = prep.read(PREFLIGHT / "comparison.json")
    if receipt["binding_sha256"] != prep.digest(HISTORICAL_BINDING):
        raise ValueError("The historical binding differs from preflight")
    request = prep.read(prep.PRIMARY / "request.json")
    files = dict(prep.read(HISTORICAL_BINDING)["files"])
    for item in [*request["selected"]["references"].values(), request["selected"]["archive"],
                 reference()["adaptations"]["outer_archive"]]:
        files[item.get("retained_path", item.get("path"))] = item["sha256"]
    files.update({str(p): prep.digest(p) for p in (
        *EXECUTION_FILES, HISTORICAL_BINDING, PREFLIGHT / "comparison.json", START,
        PREFLIGHT / "control/native_entry.json",
    )})
    files[str(PREFLIGHT / "comparison.json")] = PREFLIGHT_SHA
    prep.check_sources(request)
    verify_files(files)
    return files


def verify_files(records):
    for path, digest in records.items():
        if prep.digest(Path(path)) != digest:
            raise ValueError(f"Execution input/source changed: {path}")


def settings(wall_seconds, rss_mib):
    if not all(math.isfinite(x) and x > 0 for x in (wall_seconds, rss_mib)):
        raise ValueError("Whole-worker seconds and RSS MiB must be finite and positive")
    return dict(limits=dict(wall_seconds=wall_seconds, rss_mib=rss_mib, poll_seconds=1.),
                native_options=reference()["native_options"], logging_override={"print_level": 5},
                native_defaults={"max_iter": 3000, "linear_solver": "mumps"},
                thread_environment=reference()["thread_environment"], density_threshold=0.)


def bind(root, wall_seconds, rss_mib):
    bound = dict(kind="hour6047_timed_v1", work=WORK, sources=inputs(),
                 settings=settings(wall_seconds, rss_mib),
                 revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=prep.ROOT, text=True).strip())
    root.mkdir(exist_ok=False)
    run.atomic_immutable_json(root / "binding.json", bound)
    return run.sha256_path(root / "binding.json")


def verify_protocol(bound):
    limits = bound["settings"]["limits"]
    if (bound["kind"] != "hour6047_timed_v1" or bound["work"] != WORK
            or bound["settings"] != settings(limits["wall_seconds"], limits["rss_mib"])):
        raise ValueError("Invalid hour-6047 timing protocol")
    if bound["sources"] != inputs():
        raise ValueError("Execution source/input inventory differs from the binding")


def authorize(root, digest, review):
    actual = run.sha256_path(root / "binding.json")
    if actual != digest or not review or not review.strip():
        raise ValueError("Record explicit owner approval of the digest and the timed-runner clean review reference")
    verify_protocol(run.read(root / "binding.json"))
    run.atomic_immutable_json(root / "authority.json", dict(
        binding_sha256=digest, independent_timed_runner_review=review.strip(), utc=run.utc()))


def verify_authority(root, digest):
    path = root / "authority.json"
    if not path.is_file():
        raise ValueError("Timed-runner review and owner launch authority have not been recorded")
    receipt = run.read(path)
    if (digest is None or receipt["binding_sha256"] != digest
            or run.sha256_path(root / "binding.json") != digest
            or not receipt["independent_timed_runner_review"].strip()):
        raise ValueError("Start/resume requires the separately approved binding digest")


def command_for(root, directory, unit):
    return [
        str(prep.BASE / "env-b/bin/python"), "-B",
        str(prep.EXPERIMENT / "hour6047_timed_worker.py"), str(root), directory.name, unit["id"],
    ], expected_environment()


def project(root, progress):
    """Verify completed artifacts and apply the paired study's control gate."""
    for arm in progress["terminal"].values():
        if arm["disposition"] not in run.WORKER_REPORTS:
            continue
        directory = root / arm["path"]
        record = run.check_publication(directory, "solve")
        if record["historical_receipts"] != {name: run.sha256_path(directory / name)
                                             for name in HISTORICAL_RECEIPTS}:
            raise ValueError(f"Historical audit or native evidence changed: {directory}")
        if log_check := record["audit"].get("native_log"):
            arm["native_log_check"] = log_check
    control = progress["terminal"].get("control")
    if control is not None and control["disposition"] != "accepted":
        progress.update(pending=[], completion_outcome="control_not_accepted",
                        not_run={"combined": {"disposition": "not_run", "reason": "control_not_accepted",
                                              "control_disposition": control["disposition"]}})
    return progress


def status(root):
    return project(root, run.status(root))


def execute(root, digest, *, resume, worker_command=command_for, verify=verify_protocol, **supervisor):
    """Use the shared lock, immutable attempt receipts, resource limits and resumption."""
    verify_authority(root, digest)

    def validate(bound):
        verify_authority(root, digest)
        verify(bound)
        for attempt in status(root)["attempts"]:
            if attempt.get("cleanup_failed"):
                raise ValueError("Prior cleanup was not verified; review required before another worker")

    def next_command(root, directory, unit):
        if worker_command is command_for and run.read_rss(os.getpid()) is None:
            raise ValueError("Required host RSS monitoring is unavailable")
        return worker_command(root, directory, unit)

    outcome = run.execute(root, digest, resume=resume, command_for=next_command,
                          validate=validate, journal_stop=True, project=project, **supervisor)
    status(root)
    return outcome


def report(root):
    progress = status(root)
    accepted = [progress["terminal"].get(u["id"], {}) for u in WORK]
    if all(a.get("disposition") == "accepted" for a in accepted):
        import numpy as np

        a, b = [
            run.check_publication(root / arm["path"], "solve") for arm in accepted
        ]
        if any(a["metrics"][key] != b["metrics"][key] for key in ("start_sha256", "native_options_sha256")):
            raise ValueError("Accepted arms have different named starts or effective options")
        if a["result"].keys() != b["result"].keys():
            raise ValueError("Accepted arms have different result channels")
        trajectory = {}
        for key, value in a["result"].items():
            if not isinstance(value, list):
                continue
            x, y = np.asarray(value), np.asarray(b["result"][key])
            if x.shape != y.shape:
                raise ValueError(f"Result shape changed for {key}")
            if x.dtype.kind in "biuf" and y.dtype.kind in "biuf":
                trajectory[key] = float(np.max(np.abs(x.astype(float) - y.astype(float)), initial=0.))
        progress["pair"] = dict(
            objective_difference=b["metrics"]["physical_objective"] - a["metrics"]["physical_objective"],
            trajectory_max_abs_differences=trajectory,
            execution_seconds=[r["metrics"]["execution_seconds"] for r in (a, b)],
            native_wall_seconds=[r["metrics"]["native_wall_seconds"] for r in (a, b)],
            whole_worker_seconds=[r["worker_seconds"] for r in accepted],
            native_logs=[r["native_log"] for r in accepted],
        )
    return progress


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bind", "authorize", "start", "resume", "stop", "status"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--review-reference")
    parser.add_argument("--wall-seconds", type=float)
    parser.add_argument("--rss-mib", type=float)
    args = parser.parse_args()
    root = args.output.resolve()
    if root.parent != prep.BASE or not root.name.startswith("timed-hour6047-"):
        parser.error("use a fresh timed-hour6047-* directory directly under the historical results root")
    if args.action == "bind":
        if args.wall_seconds is None or args.rss_mib is None:
            parser.error("binding requires explicit --wall-seconds and --rss-mib")
        print(bind(root, args.wall_seconds, args.rss_mib))
    elif args.action == "authorize":
        authorize(root, args.binding_sha256, args.review_reference)
    elif args.action in {"start", "resume"}:
        signal.signal(signal.SIGTERM, run.supervise_signals)
        outcome = execute(root, args.binding_sha256, resume=args.action == "resume")
        print(outcome)
        if outcome not in {"complete", "operator_stop"}:
            raise SystemExit(1)
    elif args.action == "stop":
        if not (root / "binding.json").is_file():
            parser.error("cannot request a stop for an unbound directory")
        run.request_stop(root)
    else:
        print(json.dumps(report(root), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
