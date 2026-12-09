"""Quiet public-solve measurement and original-unit audits in one worker per arm."""

from __future__ import annotations

import json
from contextlib import ExitStack
from functools import partial
import os
from pathlib import Path
import sys
from time import monotonic, perf_counter, sleep
from unittest.mock import patch

import cvxpy as cp
import cyipopt
from cvxpy.reductions.cvx_attr2constr import CvxAttr2Constr
from cvxpy.reductions.dnlp2smooth.dnlp2smooth import Dnlp2Smooth
from cvxpy.reductions.solvers.nlp_solvers.ipopt_nlpif import IPOPT
import numpy as np

from cvxopf import _cost_coordinates

from . import binding, preflight, run, study
from .study_coordinates import comparable, model_labels, ordered_handoff
from .worker import (
    ac_problem, audit, build_model, e3, extract_results, native_layout, serializable,
    verify_model_coordinates, watch_supervisor,
)


class AdmissionComplete(BaseException):
    """Abort the solver-free path at a fake native entry, before any native object exists."""


def fixture_inputs(fixture, case500):
    if fixture == study.PROBE:
        from cvxopf.testcases import case118

        return fixture, {"T": 1}, {"case": case118(), "formulation": "ac", "automatic_sparse_dispatch": False}
    return preflight.fixture_inputs(fixture, case500)


def experience(fixture, metadata, kwargs):
    return dict(fixture=fixture, **metadata, input_sha256=e3.input_digest(kwargs),
                numerical_preparation=serializable(vars(kwargs["options"].numerical_preparation))
                if "options" in kwargs else None)


