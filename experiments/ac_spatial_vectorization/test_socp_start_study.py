"""Exercise the real IPOPT handoff with a fake native entry, and disk recovery."""

from functools import partial
import os
from pathlib import Path
import subprocess
import sys
from time import sleep
from types import SimpleNamespace
from unittest.mock import patch

import cvxpy as cp
import numpy as np
import pytest

from cvxopf import Load, NondispatchableUnit, OPFOptions, StorageUnitIdeal
from cvxopf.testcases import case9
from experiments.case118_tracy_2021 import e3_prepared

from . import run, socp_start_study as s, socp_start_worker as w, study, study_binding, test_study
from . import study_worker as sw


MODULE = f"{run.PACKAGE}.test_socp_start_study"
CASES = ("nominal-case118", "hour-6047")
BOUND_SETTINGS = study_binding.settings()


def donor_fixture():
    kwargs = dict(
        case=case9(), formulation="ac", T=2, automatic_sparse_dispatch=False,
        loads=[Load(bus=5, device_id="load", p_load_mw=50, q_load_mvar=10, shedding_cost_per_mwh=5000)],
        nondispatchable=[NondispatchableUnit(bus=7, p_available=30, apparent_power_rating=40, device_id="pv")],
        storage=[StorageUnitIdeal(bus=5, apparent_power_rating=20, capacity=50, initial_soc=12,
                                  terminal_constraint="equality", terminal_soc=10, device_id="battery")],
        options=OPFOptions(numerical_preparation=e3_prepared.policy("ac", "component_first")),
    )
    donor = sw.build_model(w.donor_kwargs(kwargs))
    pairs = donor.data["voltage_product_pairs"]
    theta = np.array([[.01, -.02, .03, .02, .00, .04, .02, -.01, -.03],
                      [.04, -.03, .01, .02, -.01, .03, .01, .00, -.04]])
    edge = theta[:, pairs[:, 0]] - theta[:, pairs[:, 1]]
    result = dict(status="optimal_inaccurate", w=np.ones_like(theta), W_re=np.cos(edge), W_im=np.sin(edge),
                  Pg=np.array([[1., 2., 3.], [4., 5., 6.]]), Qg=np.array([[3., 2., 1.], [6., 5., 4.]]),
                  b=np.array([[3.], [-1.]]), b_q=np.array([[1.], [-1.]]), soc=np.array([[9.], [10.]]),
                  p_nd=np.array([[2.], [3.]]), q_nd=np.array([[1.], [2.]]),
                  load_shed_fraction=np.array([[.25], [.5]]))
    return kwargs, donor, result


def admission(kwargs, *, build_factory=None, check=lambda _: None, options=None):
    return sw.measure(kwargs, "combined", options or BOUND_SETTINGS["pair_options"], admission=True,
                      build_factory=build_factory, check_handoff=check)[-1]


def test_prepared_donor_can_seed_despite_failed_audits():
    kwargs, donor, result = donor_fixture()
    candidate, report, *_ = w.donor_result(donor, result)
    assert candidate is not None
    assert report["relaxed"]["feasible"] is False and report["recovery"]["ac_feasible"] is False
    assert w.donor_result(donor, dict(result, w=None))[0] is None
    ordinary = admission(kwargs)["signature"]
    assigned = None

    def build():
        nonlocal assigned
        ac = sw.build_model(kwargs)
        assert w.identities(ac) == w.identities(donor)
        assigned = w.assign_seed(ac, kwargs["case"], candidate)
        np.testing.assert_array_equal(ac.variables["soc"].value, [[12., 9., 10.]])
        np.testing.assert_array_equal(ac.variables["Pg"].value, result["Pg"].T / 100)
        np.testing.assert_array_equal(ac.variables["load_shed_fraction"].value, [[.25, .5]])
        np.testing.assert_array_equal(ac.variables["q_nd"].value, [[1., 2.]])
        return ac

    seeded = admission(kwargs, build_factory=build,
                       check=lambda signature: w.verify_entry(ordinary, signature, seed_sha=sw.e3.input_digest(assigned)))
    signature = seeded["signature"]
    assert signature["layout_sha256"] == ordinary["layout_sha256"]

    def changed_bound():
        ac = build()
        ac.prob = cp.Problem(ac.prob.objective, [*ac.prob.constraints, ac.variables["v"][0, 0] >= .95])
        return ac

    def verify(observed):
        w.verify_entry(ordinary, observed, seed_sha=sw.e3.input_digest(assigned))

    with pytest.raises(ValueError, match="layout, bounds or IPOPT options"):
        admission(kwargs, build_factory=changed_bound, check=verify)
    with pytest.raises(ValueError, match="layout, bounds or IPOPT options"):
        admission(kwargs, build_factory=build, check=verify,
                  options={**BOUND_SETTINGS["pair_options"], "tol": 1e-6})
    with pytest.raises(ValueError, match="did not use the mapped SOCP start"):
        admission(kwargs, check=verify)
    w.verify_entry(ordinary, ordinary, seed_sha=ordinary["physical_start_sha256"])

    transform = sw._cost_coordinates.transform_cost_coordinates

    def changed_cost_leaf(model):
        transformed, coordinates = transform(model)
        (shedding,) = (item for item in coordinates if item.coordinate.kind == "shedding")
        shedding.leaf.value = .75 * shedding.leaf.value
        return transformed, coordinates

    with patch.object(sw._cost_coordinates, "transform_cost_coordinates", changed_cost_leaf):
        with pytest.raises(ValueError, match="Bound physical start does not match the actual IPOPT handoff"):
            admission(kwargs, build_factory=build, check=verify)


