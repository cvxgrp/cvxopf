"""Check addendum scope, provenance and reporting without a numerical solve."""

from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
from time import sleep
from unittest.mock import patch

import pytest

from . import pr33_closeout as closeout, pr33_forced_shedding as addendum, run, study
from .test_runner import completed, wait_for


TEST_MODULE = f"{run.PACKAGE}.test_pr33_forced_shedding"


@pytest.fixture
def design():
    inputs = dict(fixture=addendum.FIXTURE, start=1165, stop=1189, T=24, input_sha256=addendum.INPUT_SHA)
    common = dict(physical_start_sha256="start", common_sha256="coordinates",
                  native_options={"print_level": 0}, adapter_warm_start=False)
    entries = {
        "baseline": (12, 18, 2, "a"),
        "combined": (10, 16, 0, "b"),
    }
    return dict(work=addendum.work(), parent_launch_sha256=addendum.PARENT_SHA,
                historical_fixture_sha256=addendum.FIXTURE_SHA, demand_multiplier=addendum.MULTIPLIER,
                source_hashes=dict.fromkeys(addendum.SIDES, {}),
                settings={"limits": dict(rss_mib=16384, wall_seconds=3600, poll_seconds=1.)},
                margins=study.MARGINS, eligibility_preflight={
                    side: {addendum.FIXTURE: dict(inputs=deepcopy(inputs), native=dict(
                        common, variables=v, rows=r, rating_coordinates=k, layout_sha256=d * 64,
                    ))}
                    for side, (v, r, k, d) in entries.items()
                })


@pytest.mark.parametrize(("change", "match"), [
    ("work", "exactly the two"), ("input_sha256", "inputs do not match"),
    ("physical_start_sha256", "starts"), ("common_sha256", "coordinates"),
    ("native_options", "options"), ("rows", "dimension"),
])
def test_rejects_unmatched_arms(design, change, match):
    candidate = design["eligibility_preflight"]["combined"][addendum.FIXTURE]
    if change == "work":
        design["work"].append(design["work"][0])
    elif change == "input_sha256":
        candidate["inputs"][change] = "other-input"
    elif change == "rows":
        candidate["native"][change] += 1
    else:
        candidate["native"][change] = "other"
    with pytest.raises(ValueError, match=match):
        addendum.matched_layouts(design)


def bind_fake(root, design):
    protocol = root / closeout.RETAINED_PROTOCOL
    run.atomic_immutable_json(protocol, design)
    path = root / "binding.json"
    run.atomic_immutable_json(path, dict(schema=addendum.SCHEMA, protocol_sha256=run.sha256_path(protocol),
                                        work=closeout.work(design), settings=design["settings"],
                                        harness={}, layouts=addendum.matched_layouts(design)))
    return run.sha256_path(path)


def fake_publication(directory, request, *, cost, ens, seconds):
    ordinal = request["ordinal"]
    run.atomic_gzip_json(directory / "start.json.gz", dict(iteration=ordinal, x0=[0.]))
    run.atomic_gzip_json(directory / "verified-start.json.gz", dict(
        iteration=ordinal, physical_start_sha256="start",
    ))
    run.publish(directory, request, "accepted", audit={"passed": True}, result={"Pg": [1.]},
                metrics=dict(native_status=0, physical_objective=cost + ens * 10., operating_cost=cost,
                             ens_mwh=ens, start_sha256="start", native_options_sha256="opts",
                             build_to_extraction_seconds=seconds))


@pytest.mark.parametrize("comparable", [True, False])
def test_report_keeps_per_arm_evidence_even_without_speedup(tmp_path, design, comparable):
    digest = bind_fake(tmp_path, design)
    units = closeout.work(design)
    for ordinal, unit in enumerate(units, 1):
        request = dict(unit, binding_sha256=digest, ordinal=ordinal)
        directory = run.reserve(tmp_path, ordinal, request)
        cost = 200. if ordinal == 1 else 199.99
        ens = 100. if ordinal == 1 or comparable else 110.
        fake_publication(directory, request, cost=cost, ens=ens, seconds=8. / ordinal)
        run.atomic_immutable_json(directory / "supervision.json", dict(
            disposition="exited", returncode=0, samples=1, worker_seconds=10. / ordinal,
            peak_rss_mib=400. / ordinal,
        ))

    [pair] = addendum.report(tmp_path)["comparisons"]
    assert pair["comparable"] is comparable
    assert pair["operating_cost_delta"] == pytest.approx(-.01)
    assert pair["ens_delta_mwh"] == (0. if comparable else 10.)
    a, b = (pair["per_arm"][side] for side in addendum.SIDES)
    assert a["audit_passed"] and b["audit_passed"] and a["native_status"] == b["native_status"] == 0
    assert (a["peak_rss_mib"], b["peak_rss_mib"]) == (400., 200.)
    assert (a["build_to_extraction_seconds"], b["build_to_extraction_seconds"]) == (8., 4.)
    assert pair.get("before_over_after") == (2. if comparable else None)


