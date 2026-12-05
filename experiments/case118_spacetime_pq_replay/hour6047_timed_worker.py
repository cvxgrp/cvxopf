"""One supervised historical AC attempt, with a verified native handoff."""

from __future__ import annotations

from dataclasses import replace
import hashlib
from importlib import import_module
from importlib.metadata import distributions
import json
import math
import os
from pathlib import Path
import sys
from threading import Thread
from time import monotonic, perf_counter, sleep
from unittest.mock import patch

import prepare_historical as prep
import hour6047_preflight as preflight


def watch_supervisor(fd):
    """Exit on loss of the supervisor, even if it could not run cleanup."""
    def watch():
        with os.fdopen(fd, "rb") as pipe:
            pipe.read(1)
        os._exit(75)

    Thread(target=watch, daemon=True).start()


def digest_record(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def prepared_attempt(directory, reference, archived_start):
    import numpy as np
    from cvxopf import ac_problem
    from experiments.case118_annual_hierarchy import run_s4b, streaming_runner
    from experiments.case118_vectorization_replay import worker

    request = prep.read(prep.PRIMARY / "request.json")
    fixture = worker.load_s4_fixture()
    if (fixture.policy_sha256 != reference["policy_sha256"]
            or fixture.solve_config_sha256 != reference["solve_config_sha256"]
            or streaming_runner.execution_input_sha256(fixture.inputs) != reference["input_fingerprint"]):
        raise ValueError("Frozen scientific inputs changed")
    run_s4b.S4_OUTER_ARCHIVE_PATH = Path(reference["adaptations"]["outer_archive"]["retained_path"])
    outer = run_s4b._outer()
    captures = []
    original = ac_problem._make_branch_limit_constraints

    def record(flow, rows, ratings, base):
        constraints = original(flow, rows, ratings, base)
        captures.append((constraints, flow, rows, ratings, base))
        return constraints

    with patch.object(ac_problem, "_make_branch_limit_constraints", record):
        prepared = worker.prepare(directory, fixture, outer, request)
    if prepared.request_sha256 != reference["request_sha256"]:
        raise ValueError("Frozen attempt request changed")
    for values, key in ((prepared.raw, "raw_start"), (prepared.assigned, "assigned_start")):
        expected = archived_start[key]
        if values.keys() != expected.keys():
            raise ValueError("Frozen named start inventory changed")
        for name in values:
            np.testing.assert_array_equal(values[name], expected[name], err_msg=name)
    (thermal,) = [c for c in captures if any(c[0][0] is row for row in prepared.build.prob.constraints)]
    return prepared, fixture, outer, thermal


def validate_control(prepared, control, archived_start, archive):
    import numpy as np

    for key in ("x0", "lb", "ub", "cl", "cu"):
        np.testing.assert_array_equal(control[0][key], np.load(archive / f"{key}.npy"), err_msg=key)
    np.testing.assert_array_equal(control[0]["x0"], archived_start["complete_x0"])
    original_ids = {v.id for v in prepared.build.prob.variables()}
    stock_layout = [(v.name() if v.id in original_ids else None, v.shape)
                    for v in control[0]["_bounds"].main_var]
    archived_layout = [(item["name"] if item["is_original_variable"] else None, tuple(item["shape"]))
                       for item in archived_start["layout"]]
    if stock_layout != archived_layout:
        raise ValueError("Historical native coordinate layout changed")


def validate_oracles(prepared, thermal, archived_start, archive, retained):
    candidate, control_labels, combined_labels = preflight.source_overlay(prepared.build, thermal)
    _, _, rows, ratings, base = thermal
    selected = {int(row): float(ratings[row]) / base for row in rows}
    control = preflight.canonical(prepared.build.prob, control_labels, selected)
    combined = preflight.canonical(candidate, combined_labels, selected)
    validate_control(prepared, control, archived_start, archive)
    measured = preflight.compare(control, combined, archived_start, archive)
    if measured != {k: v for k, v in retained.items() if k not in {"binding_sha256", "preflight_sha256"}}:
        raise ValueError("Native-coordinate verification differs from the reviewed preflight")
    return {"control": (prepared, control[0]),
            "combined": (replace(prepared, build=replace(prepared.build, prob=candidate)), combined[0])}


def native_observer(factory, expected, settings, directory, request, phase, run, np):
    """Verify the actual adapter arrays/options and measure the native call only."""
    state = {}

    class VerifiedNativeProblem:
        def __init__(self, **kwargs):
            if state:
                raise ValueError("Only one native optimizer entry is allowed per attempt")
            if (kwargs["n"], kwargs["m"]) != (len(expected["x0"]), len(expected["cl"])):
                raise ValueError("Native dimensions changed at the actual handoff")
            for key in ("lb", "ub", "cl", "cu"):
                np.testing.assert_array_equal(kwargs[key], expected[key], err_msg=key)
            state["options"] = {}
            self.kwargs = kwargs

        def add_option(self, name, value):
            state["options"][name] = value

        def solve(self, x0):
            if "entered" in state:
                raise ValueError("Duplicate native solve call")
            np.testing.assert_array_equal(x0, expected["x0"], err_msg="native x0")
            if state["options"] != settings["native_options"]:
                raise ValueError("The actual IPOPT options differ from the frozen control")
            state["entered"] = True
            effective = {**settings["native_defaults"], **state["options"], **settings["logging_override"]}
            state["native_options_sha256"] = digest_record(effective)
            run.atomic_gzip_json(directory / "start.json.gz", dict(
                iteration=request["ordinal"], x0=x0.tolist(), effective_native_options=effective,
                array_sha256={k: hashlib.sha256(np.ascontiguousarray(expected[k]).tobytes()).hexdigest()
                              for k in ("x0", "lb", "ub", "cl", "cu")},
            ))
            native = factory(**self.kwargs)
            for key, value in {**state["options"], **settings["logging_override"]}.items():
                native.add_option(key, value)
            phase("native")
            began = perf_counter()
            vector, info = native.solve(x0)
            state["native_wall_seconds"] = perf_counter() - began
            state["native_status"] = int(info["status"])
            # Keep native output separate from extracted physical results.
            payload = {k: (v.decode(errors="replace") if isinstance(v, bytes)
                           else np.asarray(v).tolist()) for k, v in info.items()}
            run.atomic_gzip_json(directory / "native-result.json.gz", dict(
                iteration=request["ordinal"], payload=finite_json(payload)))
            return vector, info

    return VerifiedNativeProblem, state


def adapter_guard(adapter, expected, model_ids):
    """Check the actual adapter used the admitted public and auxiliary order."""
    def layout(data):
        return [(v.name() if v.id in model_ids else None, v.shape)
                for v in data["_bounds"].main_var]

    def checked(self, data, *args, **kwargs):
        if layout(data) != layout(expected):
            raise ValueError("Actual native variable layout changed")
        return adapter(self, data, *args, **kwargs)

    return checked


def finite_json(value):
    """Represent unavailable native nonfinite numbers as JSON null."""
    if isinstance(value, dict):
        return {key: finite_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [finite_json(item) for item in value]
    return None if isinstance(value, float) and not math.isfinite(value) else value


def native_log_evidence(path, defaults, run):
    """Retain diagnostic gaps separately from the solver's returned status."""
    try:
        native_log = run.native_log(path)
        issues = []
        if native_log["iterations"] is None or native_log["iterations"] > defaults["max_iter"]:
            issues.append("missing or invalid final iteration count")
        if "linear solver MUMPS" not in path.read_text(errors="replace"):
            issues.append("missing frozen MUMPS backend banner")
    except OSError as exc:
        native_log = {}
        issues = [f"native log unavailable: {type(exc).__name__}: {exc}"]
    return dict(passed=not issues, issues=issues, summary=native_log)


def publish_return(directory, request, audited, metrics, verified, execution_seconds, settings, run, protocol):
    log = native_log_evidence(directory / "worker.log", settings["native_defaults"], run)
    result = audited.payload["attempt"]["result"] or {}
    physical_passed = audited.completion.outcome == "accepted"
    native_ok = metrics["native_status"] == 0
    accepted = native_ok and physical_passed and log["passed"]
    outcome = "accepted" if accepted else ("audit_rejection" if native_ok else "native_rejection")
    run.publish(directory, request, outcome, result=result, audit=dict(
        passed=accepted, physical_passed=physical_passed, historical=audited.payload["attempt"]["audit"],
        native_log=log),
        metrics=dict(execution_seconds=execution_seconds, native_wall_seconds=metrics["native_wall_seconds"],
                     native_status=metrics["native_status"], physical_objective=result.get("objective"),
                     start_sha256=verified["physical_start_sha256"],
                     native_options_sha256=metrics["native_options_sha256"]),
        historical_receipts={name: run.sha256_path(directory / name) for name in protocol.HISTORICAL_RECEIPTS})


def execute(root, directory, side, parent_fd, *, protocol_name="hour6047_timed"):
    watch_supervisor(parent_fd)
    sys.path[:0] = [str(prep.SOURCE / "src"), str(prep.SOURCE), str(prep.ROOT)]
    import cvxpy as cp
    import cyipopt
    from cyipopt import ipopt_wrapper
    import numpy as np
    from cvxpy.reductions.solvers.nlp_solvers.ipopt_nlpif import IPOPT
    from experiments.case118_annual_hierarchy.s5_speculative_archive import audit_candidate
    from experiments.case118_vectorization_replay import worker
    from experiments.ac_spatial_vectorization import run

    protocol = import_module(f"experiments.case118_spacetime_pq_replay.{protocol_name}")

    if Path(sys.prefix).resolve() != prep.BASE / "env-b" or (prep.ROOT / "ipopt.opt").exists():
        raise ValueError("Historical environment required, with no ambient ipopt.opt")
    binding = run.read(root / "binding.json")
    digest = run.sha256_path(root / "binding.json")
    protocol.verify_authority(root, digest)
    protocol.verify_protocol(binding)
    request = run.read(directory / "request.json")
    deadline = monotonic() + 5
    while not (directory / "launch.json").exists() and monotonic() < deadline:
        sleep(.01)
    unit = next(u for u in binding["work"] if u["id"] == side)
    if (request != dict(**unit, ordinal=request["ordinal"], binding_sha256=digest)
            or run.read(directory / "launch.json")["pid"] != os.getpid()
            or (directory / "supervision.json").exists()):
        raise ValueError("The worker has no matching live supervisor reservation")
    ref = protocol.reference()
    settings = binding["settings"]
    if ({d.metadata["Name"]: d.version for d in distributions()} != ref["packages"]
            or prep.native_libraries(Path(ipopt_wrapper.__file__)) != ref["native_libraries"]
            or {k: os.environ.get(k) for k in protocol.THREAD_KEYS} != settings["thread_environment"]):
        raise ValueError("Historical Python, native libraries, or thread settings changed")
    for name, module in tuple(sys.modules.items()):
        if (name == "cvxopf" or name.startswith(("cvxopf.", "experiments.case118_annual_hierarchy.",
                                                "experiments.case118_vectorization_replay."))):
            path = getattr(module, "__file__", None)
            if path and not Path(path).resolve().is_relative_to(prep.SOURCE):
                raise ValueError(f"Historical import escaped the frozen source: {name}")
    cp.settings.SPARSE_DENSITY_THRESHOLD = settings["density_threshold"]

    def phase(name, *_):
        run.atomic_json(directory / "phase.json", {"phase": name, "utc": run.utc()})

    phase("verification")
    archived_start = prep.read(protocol.START)
    archive = prep.BASE / prep.read(protocol.HISTORICAL_BINDING)["preparations"]["b"]
    retained = prep.read(protocol.PREFLIGHT / "comparison.json")
    with (patch.object(cp.Problem, "solve", preflight.forbid_solver),
          patch.object(IPOPT, "solve_via_data", preflight.forbid_solver),
          patch.object(cyipopt, "Problem", preflight.forbid_solver)):
        prepared, fixture, outer, thermal = prepared_attempt(directory, ref, archived_start)
        if protocol_name == "hour6047_timed":
            prepared, native = validate_oracles(prepared, thermal, archived_start, archive, retained)[side]
        else:
            prepared, native = protocol.validate_arm(prepared, thermal, archived_start, archive, retained,
                                                     side, check_control=validate_control)
    # The stock and candidate have the same untimed admission/reduction gates.
    verified = dict(iteration=request["ordinal"], physical_start_sha256=digest_record(archived_start["assigned_start"]),
                    reviewed_preflight_sha256=protocol.PREFLIGHT_SHA, starting_point_verified=True)
    run.atomic_gzip_json(directory / "verified-start.json.gz", verified)
    observer, metrics = native_observer(cyipopt.Problem, native, settings, directory, request, phase, run, np)
    guard = adapter_guard(IPOPT.solve_via_data, native, {v.id for v in prepared.build.prob.variables()})

    phase("execution")
    with patch.object(cyipopt, "Problem", observer), patch.object(IPOPT, "solve_via_data", guard):
        began = perf_counter()
        worker.execute_prepared_attempt(
            prepared, fixture.inputs, fixture.policy, fixture.solve_config, outer,
            start_path=directory / "start.json", result_path=directory / "result.json", phase_observer=phase,
        )
        execution_seconds = perf_counter() - began
    if "native_status" not in metrics:
        raise RuntimeError("Historical worker did not return from the verified native entry")
    phase("post_return_audit")
    audited = audit_candidate(directory, prepared.invocation, inputs=fixture.inputs,
                              policy=fixture.policy, outer=outer, initial=prepared.initial,
                              stop=prepared.stop, expected_request_sha256=prepared.request_sha256)
    protocol.verify_protocol(binding)
    publish_return(directory, request, audited, metrics, verified, execution_seconds, settings, run, protocol)


if __name__ == "__main__":
    root, directory, side, fd = sys.argv[1:]
    root = Path(root).resolve()
    if root.parent != prep.BASE or Path(directory).name != directory:
        raise ValueError("Expected a supervised hour-6047 attempt directory")
    if root.name.startswith("timed-isolated-hour6047-"):
        execute(root, root / "attempts" / directory, side, int(fd), protocol_name="hour6047_isolated_timed")
    elif root.name.startswith("timed-hour6047-"):
        execute(root, root / "attempts" / directory, side, int(fd))
    else:
        raise ValueError("Expected a supervised hour-6047 run name")
