"""Exploratory shared SOCP primal start for the two bound PGLib 500 AC stacks.

Run from the repo: python -m experiments.ac_spatial_vectorization.pglib500_socp_start run RUN_NAME
The archived dependency study must be present. Uses a fresh results directory;
one CLARABEL solve, then one IPOPT solve per stack. No dual transfer or retries.
"""

from contextlib import chdir
import fcntl
import os
from pathlib import Path
import signal
import sys
from time import perf_counter
from unittest.mock import patch

import cyipopt
import numpy as np
from cvxopf import audit_socp_relaxation, extract_results, recover_socp_voltage
from cvxopf.network import make_branch_admittance, reindex_case_to_consecutive

from . import dependency_cohorts, dependency_worker, preflight, run, study, study_binding
from . import study_worker as sw

CASE = "pglib-500-goc"
SOURCE = run.RESULTS / "dependency_study_001"
MODULE = "experiments.ac_spatial_vectorization.pglib500_socp_start"
JOURNAL = dict(print_level=5, file_print_level=5, output_file="ipopt.log",
               timing_statistics="yes", print_timing_statistics="yes")


def write(path, **record):
    run.atomic_gzip_json(path, sw.serializable(dict(iteration=1, **record)))


def donor(out, kwargs):
    started = perf_counter()
    model = sw.build_model(dict(kwargs, formulation="socp"))
    model.solve(solver="CLARABEL")
    result = extract_results(model)
    solved = perf_counter()
    recovery = recover_socp_voltage(model, result)
    recovered = perf_counter()
    audit = audit_socp_relaxation(model, result)
    write(out / "result.json.gz", result=result,
          audit={k:audit[k] for k in ("available", "complete", "feasible", "residuals", "solver_statistics")},
          recovery={k:recovery.get(k) for k in ("available", "reason", "candidate", "exact_product_recovery",
                                                 "ac_feasible", "cycle_summary", "product_summary")},
          recovered_residuals=(recovery.get("ac_audit") or {}).get("residuals"),
          build_solve_extract_s=solved-started, recover_s=recovered-solved)
    if not recovery["available"] or result["status"] not in {"optimal","optimal_inaccurate"}:
        raise ValueError("No usable SOCP primal for initialization")


def seed_model(build, case, candidate):
    """Set every physical leaf: recovered voltage/dispatch and its implied AC powers."""
    data = build.data
    case_int, _ = reindex_case_to_consecutive(case)
    adm = make_branch_admittance(case_int)
    vm, va = (np.asarray(candidate[k]) for k in ("Vm", "Va_deg"))
    theta = np.deg2rad(va)
    v = vm * np.exp(1j * theta)
    i, j = data["E"]
    terms = v[i] * np.conj(data["Ybus"][i,j] * v[j])
    nodal = v * np.conj(data["Ybus"] @ v)
    vf, vt = v[adm.from_bus], v[adm.to_bus]
    sf, st = vf*np.conj(adm.yff*vf+adm.yft*vt), vt*np.conj(adm.ytf*vf+adm.ytt*vt)
    desired = dict(v=vm[:,None], theta=theta[:,None], P_vec=terms.real, Q_vec=terms.imag,
                   p=nodal.real, q=nodal.imag, Pg=np.asarray(candidate["Pg"])/data["baseMVA"],
                   Qg=np.asarray(candidate["Qg"])/data["baseMVA"], branch_p_from_pu=sf.real,
                   branch_q_from_pu=sf.imag, branch_p_to_pu=st.real, branch_q_to_pu=st.imag)
    variables = {v.name():v for v in build.prob.variables()}
    if desired.keys() != variables.keys():
        raise ValueError("Incomplete AC start")
    for name, var in variables.items():
        value = desired[name]
        if value.shape != var.shape or not np.isfinite(value).all():
            raise ValueError(f"Invalid {name} start")
        # Only permit roundoff when a recovered voltage is on a leaf bound.
        projected = var.project(value)
        np.testing.assert_allclose(projected, value, atol=1e-7, rtol=0)
        var.value = projected
    return {k:np.array(v.value, copy=True) for k,v in variables.items()}


