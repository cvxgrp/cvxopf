"""Solver-free checks for the work matrix, real archive, and hour-6047 input."""

from copy import deepcopy
import json
import subprocess
import sys

import cvxpy as cp
import cyipopt
import pytest

from . import dependency_study as study, dependency_6047 as window
from . import run, study_binding, study as original


def test_cohorts_have_approved_order_and_no_replayed_baselines():
    pinned, upgraded = (study.work_matrix(stack) for stack in ("pinned", "upgraded"))
    assert [(u["fixture"], u["revision"]) for u in pinned[:4]] == [
        (study.WINDOW, "combined"), (study.WINDOW, "baseline"),
        (original.PROBE, "limits-only"), (original.PROBE, "combined"),
    ]
    assert [(u["fixture"], u["revision"]) for u in pinned[4:]] == [
        (case, "combined") for case in original.CASES
    ]
    assert upgraded == original.work_matrix() + pinned[:2]
    assert [len(work) for work in (pinned, upgraded)] == [11, 20]
    assert [sum(len(u["repetitions"]) for u in work) for work in (pinned, upgraded)] == [15, 28]
    assert [sum(u["fixture"] == original.PROBE for u in work) for work in (pinned, upgraded)] == [2, 4]
    reused = study.reused_groups()
    assert sum(len(u["repetitions"]) for u in reused) == 13
    assert not {u["id"] for u in reused} & {u["id"] for u in pinned}
    assert {u["id"] for u in reused + pinned} == {u["id"] for u in upgraded}