def measure(kwargs, side, options, *, expected=None, admission=False, build_factory=None,
            validate_build=None, verify_at_entry=False, check_handoff=None):
    """Observe the real solve handoff; admission replaces the native constructor entirely."""
    if not admission and expected is None and check_handoff is None:
        raise ValueError("A timed measurement requires a previously admitted handoff")
    native_factory = cyipopt.Problem
    state = dict(capture_seconds=0.)
    result = None

    def record(method, key, summarize):
        def wrapped(*args, **kw):
            value = method(*args, **kw)
            before = perf_counter()
            if key in state:
                raise ValueError(f"More than one {key} in the quiet solve")
            state[key] = summarize(args, value)
            state["capture_seconds"] += perf_counter() - before
            return value

        return wrapped

    def adapter(self, data, warm_start, verbose, solver_opts, solver_cache=None):
        before = perf_counter()
        if "adapter" in state or verbose:
            raise ValueError("Expected one quiet IPOPT entry")
        state["adapter_warm_start"] = bool(warm_start)
        state["adapter"] = data, getattr((solver_cache or {}).get("oracles"), "mapping", None)
        state["capture_seconds"] += perf_counter() - before
        return real_adapter(self, data, warm_start, verbose, solver_opts, solver_cache)

    def capture_physical():
        variables = state["build"].prob.variables()
        if any(v.value is None for v in variables) or len({v.name() for v in variables}) != len(variables):
            raise ValueError("Actual physical start is incomplete or has ambiguous variable names")
        state["physical_start"] = {v.name(): np.array(v.value, dtype=float, copy=True) for v in variables}

    def capture_attributes(_, output):
        if "physical_start" not in state:
            capture_physical()
        return output[0], output[1][2] if output[1] else {}

    real_transform = _cost_coordinates.transform_cost_coordinates

    def transform(build):
        # Prepared AC clears original leaf values before adapter entry. The
        # public path has already assigned the input-only start at this point.
        before = perf_counter()
        capture_physical()
        state["capture_seconds"] += perf_counter() - before
        transformed, bindings = real_transform(build)
        if check_handoff is not None:
            before = perf_counter()
            state["cost_maps"] = {
                b.coordinate.variable.id: dict(solver_variable_id=b.leaf.id, scale=b.scale,
                                               physical_start=b.physical_start) for b in bindings
            }
            state["capture_seconds"] += perf_counter() - before
        return transformed, bindings

    def capture_signature():
        data, fixed = state["adapter"]
        attrs, _ = state["attrs"]
        receipt = state["receipt"]
        if state["native_dimensions"] != (len(receipt["x0"]), len(receipt["cl"])):
            raise ValueError("Native dimensions differ from the captured start and bounds")
        return dict(ordered_sha256=ordered_handoff(receipt, data, fixed, attrs),
                    physical_start_sha256=e3.input_digest(state["physical_start"]),
                    native_options={"linear_solver": "mumps", "max_iter": 3000, **receipt["applied_options"]},
                    adapter_warm_start=state["adapter_warm_start"])

    def require_signature(signature):
        if any(value != expected[key] for key, value in signature.items()):
            raise ValueError("IPOPT start, layout, bounds or options differ from solver-free admission")

    def validate_entry(x0):
        signature = capture_signature()
        data, fixed = state["adapter"]
        bounds = data["_bounds"]
        assigned = bounds.x0
        projected = assigned.copy()
        if fixed is not None:
            projected[fixed.fixed] = fixed.values
            actual = fixed.expand(x0)
        else:
            actual = x0
        if not np.array_equal(actual, projected):
            raise ValueError("IPOPT did not receive the canonical start after fixed-coordinate removal")
        layout = native_layout(bounds.main_var)
        verify_model_coordinates(
            state["build"], state["physical_start"], {entry["id"]: entry for entry in layout},
            state.get("cost_maps", {}), assigned, actual,
        )
        signature["layout_sha256"] = ordered_handoff(
            state["receipt"], data, fixed, state["attrs"][0], include_start=False,
        )
        check_handoff(signature)
        state["signature"] = signature

    class Native:
        def __init__(self, **native):
            self.native = native
            self.options = {}
            self.problem = None if admission else native_factory(**native)

        def add_option(self, key, value):
            before = perf_counter()
            self.options[key] = value
            state["capture_seconds"] += perf_counter() - before
            if self.problem is not None:
                self.problem.add_option(key, value)

        def solve(self, x0):
            before = perf_counter()
            if "receipt" in state:
                raise ValueError("Repeated native entry")
            if self.options.get("print_level") != 0 or self.options.get("sb") != "yes":
                raise ValueError("The actual IPOPT handoff is not quiet")
            state["receipt"] = dict(applied_options=self.options.copy(), physical_start=state["physical_start"],
                                    x0=x0.copy(), **{k: self.native[k].copy() for k in ("lb", "ub", "cl", "cu")})
            state["native_dimensions"] = (self.native["n"], self.native["m"])
            state["capture_seconds"] += perf_counter() - before
            if check_handoff is not None:
                before = perf_counter()
                try:
                    validate_entry(x0)
                except ValueError as exc:
                    # Prepared AC can wrap callback rejections in SolverError.
                    state["handoff_error"] = exc
                    raise
                state["capture_seconds"] += perf_counter() - before
            if admission:
                raise AdmissionComplete
            if verify_at_entry:
                before = perf_counter()
                state["signature"] = capture_signature()
                require_signature(state["signature"])
                state["capture_seconds"] += perf_counter() - before
            began = perf_counter()
            vector, info = self.problem.solve(x0)
            state["native_wall_seconds"] = perf_counter() - began
            state["native_status"] = int(info["status"])
            state["native_exit"] = serializable(info.get("status_msg"))
            native_iters = info.get("iter_count", info.get("num_iters"))
            state["iterations"] = int(native_iters) if isinstance(native_iters, (int, np.integer)) else None
            return vector, info

    real_adapter = IPOPT.solve_via_data
    # Client-visible timing includes the actual model build, the public solve
    # and extraction, but not the observer's explicit copying and checks.
    with ExitStack() as hooks:
        hooks.enter_context(patch.object(CvxAttr2Constr, "apply", record(CvxAttr2Constr.apply, "attrs", capture_attributes)))
        hooks.enter_context(patch.object(_cost_coordinates, "transform_cost_coordinates", transform))
        hooks.enter_context(patch.object(IPOPT, "solve_via_data", adapter))
        hooks.enter_context(patch.object(cyipopt, "Problem", Native))
        if admission:
            hooks.enter_context(patch.object(Dnlp2Smooth, "apply",
                                             record(Dnlp2Smooth.apply, "smooth", lambda args, out: (args[1], *out))))
            hooks.enter_context(patch.object(ac_problem, "_make_branch_limit_constraints", record(
                ac_problem._make_branch_limit_constraints, "thermal", lambda args, out: (out, *args[1:]),
            )))
        started = perf_counter()
        build = build_model(kwargs) if build_factory is None else build_factory()
        state["build"] = build
        if build.automatic_sparse_dispatch:
            raise ValueError("Automatic sparse dispatch was not disabled")
        if validate_build is not None:
            before = perf_counter()
            validate_build(build)
            state["capture_seconds"] += perf_counter() - before
        try:
            build.solve(**options)
        except AdmissionComplete:
            if not admission:
                raise
        except cp.error.SolverError:
            if "handoff_error" in state:
                raise state["handoff_error"] from None
            if state.get("native_status") in {None, 0}:
                raise
        if not admission and state.get("native_status") == 0:
            result = extract_results(build)
        measured = perf_counter() - started - state["capture_seconds"]
    if "receipt" not in state or (not admission and "native_status" not in state):
        raise ValueError("The public path did not return from the verified IPOPT entry")
    data, fixed = state["adapter"]
    attrs, attr_map = state["attrs"]
    receipt = state["receipt"]
    signature = state.get("signature") or capture_signature()
    if admission:
        labels, ratings, batched = model_labels(build, state["thermal"], side)
        signature.update(comparable(data, state["smooth"], attr_map, labels, ratings, batched, fixed))
    elif expected is not None and check_handoff is None:
        require_signature(signature)
        signature = expected
    receipt["signature"] = signature
    metrics = {key: state.get(key) for key in ("native_wall_seconds", "native_status", "native_exit", "iterations",
                                               "capture_seconds")}
    metrics.update(build_to_extraction_seconds=measured if result is not None else None,
                   observed_public_seconds=measured,
                   start_sha256=state["receipt"]["signature"]["physical_start_sha256"],
                   common_coordinates_sha256=signature.get("common_sha256"),
                   native_options_sha256=e3.input_digest(state["receipt"]["signature"]["native_options"]))
    return build, result, metrics, state["receipt"]