def ac(out, stack, kwargs, bound):
    source = out.parent / "donor/result.json.gz"
    candidate = run.read(source)["recovery"]["candidate"]
    controls = bound["starts"][CASE]["combined"]
    flat_path = run.read(SOURCE / stack / "progress.json")["groups"][CASE+":combined"]["repetitions"]["1"]["path"]
    flat = run.read(SOURCE / stack / flat_path / "start.json.gz")
    assert flat["signature"] == controls
    state = {}
    original_adapter = sw.IPOPT.solve_via_data
    original_native = cyipopt.Problem

    def adapter(self, data, warm_start, verbose, solver_opts, solver_cache=None):
        assert not warm_start
        order = [v.name() for v in data["_bounds"].main_var]
        assert len(order) == len(seed) and set(order) == set(seed)
        state["expected"] = np.concatenate([seed[name].ravel(order="F") for name in order])
        return original_adapter(self, data, warm_start, verbose, solver_opts, solver_cache)

    class VerifyEntry:
        def __init__(self, **kw):
            self.native = original_native(**kw)
            self.options = {}
            for k in ("lb","ub","cl","cu"):
                assert sw.serializable(kw[k]) == flat[k], k

        def add_option(self,k,v):
            self.options[k] = v
            self.native.add_option(k,v)

        def solve(self,x0):
            assert "x0_sha256" not in state
            expected_options = dict(controls["native_options"])
            assert ({"linear_solver":"mumps","max_iter":3000} | self.options) == expected_options
            np.testing.assert_array_equal(x0, state["expected"])
            digest = sw.e3.input_digest(x0)
            if stack == "upgraded":
                assert digest == run.read(out.parent/"pinned/start.json.gz")["x0_sha256"]
            t = perf_counter()
            state["x0_sha256"] = digest
            write(out/"start.json.gz", x0=x0, x0_sha256=digest, source_sha256=run.sha256_path(source),
                  solver_options=self.options, journal_options=JOURNAL)
            for k,v in JOURNAL.items():
                self.native.add_option(k,v)
            state["record_s"] = perf_counter()-t
            t = perf_counter()
            vector, info = self.native.solve(x0)
            state.update(native_s=perf_counter()-t, native_status=int(info["status"]))
            return vector, info

    started = perf_counter()
    build = sw.build_model(kwargs)
    seed = seed_model(build, kwargs["case"], candidate)
    result = None
    exception = None
    with chdir(out), patch.object(sw.IPOPT,"solve_via_data",adapter), patch.object(cyipopt,"Problem",VerifyEntry):
        try:
            build.solve(**bound["settings"]["pair_options"])
            if build.prob.status in {"optimal","optimal_inaccurate"}:
                result = extract_results(build)
        except sw.cp.error.SolverError as error:
            exception = str(error)
    wall = perf_counter()-started-state.get("record_s",0)
    audit = sw.check_primal(build,result,kwargs,CASE,bound["settings"]["snapshot_tolerances"]) if result else None
    write(out/"result.json.gz",result=result,audit=audit,native_s=state.get("native_s"),
          native_status=state.get("native_status"), wall_s=wall,exception=exception,
          native_log=run.native_log(out/"ipopt.log"), x0_sha256=state.get("x0_sha256"))


def main():
    action, name, *args = sys.argv[1:]
    if Path(name).name != name or not name.startswith("pglib500_socp_start_"):
        raise ValueError("Use a fresh named pglib500_socp_start_ results directory")
    root = run.RESULTS / name
    if action == "worker":
        role,stack,fd = args
        sw.watch_supervisor(int(fd))
        cohort = SOURCE / stack
        bound = run.read(cohort/"binding.json")
        study_binding.verify_worker(cohort,bound,"combined")
        assert dependency_worker.runtime() == bound["environment"]
        assert run.sha256_path(cohort/"case500.m") == preflight.CASE500_SHA256
        fixture,meta,kwargs = sw.fixture_inputs(CASE,cohort/"case500.m")
        assert sw.experience(fixture, meta, kwargs) == bound["fixtures"][CASE]
        out = root / role
        if role == "donor":
            donor(out,kwargs)
        else:
            ac(out,stack,kwargs,bound)
    elif action == "run" and not args:
        dependency_cohorts.comparison_binding(SOURCE)
        if not run.read_rss(os.getpid()):
            raise RuntimeError("Host RSS must be observable")
        signal.signal(signal.SIGTERM, run.supervise_signals)
        root.mkdir(exist_ok=False)
        with (root/"supervisor.lock").open("x") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            for role,stack in (("donor","pinned"),("pinned","pinned"),("upgraded","upgraded")):
                out = root/role
                out.mkdir()
                cohort = SOURCE / stack
                bound = run.read(cohort/"binding.json")
                run.atomic_immutable_json(out/"request.json",dict(role=role,stack=stack,
                    builder=bound["revisions"]["combined"],binding_sha256=run.sha256_path(cohort/"binding.json"),
                    script_sha256=run.sha256_path(Path(__file__)), fixture=CASE))
                rec = run.supervise([bound["environment"]["executable"],"-B","-m",MODULE,"worker",name,role,stack],
                                    out,root,dict(bound["settings"]["limits"],wall_seconds=180),
                                    study.environment_for(cohort/"sources/combined/src"),lock.fileno(),journal_stop=True)
                print(role,rec,flush=True)
                if rec["disposition"] != "exited" or rec["returncode"] != 0:
                    raise RuntimeError(f"Stopped at {role}; see {out/'worker.log'}")
    else:
        raise ValueError(action)


if __name__ == "__main__":
    main()
