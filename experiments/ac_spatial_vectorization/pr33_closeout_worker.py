"""Worker for PR #33, sharing the study's quiet IPOPT observer and physical audit."""

from contextlib import contextmanager
from dataclasses import asdict
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import sys
from time import monotonic, perf_counter, sleep
from unittest.mock import patch

import clarabel
import cvxpy as cp
import cyipopt
import numpy as np

from cvxopf import OPFBuild

from . import binding, dependency_worker, pr33_closeout as closeout, run, study, study_binding
from . import study_worker as sw
from .socp_start_worker import verify_entry


def verify_runtime(design, side):
    study_binding.check_imports(closeout.PROTOCOL, side)
    if (dependency_worker.runtime() != design["environment"]
            or any(os.environ.get(key) != value for key, value in study.THREADS.items())):
        raise ValueError("Actual runtime or numerical threads differ from approval")
    dist = distribution("clarabel")
    profile = design["clarabel"]
    binaries = {str(p): run.sha256_path(dist.locate_file(p)) for p in dist.files or ()
                if p.suffix in {".so", ".pyd", ".dylib", ".dll"}}
    if binaries != profile["binaries"] or dist.version != profile["version"]:
        raise ValueError("Actual CLARABEL runtime differs from approval")


def fixture(name, side, design):
    case_path = closeout.PROTOCOL / "case500.m"
    if run.sha256_path(case_path) != design["case500_sha256"]:
        raise ValueError("The frozen PGLib input changed")
    name, metadata, kwargs = sw.fixture_inputs(name, case_path)
    expected = design["eligibility_preflight"][side][name]
    if sw.experience(name, metadata, kwargs) != expected["inputs"]:
        raise ValueError(f"Actual inputs or preparation differ from approval: {side}/{name}")
    return kwargs, expected


def forbid_native(*args, **kwargs):
    raise AssertionError("Numerical solves are forbidden during closeout admission")


def admit_fixture(kwargs, side, options):
    with patch.object(cyipopt, "Problem", forbid_native), patch.object(clarabel, "DefaultSolver", forbid_native):
        _, _, _, receipt = sw.measure(
            kwargs, side, options, admission=True, check_handoff=lambda _: None,
        )
    return receipt["signature"]


def admit(design, side):
    """Replay ordinary starts, aborting before a native solver object is constructed."""
    verify_runtime(design, side)
    receipts = {}
    for name in design["eligibility_preflight"][side]:
        kwargs, expected = fixture(name, side, design)
        signature = admit_fixture(kwargs, side, design["ipopt_options_for_all_workflows"])
        if any(signature[key] != value for key, value in expected["native"].items()):
            raise ValueError(f"Ordinary handoff changed: {side}/{name}")
        receipts[name] = signature
    return receipts


class SeedObserver:
    """Observe, but do not replace, the public SOCP initialization workflow."""

    def __init__(self, expected):
        self.expected = expected
        self.solver_call = None
        self.seed_sha = None
        self.initialization_seconds = None
        self.observer_seconds = 0.
        self._solve = OPFBuild.solve
        self._attrs = sw.CvxAttr2Constr.apply

    def solve(self, build, **options):
        if build.formulation != "socp":
            return self._solve(build, **options)
        start = perf_counter()
        observed = dict(solve_options=options, preparation=asdict(build.numerical_preparation),
                        assembly=build.temporal_assembly, buses=build.data["nb"],
                        variables=sum(v.size for v in build.prob.variables()),
                        constraints=sum(c.size for c in build.prob.constraints))
        if self.solver_call is not None or observed != self.expected:
            raise ValueError("Actual public SOCP donor path differs from approval")
        self.solver_call = observed
        self.observer_seconds += perf_counter() - start
        # The nested cone reduction must not be mistaken for the AC attribute
        # reduction by the shared IPOPT observer.
        with patch.object(sw.CvxAttr2Constr, "apply", self._attrs):
            return self._solve(build, **options)

    def build(self, kwargs):
        build = sw.build_model(dict(kwargs, ac_initialization="socp"))
        initialize = build._initialize_ac

        @contextmanager
        def capture(graph, options):
            started = perf_counter()
            try:
                with initialize(graph, options):
                    self.initialization_seconds = perf_counter() - started - self.observer_seconds
                    before = perf_counter()
                    variables = graph.prob.variables()
                    values = {v.name(): np.array(v.value, dtype=float, copy=True) for v in variables}
                    if (self.solver_call is None or self.seed_sha is not None or len(values) != len(variables)
                            or not all(np.isfinite(value).all() for value in values.values())):
                        raise ValueError("Public initialization did not assign a complete, unique AC start")
                    self.seed_sha = sw.e3.input_digest(values)
                    self.observer_seconds += perf_counter() - before
                    yield
            finally:
                if self.initialization_seconds is None:
                    self.initialization_seconds = perf_counter() - started - self.observer_seconds

        build._initialize_ac = capture
        return build