def check_primal(build, result, kwargs, fixture, tolerances):
    """Classify malformed snapshot outputs without swallowing auditor failures."""
    if "T" not in kwargs:
        case = kwargs["case"]
        sizes = {key: len(case["bus"]) for key in ("Vm", "Va_deg", "p_net", "q_net")}
        sizes.update(Pg=len(case["gen"]), Qg=len(case["gen"]))
        sizes.update({f"branch_{quantity}_{end}": len(case["branch"])
                      for quantity in ("p", "q", "s") for end in ("from", "to")})
        shapes = {key: (size,) for key, size in sizes.items()} | {"objective": ()}
        for key, shape in shapes.items():
            try:
                vector = np.asarray(result[key], dtype=float)
            except (KeyError, TypeError, ValueError, OverflowError):
                return dict(passed=False, reason=f"Missing or invalid snapshot result channel: {key}")
            if vector.shape != shape or not np.isfinite(vector).all():
                return dict(passed=False, reason=f"Snapshot result has wrong shape or nonfinite values: {key}")
    checked = audit(build, result, kwargs, fixture, tolerances)
    checked["passed"] = bool(checked["passed"] and result.get("status") == "optimal")
    return checked


def publish_sample(directory, request, kwargs, fixture, settings, expected, phase, *,
                   build_factory=None, validate_build=None, audit_result=None):
    phase("build_solve_extract")
    options = settings["probe_options"] if fixture == study.PROBE else settings["pair_options"]
    build, result, metrics, receipt = measure(
        kwargs, request["id"].split(":")[-1], options, expected=expected,
        build_factory=build_factory, validate_build=validate_build, verify_at_entry=build_factory is not None,
    )
    phase("audit_and_publish")
    run.atomic_gzip_json(directory / "start.json.gz", serializable(dict(iteration=request["ordinal"], **receipt)))
    run.atomic_gzip_json(directory / "verified-start.json.gz", dict(
        iteration=request["ordinal"], physical_start_sha256=metrics["start_sha256"], signature=expected))
    if metrics["native_status"] != 0:
        run.publish(directory, request, "native_rejection", metrics=metrics)
        return "native_rejection"
    checked = (check_primal(build, result, kwargs, fixture, settings["snapshot_tolerances"])
               if audit_result is None else audit_result(build, result, metrics["native_status"]))
    if "costs" in checked:
        parts = checked["costs"]
        metrics.update(physical_objective=sum(parts.values()),
                       operating_cost=sum(v for k, v in parts.items() if k != "load_shedding_cost"),
                       ens_mwh=checked.get("metrics", {}).get("energy_not_served_mwh"))
    outcome = "accepted" if checked["passed"] else "audit_rejection"
    run.publish(directory, request, outcome, metrics=serializable(metrics), result=serializable(result),
                audit=serializable(checked))
    return outcome


