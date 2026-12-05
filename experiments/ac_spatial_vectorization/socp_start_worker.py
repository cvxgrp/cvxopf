"""Build, audit and measure an SOCP donor or one of its two AC controls."""

from dataclasses import replace
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import sys
from time import monotonic, perf_counter, sleep

import clarabel
import cvxpy as cp
import numpy as np

from cvxopf import audit_socp_relaxation, recover_socp_voltage
from cvxopf.network import make_branch_admittance, reindex_case_to_consecutive
from experiments.case118_tracy_2021 import e3_prepared

from . import dependency_6047, dependency_study, run, socp_start_study as study, study_binding
from . import study_worker as sw


CLARABEL_OPTIONS = e3_prepared.DEFAULT_PROTOCOL["socp_options"]
DEVICE_CHANNELS = ("Pg", "Qg", "b", "b_q", "soc", "p_nd", "q_nd", "load_shed_fraction")
IDENTITIES = ("ext_to_int", "gen_bus", "branch_from_bus_external", "branch_to_bus_external",
              "storage_device_ids", "storage_bus", "nd_bus", "load_device_ids",
              "sheddable_load_device_ids")


class NoUsableSeed(ValueError):
    """A returned primal cannot supply a complete AC starting point."""


def clarabel_runtime():
    settings = clarabel.DefaultSettings()
    for name, value in dict(CLARABEL_OPTIONS, verbose=False).items():
        setattr(settings, name, value)
    dist = distribution("clarabel")
    binaries = {str(path): run.sha256_path(dist.locate_file(path)) for path in dist.files or ()
                if path.suffix in {".so", ".pyd", ".dylib", ".dll"}}
    if not binaries:
        raise ValueError("Cannot fingerprint the installed CLARABEL binary")
    resolved = {name: getattr(settings, name) for name in dir(settings)
                if not name.startswith("_") and not callable(getattr(settings, name))}
    return sw.serializable(dict(version=dist.version, native_extensions=binaries, settings=resolved))


def fixture(name):
    if name == dependency_study.WINDOW:
        window = dependency_6047.load_fixture()
        return window.kwargs(), window.provenance, window
    _, metadata, kwargs = sw.fixture_inputs(name, None)
    return kwargs, sw.experience(name, metadata, kwargs), None


def donor_kwargs(kwargs):
    donor = dict(kwargs, formulation="socp")
    if "T" in kwargs:
        donor["options"] = replace(kwargs["options"], numerical_preparation=e3_prepared.policy("socp"))
    return donor


def identities(build):
    return sw.e3.input_digest({key: build.data[key] for key in IDENTITIES if key in build.data})


def assign_seed(build, case, candidate):
    """Transfer time-first public values and reconstruct AC power-flow auxiliaries."""
    variables = {var.name(): var for var in build.prob.variables()}
    channels = set(variables).intersection(DEVICE_CHANNELS)
    names = {"Vm", "Va_deg"} | channels
    if set(candidate) != names:
        raise NoUsableSeed("Donor primal does not match the AC device namespace")
    values = {key: np.asarray(candidate[key], dtype=float) for key in names}
    if not all(np.isfinite(value).all() for value in values.values()):
        raise NoUsableSeed("Nonfinite donor primal")
    multi = "T" in build.data
    shape = (build.data["T"], build.data["nb"]) if multi else (build.data["nb"],)
    vm, va = values["Vm"], values["Va_deg"]
    if vm.shape != shape or va.shape != shape:
        raise NoUsableSeed("Wrong voltage or angle shape")
    theta = np.deg2rad(va)
    v = vm * np.exp(1j * theta)
    internal, _ = reindex_case_to_consecutive(case)
    adm = make_branch_admittance(internal)
    i, j = build.data["E"]
    y = build.data["Ybus"]
    terms = v[..., i] * np.conj(v[..., j] * y[i, j])
    nodal = v * np.conj((y @ v.T).T)
    vf, vt = v[..., adm.from_bus], v[..., adm.to_bus]
    sf = vf * np.conj(adm.yff * vf + adm.yft * vt)
    st = vt * np.conj(adm.ytf * vf + adm.ytt * vt)
    desired = dict(P_vec=terms.real, Q_vec=terms.imag, p=nodal.real, q=nodal.imag,
                   branch_p_from_pu=sf.real, branch_q_from_pu=sf.imag,
                   branch_p_to_pu=st.real, branch_q_to_pu=st.imag,
                   v=vm if multi else vm[:, None], theta=theta if multi else theta[:, None])
    desired.update({key: values[key] / build.data["baseMVA"] if key in {"Pg", "Qg"} else values[key]
                    for key in channels})
    if multi and "soc" in desired:
        # Public results contain end-of-step energies only. The initial
        # energy is fixed by the shared request, not estimated by the donor.
        if desired["soc"].shape != (build.data["T"], len(build.data["storage_initial_soc"])):
            raise NoUsableSeed("Wrong end-of-step battery energy shape")
        desired["soc"] = np.vstack((build.data["storage_initial_soc"], desired["soc"]))
    if set(desired) != set(variables):
        raise ValueError("Unexpected AC starting-value namespace")
    for name, value in desired.items():
        var = variables[name]
        value = value.T if multi else value
        if value.shape != var.shape or not np.isfinite(value).all():
            raise NoUsableSeed(f"Invalid {name} seed")
        # Attribute bounds may need roundoff cleanup; physical constraints
        # and the audited AC result are never changed.
        try:
            var.value = value.copy()
        except ValueError as error:
            projected = var.project(value)
            if not np.allclose(projected, value, atol=1e-7, rtol=0):
                raise NoUsableSeed(f"{name} cannot be assigned without changing the donor") from error
            var.value = projected
            value = projected
        desired[name] = value
    return desired