def test_malformed_seed_stays_out_of_optimizer(tmp_path):
    kwargs, donor, result = donor_fixture()
    candidate, *_ = w.donor_result(donor, result)
    candidate["soc"] = [[9., 10.]]
    directory = tmp_path / "one"
    directory.mkdir()
    req = {"fixture": s.WINDOW, "ordinal": 1}
    run.atomic_immutable_json(directory / "request.json", req)
    bound = {"fixtures": {s.WINDOW: {"signature": admission(kwargs)["signature"]}}, "settings": BOUND_SETTINGS}
    with patch.object(sw.cyipopt, "Problem", side_effect=AssertionError("no native optimizer")):
        w.measure_ac(directory, req, bound, kwargs, None, lambda _: None,
                     donor={"identities_sha256": w.identities(donor), "candidate": candidate}, donor_ref={"fake": True})
    assert run.check_publication(directory, "seeded")["outcome"] == "not_run"


def fake_worker(root, directory, mode):
    req = run.read(directory / "request.json")
    phase, case = req["phase"], req["fixture"]
    sleep(.075)
    if phase == "donor":
        has_seed = case != s.WINDOW
        run.publish(directory, req, "recovered_candidate" if has_seed else "no_usable_seed",
                    candidate={"Vm": [1.]} if has_seed else None, metrics={"workflow_seconds": 1.})
    else:
        start = "solve" if phase == "seeded" and mode == "same-start" else phase
        for key, payload in (("start", {}), ("verified-start", {"physical_start_sha256": start})):
            run.atomic_gzip_json(directory / (key + ".json.gz"), {"iteration": req["ordinal"], **payload})
        donor = (s.donor_reference(root, root / "attempts/attempt-000002") if phase == "seeded" else None)
        run.publish(directory, req, "accepted", audit={"passed": True}, donor=donor,
                    result={"Pg": [1.]}, metrics=dict(start_sha256=start, native_status=0,
                    build_to_extraction_seconds=2. if phase == "seeded" else 6.,
                    layout_sha256="layout", native_options_sha256="options", ordered_start_sha256=start,
                    physical_objective=10., operating_cost=10., ens_mwh=None))
    if phase == "seeded" and mode == "hold":
        run.atomic_immutable_json(directory / "waiting.json", {})
        sleep(120)


def fake_execute(root, digest, mode, resume):
    s.CASES = CASES
    supervise = run.supervise

    def quick(command, directory, output, limits, *args, **kwargs):
        return supervise(command, directory, output, {**limits, "poll_seconds": .02}, *args, **kwargs)

    def command(root, directory, unit):
        program = "nonexistent-socp-rehearsal-command" if mode == "launch-failure" else sys.executable
        return ([program, "-B", "-m", MODULE, "worker", str(root), str(directory), mode], os.environ.copy())

    def after(directory):
        if mode == "settled-stop" and run.read(directory / "request.json")["phase"] == "donor":
            raise KeyboardInterrupt

    with patch.object(run, "supervise", quick):
        outcome = s.execute(root, digest, resume=resume, command=command, verify=lambda *_: None, after=after,
                            rss_reader=lambda _: None if mode == "monitor-failure" else 10.)
    print(outcome)