def measure(kwargs, side, options, expected, *, donor=None, admission=False):
    if donor is None:
        return sw.measure(kwargs, side, options, admission=admission,
                          check_handoff=lambda signature: verify_entry(expected, signature))
    seed = SeedObserver(donor)

    def check(signature):
        if seed.seed_sha is None:
            raise ValueError("IPOPT entry without a verified SOCP seed")
        verify_entry(expected, signature, seed_sha=seed.seed_sha)

    started = perf_counter()
    try:
        # patch.object needs a function descriptor, not a bound observer method.
        def public_solve(build, **solve_options):
            return seed.solve(build, **solve_options)

        with patch.object(OPFBuild, "solve", public_solve):
            build, result, metrics, receipt = sw.measure(
                kwargs, side, options, build_factory=lambda: seed.build(kwargs), check_handoff=check,
                admission=admission,
            )
    except cp.error.SolverError as error:
        if (admission or seed.seed_sha is not None or seed.solver_call is None
                or not str(error).startswith("SOCP initialization")):
            raise
        metrics = dict(observed_public_seconds=perf_counter()-started-seed.observer_seconds,
                       initialization_seconds=seed.initialization_seconds, donor=seed.solver_call)
        return None, None, metrics, {"reason": str(error)}
    for name in ("observed_public_seconds", "build_to_extraction_seconds"):
        if metrics[name] is not None:
            metrics[name] -= seed.observer_seconds
    metrics.update(initialization_seconds=seed.initialization_seconds, donor=seed.solver_call,
                   donor_observer_seconds=seed.observer_seconds,
                   seed_changed=seed.seed_sha != expected["physical_start_sha256"])
    return build, result, metrics, receipt


def publish(directory, request, design, layout, phase):
    name, side = request["fixture"], request["revision"]
    kwargs, expected = fixture(name, side, design)
    donor = expected["donor"] if request["phase"] == "seeded" else None
    phase("build_solve_extract")
    build, result, metrics, receipt = measure(
        kwargs, side, design["ipopt_options_for_all_workflows"], layout, donor=donor,
    )
    phase("audit_and_publish")
    if build is None:
        run.publish(directory, request, "not_run", metrics=metrics, **receipt)
        return
    signature = receipt["signature"]
    metrics.update(layout_sha256=signature["layout_sha256"], ordered_start_sha256=signature["ordered_sha256"])
    run.atomic_gzip_json(directory / "start.json.gz", sw.serializable(dict(iteration=request["ordinal"], **receipt)))
    run.atomic_gzip_json(directory / "verified-start.json.gz", dict(
        iteration=request["ordinal"], physical_start_sha256=metrics["start_sha256"], signature=signature,
    ))
    if metrics["native_status"] != 0:
        run.publish(directory, request, "native_rejection", metrics=sw.serializable(metrics))
        return
    audit = sw.check_primal(build, result, kwargs, name, design["settings"]["snapshot_tolerances"])
    if "costs" in audit:
        parts = audit["costs"]
        metrics.update(physical_objective=sum(parts.values()),
                       operating_cost=sum(value for key, value in parts.items() if key != "load_shedding_cost"),
                       ens_mwh=audit.get("metrics", {}).get("energy_not_served_mwh"))
    run.publish(directory, request, "accepted" if audit["passed"] else "audit_rejection",
                **sw.serializable(dict(metrics=metrics, result=result, audit=audit)))


def serve(root, directory, fd, *, read_design=closeout.archived_protocol, check=closeout.check_binding,
          status_reader=run.status):
    sw.watch_supervisor(fd)
    bound = run.read(root / "binding.json")
    digest = run.sha256_path(root / "binding.json")
    closeout.verify_authority(root, digest)
    design = read_design(root)
    check(bound, design)
    binding.verify_harness(bound["harness"])
    req = run.read(directory / "request.json")
    state = status_reader(root)
    unit, attempt = state["pending"][0], state["attempts"][-1]
    deadline = monotonic() + 5.
    while not (directory / "launch.json").exists() and monotonic() < deadline:
        sleep(.01)
    if (req != dict(**unit, ordinal=attempt["ordinal"], binding_sha256=digest)
            or directory != root / attempt["path"] or (directory / "supervision.json").exists()
            or run.read(directory / "launch.json")["pid"] != os.getpid()):
        raise ValueError("Worker has no matching live reservation")
    side = unit["revision"]
    study_binding.verify_source(closeout.PROTOCOL, side, design["source_hashes"][side])
    verify_runtime(design, side)

    def phase(name):
        run.atomic_json(directory / "phase.json", dict(phase=name, utc=run.utc()))

    publish(directory, req, design, bound["layouts"][side][unit["fixture"]], phase)


def main():
    action, *args = sys.argv[1:]
    if action in {"admit", "verify-runtime"} and len(args) == 1:
        design = closeout.protocol()
        side = args[0]
        if action == "admit":
            print(json.dumps(admit(design, side), allow_nan=False))
        else:
            verify_runtime(design, side)
            print("{}")
    elif action == "work" and len(args) == 3:
        output, name, fd = args
        root = closeout.valid_root(Path(output))
        if not name.startswith("attempt-") or Path(name).name != name:
            raise ValueError("Expected a supervised closeout attempt")
        serve(root, root / "attempts" / name, int(fd))
    else:
        raise ValueError("Expected admit, verify-runtime or a supervised work request")


if __name__ == "__main__":
    main()