def test_refuses_to_retry_reserved_arm(tmp_path, monkeypatch):
    baseline = addendum.work()[0]
    monkeypatch.setattr(run, "status", lambda _: {"attempts": [dict(baseline, disposition="worker_failure")]})
    with pytest.raises(ValueError, match="cannot repeat"):
        addendum.command_for(tmp_path, tmp_path / "attempts/attempt-000002", baseline)


def fake_supervisor(root, digest, resume):
    def command_for(directory, attempt, unit):
        return addendum.command_for(directory, attempt, unit)

    def worker_command(design, side, action, directory, name, *, module):
        assert action == "_work" and module == addendum.MODULE
        return [sys.executable, "-B", "-m", TEST_MODULE, "worker", str(directory), name], os.environ

    with patch.object(closeout, "worker_command", worker_command):
        print(addendum.execute(root, digest, resume=resume, command=command_for,
                               verify=lambda *_: None, rss_reader=lambda _: 32.))


def fake_worker(root, name, fd):
    from . import pr33_closeout_worker as worker

    def publish(directory, request, design, layout, phase):
        phase("rehearsal")
        if request["revision"] == "baseline":
            sleep(20.)
            raise AssertionError("Test failed to interrupt the baseline")
        sleep(.15)
        fake_publication(directory, request, cost=200., ens=100., seconds=4.)

    with (patch.object(worker, "publish", publish), patch.object(worker, "verify_runtime"),
          patch.object(worker.study_binding, "verify_source")):
        worker.serve(root, root / "attempts" / name, fd, read_design=addendum.read_design,
                     check=addendum.check_binding, status_reader=addendum.projected_status)


def test_resume_after_stopping_baseline_runs_untouched_arm_once(tmp_path, design):
    design["settings"]["limits"].update(poll_seconds=.025, wall_seconds=10.)
    digest = bind_fake(tmp_path, design)
    run.atomic_immutable_json(tmp_path / "authority.json", dict(binding_sha256=digest, owner_approval="test only"))
    [baseline, combined] = [u["id"] for u in addendum.work()]

    def start(*, resume):
        return subprocess.Popen(
            [sys.executable, "-B", "-m", TEST_MODULE, "supervisor", str(tmp_path), digest, str(int(resume))],
            cwd=run.ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

    process = start(resume=False)
    first = tmp_path / "attempts/attempt-000001"
    try:
        wait_for(first / "phase.json", process)
        run.request_stop(tmp_path)
        assert "operator_stop" in completed(process)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
    stopped = run.read(first / "supervision.json")
    assert stopped["child_reaped"] and stopped["worker_seconds"] > 0.
    stopped_sha = run.sha256_path(first / "supervision.json")
    assert not (first / "no-repeat.json").exists()
    assert len(run.directories(tmp_path)) == 1

    assert "complete" in completed(start(resume=True))
    state = addendum.report(tmp_path)
    assert [attempt["id"] for attempt in state["attempts"]] == [baseline, combined]
    assert state["terminal"][baseline]["disposition"] == "operator_stop"
    assert state["terminal"][combined]["disposition"] == "accepted"
    assert state["accepted_solves"] == 1 and not state["pending"]
    assert state["worker_seconds"] == stopped["worker_seconds"] + state["terminal"][combined]["worker_seconds"]
    assert run.sha256_path(first / "supervision.json") == stopped_sha
    [pair] = state["comparisons"]
    assert not pair["comparable"] and "before_over_after" not in pair
    assert pair["per_arm"]["baseline"]["worker_seconds"] == stopped["worker_seconds"]
    assert "complete" in completed(start(resume=True))
    assert len(run.directories(tmp_path)) == 2


if __name__ == "__main__":
    mode, root, arg1, arg2 = sys.argv[1:]
    if mode == "supervisor":
        fake_supervisor(Path(root), arg1, bool(int(arg2)))
    else:
        assert mode == "worker"
        fake_worker(Path(root), arg1, int(arg2))