def donor_result(build, result):
    """Time recovery; independently record relaxation diagnostics outside that clock."""
    start = perf_counter()
    recovery = recover_socp_voltage(build, result)
    candidate = recovery.get("candidate") if recovery["available"] else None
    if not candidate or not all(np.isfinite(np.asarray(value)).all() for value in candidate.values()):
        candidate = None
    recovery_seconds = perf_counter() - start
    start = perf_counter()
    relaxed = audit_socp_relaxation(build, result)
    reporting_seconds = perf_counter() - start
    diagnostics = dict(
        relaxed={key: relaxed[key] for key in ("available", "complete", "feasible", "residuals")},
        recovery={key: recovery.get(key) for key in ("available", "reason", "ac_feasible",
                                                     "exact_product_recovery", "cycle_summary", "product_summary")},
        recovered_ac_residuals=(recovery.get("ac_audit") or {}).get("residuals"),
    )
    return candidate, diagnostics, recovery_seconds, reporting_seconds


def measure_donor(directory, req, kwargs, phase):
    phase("socp_build_solve_extract_recover")
    start = perf_counter()
    build = sw.build_model(donor_kwargs(kwargs))
    failure = None
    try:
        build.solve(solver="CLARABEL", warm_start=False, **CLARABEL_OPTIONS)
    except cp.error.SolverError as error:
        failure = str(error)
    result = sw.extract_results(build)
    elapsed = perf_counter() - start
    candidate, diagnostics, recovery, reporting = donor_result(build, result)
    phase("publish_donor")
    native = getattr(build.preparation_evidence, "native", None) or {}
    stats = build.prob.solver_stats
    run.publish(directory, req, "recovered_candidate" if candidate is not None else "no_usable_seed", **sw.serializable(dict(
        candidate=candidate, result=result, diagnostics=diagnostics, error=failure, identities_sha256=identities(build),
        metrics=dict(status=result["status"], native_status=native.get("status"),
                     iterations=getattr(stats, "num_iters", None), native_seconds=getattr(stats, "solve_time", None),
                     build_to_extraction_seconds=elapsed, recovery_and_eligibility_seconds=recovery,
                     reporting_audit_seconds=reporting, workflow_seconds=elapsed + recovery),
    )))


def ac_options(name, bound):
    key = "probe_options" if name == sw.study.PROBE else "pair_options"
    return bound["settings"][key]


def ac_admission(bound):
    records = {}
    for name in study.CASES:
        kwargs, evidence, window = fixture(name)
        _, _, _, receipt = sw.measure(
            kwargs, "combined", ac_options(name, bound), admission=True,
            build_factory=window.build if window else None,
            validate_build=window.verify_hourly_inputs if window else None,
            check_handoff=lambda _: None,
        )
        records[name] = dict(inputs=evidence, signature=receipt["signature"])
    return dict(fixtures=records, clarabel=clarabel_runtime())


def verify_entry(expected, signature, *, seed_sha=None):
    if any(signature[k] != expected[k] for k in ("layout_sha256", "native_options", "adapter_warm_start")):
        raise ValueError("AC layout, bounds or IPOPT options differ from the admitted ordinary model")
    if seed_sha is None:
        if any(signature[k] != expected[k] for k in ("ordered_sha256", "physical_start_sha256")):
            raise ValueError("Ordinary start differs from the admitted initializer")
    elif signature["physical_start_sha256"] != seed_sha:
        raise ValueError("The actual IPOPT handoff did not use the mapped SOCP start")