@pytest.fixture(autouse=True)
def forbid_native_solve(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Dependency-study rehearsal entered an optimizer")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    # The explicit handoff rehearsal exercises the public solve method in
    # isolated children with the existing fake-native admission observer.
    monkeypatch.setattr(cyipopt, "Problem", forbidden)


def test_historical_admission_uses_only_unchanged_receipts():
    if not study.HISTORICAL.exists():
        pytest.skip("Retained production-study archive not available")
    admitted = study.admit_retained()
    assert admitted["binding_sha256"] == study.HISTORICAL_SHA
    assert set(admitted["samples"]) == {
        f"{u['id']}:{repeat}" for u in study.reused_groups() for repeat in u["repetitions"]
    }


@pytest.mark.parametrize("channel", ["physical_start", "applied_options"])
def test_historical_admission_checks_observed_handoff(monkeypatch, channel):
    if not study.HISTORICAL.exists():
        pytest.skip("Retained production-study archive not available")
    actual_read = run.read
    observed_path = study.HISTORICAL / "attempts/attempt-000001/sample-01/start.json.gz"

    def read(path):
        record = actual_read(path)
        if path == observed_path:
            if channel == "physical_start":
                record[channel]["Pg"][0] += 1
            else:
                record[channel]["tol"] *= 10
        return record

    # Leave the expected signature and all retained files untouched.
    monkeypatch.setattr(run, "read", read)
    with pytest.raises(ValueError, match="Historical start, options or timing differs"):
        study.admit_retained()


def test_invalid_archive_cannot_be_admitted(tmp_path):
    (tmp_path / "binding.json").write_text("{}")
    (tmp_path / "authority.json").write_text("{}")
    with pytest.raises(ValueError, match="separate approval"):
        study.admit_retained(tmp_path)


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    root = tmp_path_factory.mktemp("dependency-builders")
    hashes = study.snapshot_sources(root)
    return root, hashes


def test_limits_only_uses_current_helper_and_old_maps(sources):
    root, hashes = sources
    ac_file = study_binding.AC_FILE
    before, _, after = study_binding.limit_source(root / "sources/baseline" / ac_file)
    _, ci_helper, _ = study_binding.limit_source(root / "sources/combined" / ac_file)
    assert study_binding.limit_source(root / "sources/limits-only" / ac_file) == (before, ci_helper, after)
    assert hashes["baseline"].keys() == hashes["limits-only"].keys()
    assert {k for k, v in hashes["baseline"].items() if hashes["limits-only"][k] != v} == {ac_file}


@pytest.fixture(scope="module")
def fixture():
    if not window.PRIMARY.exists():
        pytest.skip("Retained hour-6047 primary not available")
    return window.load_fixture()


def test_hour_6047_archived_control_passes_and_mutations_fail(fixture):
    from experiments.case118_spacetime_pq_replay import hour6047_isolated_timed as control

    if not control.CONTROL.exists():
        pytest.skip("Retained hour-6047 control not available")
    arm, _ = control.control_evidence()
    retained = run.check_publication(control.CONTROL / arm["path"], "solve")
    result = retained["result"]
    native = retained["metrics"]["native_status"]
    audit = window.audit_result(fixture, result, native)
    assert audit["passed"], audit
    assert audit["ens_mwh"] is None
    for channel, row, residual, minimum in (
        ("p_net", 1, "ac_active_balance_pu_abs", 1e-6),
        ("soc", 2, "terminal_soc_mwh_abs", 1e-3),
    ):
        damaged = deepcopy(result)
        damaged[channel][row][0] += 1.0
        rejected = window.audit_result(fixture, damaged, native)
        assert not rejected["passed"]
        assert rejected["residuals"][residual] > minimum
    assert not window.audit_result(fixture, result, 1)["passed"]
    without_storage_cost = {key: value for key, value in result.items() if key != "storage_cost"}
    assert "storage_cost" in window.audit_result(fixture, without_storage_cost, native)["reason"]
    wrong_storage_cost = dict(result, storage_cost=result["storage_cost"] + 1)
    rejected = window.audit_result(fixture, wrong_storage_cost, native)
    assert not rejected["passed"]
    assert rejected["residuals"]["storage_cost_abs"] > rejected["limits"]["storage_cost_abs"]


def test_hour_6047_production_handoffs_match_without_ipopt(fixture, sources):
    root, _ = sources
    # Running each arm in a fresh process avoids cross-importing production modules.
    script = """
import json
import sys
from pathlib import Path
from unittest.mock import patch
from experiments.ac_spatial_vectorization import dependency_6047 as window, study_binding
root, side = Path(sys.argv[1]), sys.argv[2]
study_binding.check_imports(root, side)
fixture = window.load_fixture()
record = window.admit(fixture, side)

def reject(fragment):
    try:
        window.admit(fixture, side)
    except ValueError as exc:
        assert fragment in str(exc), exc
    else:
        raise AssertionError("Admitted an incorrect hour-6047 model or start")

with patch.object(window.streaming, "assign_start", lambda *_: None):
    reject("Observed hour-6047 physical start differs")

if side == "combined":
    build = window.build_opf_multistep
    for channel in ("df_load_p", "df_load_q", "df_nd"):
        def change_second_hour(*args, **kwargs):
            kwargs[channel].iloc[1, 0] += 10
            return build(*args, **kwargs)

        with patch.object(window, "build_opf_multistep", change_second_hour):
            reject("Effective hour-6047 demand or renewable availability differs")
print(json.dumps(record))
"""
    records = [
        json.loads(subprocess.check_output(
            [sys.executable, "-B", "-c", script, str(root), side],
            cwd=run.ROOT, env=original.environment_for(root / "sources" / side / "src"), timeout=60,
        ))
        for side in ("baseline", "combined")
    ]
    window.verify_admissions(*records)
    assert records[0]["inputs"] == fixture.provenance
    changed = deepcopy(records[1])
    changed["signature"]["physical_start_sha256"] = "incorrect start"
    with pytest.raises(ValueError, match="Unmatched"):
        window.verify_admissions(records[0], changed)


def test_window_worker_rejects_bad_bound_handoff_before_any_optimizer_call(fixture, sources, tmp_path):
    root, _ = sources
    script = """
import sys
from pathlib import Path
from unittest.mock import patch
import cvxpy as cp
import cyipopt
from experiments.ac_spatial_vectorization import dependency_6047 as window, dependency_worker
from experiments.ac_spatial_vectorization import study_binding, run

root, sample = map(Path, sys.argv[1:])
side = "combined"
study_binding.check_imports(root, side)
fixture = window.load_fixture()
admission = window.admit(fixture, side)
signature = admission["signature"]
signature["ordered_sha256"] = "not the bound layout"
sample.mkdir()
request = dict(id="hour-6047:combined", fixture="hour-6047", revision=side, ordinal=1)
run.atomic_immutable_json(sample / "request.json", request)
bound = dict(environment=dependency_worker.runtime(), settings=study_binding.settings(),
             fixtures={"hour-6047": admission["inputs"]}, starts={"hour-6047": {side: signature}})

class MockNative:
    def __init__(self, **kwargs):
        pass
    def add_option(self, *args):
        pass
    def solve(self, x0):
        raise AssertionError("The wrong handoff reached optimizer entry")

with patch.object(cyipopt, "Problem", MockNative):
    publish = dependency_worker.prepare(root, bound, request)
    try:
        publish(sample, request, phase=lambda _: None)
    except (ValueError, cp.error.SolverError) as exc:
        assert "differ from solver-free admission" in str(exc), exc
    else:
        raise AssertionError("Expected a rejected handoff")
assert not (sample / "completion.json").exists()
"""
    subprocess.run(
        [sys.executable, "-B", "-c", script, str(root), str(tmp_path / "sample")],
        cwd=run.ROOT, env=original.environment_for(root / "sources/combined/src"), timeout=60, check=True,
    )