def test_stop_resume_and_donor_reuse(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "CASES", CASES)
    bound = dict(schema=s.SCHEMA, work=s.work(), revision=s.REVISION, source_binding_sha256=s.SOURCE_SHA256,
                 settings=BOUND_SETTINGS, margins=study.MARGINS, fixtures={k: {} for k in CASES})
    path = tmp_path / "binding.json"
    run.atomic_immutable_json(path, bound)
    digest = run.sha256_path(path)

    def launch(mode, *, resume=True):
        return subprocess.Popen(
            [sys.executable, "-B", "-m", MODULE, mode, str(tmp_path), digest, str(int(resume))],
            cwd=run.ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )

    assert "approval" in finish(launch("normal", resume=False), code=1)
    run.atomic_immutable_json(tmp_path / "authority.json", dict(binding_sha256=digest, independent_review="test"))
    assert "operator_stop" in finish(launch("settled-stop", resume=False))
    assert len(run.read(tmp_path / "progress.json")["terminal"]) == 1
    assert len(s.status(tmp_path)["terminal"]) == 2
    for ordinal in (3, 4):
        child = launch("hold")
        try:
            test_study.wait_path(tmp_path / "attempts" / f"attempt-{ordinal:06d}" / "waiting.json")
            run.request_stop(tmp_path)
            assert "operator_stop" in finish(child)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    donor = tmp_path / "attempts/attempt-000002/completion.json"
    fingerprint = run.sha256_path(donor)
    assert "launch_failure" in finish(launch("launch-failure"))
    assert "monitoring_failure" in finish(launch("monitor-failure"))
    assert "complete" in finish(launch("same-start"))
    assert run.sha256_path(donor) == fingerprint
    state = s.report(tmp_path)
    assert not state["pending"]
    first, second = state["comparison"]
    assert first["pair"]["ordinary_over_seeded"] == 2.
    assert first["pair"]["same_native_start"] is True
    assert second["control_start"] == "causal" and second["ordinary"]["disposition"] == "accepted"
    assert second["seeded"]["disposition"] == "not_run"
    assert second["seed_availability"] == "no_usable_seed"
    assert sum(a["phase"] == "donor" for a in state["attempts"]) == 2
    assert len([a for a in state["attempts"] if a["phase"] == "seeded" and a["disposition"] == "accepted"]) == 1
    assert "complete" in finish(launch("normal"))
    assert s.status(tmp_path)["attempts"] == state["attempts"]


def test_donor_clock_includes_eligibility_excludes_reporting(monkeypatch):
    class CandidateArray:
        def __array__(self, dtype=None):
            nonlocal now
            now += 2.
            return np.array([1.], dtype=dtype)

    now = 0.

    def recover(*_):
        nonlocal now
        now += 3.
        return dict(candidate={"Vm": CandidateArray()}, available=True)

    def audit(*_):
        nonlocal now
        now += 7.
        return dict(available=True, complete=True, feasible=False, residuals={})

    monkeypatch.setattr(w, "perf_counter", lambda: now)
    monkeypatch.setattr(w, "recover_socp_voltage", recover)
    monkeypatch.setattr(w, "audit_socp_relaxation", audit)
    candidate, _, workflow, diagnostics = w.donor_result(None, None)
    assert candidate is not None and workflow == 5. and diagnostics == 7.


@pytest.mark.parametrize(("case", "index"), [("large-deficit", 7), (s.WINDOW, 19)])
def test_replay_accepted_multistep_through_publication_and_report(tmp_path, monkeypatch, case, index):
    archive = s.SOURCE / f"upgraded/attempts/attempt-{index:06d}/sample-01"
    if not s.SOURCE.exists():
        pytest.skip("Retained dependency study unavailable")
    record = run.check_publication(archive, "solve")
    assert record["outcome"] == "accepted"
    result = record["result"]
    signature = dict(run.read(archive / "verified-start.json.gz")["signature"], layout_sha256="rehearsal")
    bound = dict(schema=s.SCHEMA, work=s.work(), revision=s.REVISION, source_binding_sha256=s.SOURCE_SHA256,
                 settings=BOUND_SETTINGS, margins=study.MARGINS, fixtures={k: {"signature": signature} for k in s.CASES})
    run.atomic_immutable_json(tmp_path / "binding.json", bound)
    req = dict(id=s.unit_id(case, "solve"), fixture=case, ordinal=1, phase="solve", revision="combined",
               binding_sha256=run.sha256_path(tmp_path / "binding.json"))
    directory = run.reserve(tmp_path, 1, req)
    build = SimpleNamespace(data={}, expressions={})  # No build.data["delta"] on this path.
    monkeypatch.setattr(sw, "measure", lambda *args, **kw: (
        build, result, dict(record["metrics"]), dict(signature=signature),
    ))

    def replay_audit(_, observed, *args, **kw):
        assert observed is result
        return record["audit"]

    monkeypatch.setattr(sw, "check_primal", replay_audit)
    monkeypatch.setattr(w.dependency_6047, "audit_result", replay_audit)
    window = SimpleNamespace(verify_hourly_inputs=lambda _: None) if case == s.WINDOW else None
    w.measure_ac(directory, req, bound, {"delta": .5}, window, lambda _: None)
    run.atomic_immutable_json(directory / "supervision.json", dict(
        disposition="exited", returncode=0, samples=1, child_reaped=True, worker_seconds=2.,
    ))
    row = next(item for item in s.report(tmp_path)["comparison"] if item["fixture"] == case)
    assert row["ordinary"]["disposition"] == "accepted"
    assert row["ordinary"]["metrics"]["curtailment_mwh"] == pytest.approx(np.sum(result["curtailment"]) * .5)


def finish(child, code=0):
    try:
        output, _ = child.communicate(timeout=35)
        assert child.returncode == code, output
        return output
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


if __name__ == "__main__":
    action, root, *args = sys.argv[1:]
    root = Path(root)
    (partial(fake_worker, root, Path(args[0]), args[1]) if action == "worker"
     else partial(fake_execute, root, args[0], action, bool(int(args[1]))))()