def prepare_sample(root, bound, req):
    fixture, metadata, kwargs = fixture_inputs(req["fixture"], root / "case500.m")
    if experience(fixture, metadata, kwargs) != bound["fixtures"][fixture]:
        raise ValueError("Actual worker inputs or preparation differ from the binding")
    return partial(publish_sample, kwargs=kwargs, fixture=fixture, settings=bound["settings"],
                   expected=bound["starts"][fixture][req["revision"]])


def serve(root, directory, repeats, fd, *, check=study.check_binding,
          read_status=study.status, prepare=prepare_sample):
    from .study_binding import verify_worker

    watch_supervisor(fd)
    bound = run.read(root / "binding.json")
    digest = run.sha256_path(root / "binding.json")
    study.verify_authority(root, digest)
    check(bound)
    req = run.read(directory / "request.json")
    unit = next(u for u in bound["work"] if u["id"] == req["id"])
    deadline = monotonic() + 5
    while not (directory / "launch.json").exists() and monotonic() < deadline:
        sleep(.01)
    if (req != dict(**unit, ordinal=req["ordinal"], binding_sha256=digest)
            or run.read(directory / "launch.json")["pid"] != os.getpid()
            or (directory / "supervision.json").exists()):
        raise ValueError("The worker has no matching live reservation")
    expected_reps = [i for i in unit["repetitions"]
                     if i not in read_status(root)["groups"][unit["id"]]["repetitions"]]
    if not repeats or repeats != expected_reps:
        raise ValueError("Worker was not given exactly the pending repetitions")
    verify_worker(root, bound, req["revision"])
    publish = prepare(root, bound, req)
    schedule = study.schedule_record(directory, req, repeats)
    run.atomic_immutable_json(directory / "schedule.json", schedule)
    for repeat in schedule["repetitions"]:
        work = study.sample_dir(directory, repeat)
        work.mkdir(exist_ok=False)
        reservation = study.sample_request(directory, req, repeat)
        run.atomic_immutable_json(work / "request.json", reservation)

        def phase(name):
            run.atomic_json(directory / "phase.json", {"phase": name, "repetition": repeat, "utc": run.utc()})

        outcome = publish(work, reservation, phase=phase)
        if repeat == 0 and outcome != "accepted":
            break


def admissions(root, side):
    """Measure no solve: the pass through the public API stops at a fake IPOPT entry."""
    from .study_binding import check_imports, settings

    check_imports(root, side)
    binding.require_no_ambient_options()
    if side not in {"baseline", "combined"}:
        fixtures = (fixture_inputs(study.PROBE, root / "case500.m"),)
    else:
        fixtures = (fixture_inputs(study.PROBE, root / "case500.m"),
                    *preflight.benchmark_inputs(root / "case500.m"))
    options = settings()
    admitted = {}
    for fixture, metadata, kwargs in fixtures:
        _, _, _, receipt = measure(kwargs, side, options["probe_options"] if fixture == study.PROBE
                                   else options["pair_options"], admission=True)
        admitted[fixture] = dict(inputs=experience(fixture, metadata, kwargs), signature=receipt["signature"])
    return admitted


if __name__ == "__main__":
    command, root_text, *rest = sys.argv[1:]
    root = Path(root_text).resolve()
    if command == "admit":
        print(json.dumps(admissions(root, *rest), allow_nan=False))
    elif command == "work":
        directory, repeat_text, fd_text = rest
        if (root.parent != study.run.RESULTS.resolve() or not root.name.startswith(study.PREFIX)
                or Path(directory).name != directory):
            raise ValueError("Expected a supervised study attempt below the ignored results root")
        serve(root, root / "attempts" / directory, [int(x) for x in repeat_text.split(",")], int(fd_text))
    else:
        raise ValueError("Expected admit or work")