def measure_ac(directory, req, bound, kwargs, window, phase, *, donor=None, donor_ref=None):
    name = req["fixture"]
    expected = bound["fixtures"][name]["signature"]
    seed = None

    def build_ac():
        nonlocal seed
        build = sw.build_model(kwargs)
        if donor is not None:
            if donor["identities_sha256"] != identities(build):
                raise ValueError("Donor device, bus or branch order differs from the AC model")
            seed = assign_seed(build, kwargs["case"], donor["candidate"])
        elif window:
            window.assign_causal_start(build)
        return build

    def check(signature):
        # Receipt-only work: the shared observer excludes this from the clock.
        verify_entry(expected, signature, seed_sha=None if seed is None else sw.e3.input_digest(seed))

    phase("ac_build_start_solve_extract")
    start = perf_counter()
    try:
        build, result, metrics, receipt = sw.measure(
            kwargs, "combined", ac_options(name, bound), build_factory=build_ac,
            validate_build=window.verify_hourly_inputs if window else None,
            check_handoff=check,
        )
    except NoUsableSeed as error:
        run.publish(directory, req, "not_run", donor=donor_ref, reason=str(error),
                    metrics=dict(observed_public_seconds=perf_counter()-start))
        return
    phase("audit_and_publish")
    metrics.update(layout_sha256=receipt["signature"]["layout_sha256"],
                   ordered_start_sha256=receipt["signature"]["ordered_sha256"])
    run.atomic_gzip_json(directory / "start.json.gz", sw.serializable(dict(iteration=req["ordinal"], **receipt)))
    run.atomic_gzip_json(directory / "verified-start.json.gz", dict(
        iteration=req["ordinal"], physical_start_sha256=metrics["start_sha256"],
        signature=receipt["signature"], donor=donor_ref,
    ))
    if metrics["native_status"] != 0:
        run.publish(directory, req, "native_rejection", donor=donor_ref, metrics=sw.serializable(metrics))
        return
    if window:
        named = {k: e.value for k, e in build.expressions.items()
                 if k in {"generator_cost", "storage_cost"} and e.is_scalar()}
        audit = dependency_6047.audit_result(window, result or {}, metrics["native_status"], named_costs=named)
    elif result is not None:
        audit = sw.check_primal(build, result, kwargs, name, bound["settings"]["snapshot_tolerances"])
    else:
        audit = dict(passed=False, reason="No public AC primal after native success")
    if "costs" in audit:
        costs = audit["costs"]
        metrics.update(physical_objective=sum(costs.values()),
                       operating_cost=sum(v for k, v in costs.items() if k != "load_shedding_cost"),
                       ens_mwh=audit.get("metrics", {}).get("energy_not_served_mwh"))
        if result.get("curtailment") is not None:
            metrics["curtailment_mwh"] = float(np.sum(result["curtailment"]) * kwargs.get("delta", 1.))
    run.publish(directory, req, "accepted" if audit["passed"] else "audit_rejection",
                **sw.serializable(dict(donor=donor_ref, metrics=metrics, result=result, audit=audit)))


def serve(root, directory, fd):
    os.fstat(fd)
    sw.watch_supervisor(fd)
    bound = run.read(root / "binding.json")
    digest = run.sha256_path(root / "binding.json")
    sw.study.verify_authority(root, digest)
    study.check_binding(bound)
    if Path(sys.executable) != Path(bound["environment"]["executable"]):
        raise ValueError("Worker did not use the bound upgraded interpreter")
    study_binding.check_imports(root, "combined")
    if any(os.environ.get(k) != v for k, v in sw.study.THREADS.items()):
        raise ValueError("Worker does not have the bound single-thread environment")
    req = run.read(directory / "request.json")
    state = study.status(root)
    unit = state["pending"][0]
    attempt = state["attempts"][-1]
    deadline = monotonic() + 5
    while not (directory / "launch.json").exists() and monotonic() < deadline:
        sleep(.01)
    if (req != dict(**unit, ordinal=attempt["ordinal"], binding_sha256=digest)
            or directory != root / attempt["path"] or (directory / "supervision.json").exists()
            or run.read(directory / "launch.json")["pid"] != os.getpid()):
        raise ValueError("Worker has no matching live reservation")
    kwargs, evidence, window = fixture(unit["fixture"])
    if evidence != bound["fixtures"][unit["fixture"]]["inputs"]:
        raise ValueError("Actual fixture differs from the binding")

    def phase(name):
        run.atomic_json(directory / "phase.json", dict(phase=name, utc=run.utc()))

    if unit["phase"] == "donor":
        if clarabel_runtime() != bound["clarabel"]:
            raise ValueError("Actual donor CLARABEL binary or solver settings changed")
        measure_donor(directory, req, kwargs, phase)
    else:
        donor = ref = None
        if unit["phase"] == "seeded":
            donor_dir = root / state["terminal"][study.unit_id(unit["fixture"], "donor")]["path"]
            donor = run.check_publication(donor_dir, "donor")
            ref = study.donor_reference(root, donor_dir)
        measure_ac(directory, req, bound, kwargs, window, phase, donor=donor, donor_ref=ref)


def main():
    action, *args = sys.argv[1:]
    if action == "admit" and len(args) == 1:
        print(json.dumps(ac_admission(run.read(Path(args[0]))), allow_nan=False))
    elif action == "clarabel" and not args:
        print(json.dumps(clarabel_runtime(), allow_nan=False))
    elif action == "work" and len(args) == 3:
        root, attempt, fd = args
        if Path(attempt).name != attempt:
            raise ValueError("Invalid attempt directory")
        root = Path(root).resolve()
        serve(root, root / "attempts" / attempt, int(fd))
    else:
        raise ValueError("Expected admission, runtime settings, or supervised work")


if __name__ == "__main__":
    main()
