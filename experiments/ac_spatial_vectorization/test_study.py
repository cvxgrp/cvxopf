"""Test real study supervision with disposable workers; never call an optimizer."""

from contextlib import nullcontext
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch

import pytest

from . import run, study


MODULE = f"{run.PACKAGE}.test_study"


def fake_worker(directory, repetitions, behavior, fd):
    def watchdog():
        with os.fdopen(fd, "rb") as pipe:
            pipe.read(1)
        if behavior == "hold-lock":
            (directory / "cleanup-waiting").touch()
            deadline = monotonic() + 15
            while not (directory / "release-worker").exists() and monotonic() < deadline:
                sleep(.01)
        os._exit(75)

    Thread(target=watchdog, daemon=True).start()
    request = run.read(directory / "request.json")
    sleep(.12)
    plan = study.schedule_record(directory, request, repetitions)
    run.atomic_immutable_json(directory / "schedule.json", plan)
    for repeat in plan["repetitions"]:
        sample = study.sample_dir(directory, repeat)
        sample.mkdir()
        req = study.sample_request(directory, request, repeat)
        run.atomic_immutable_json(sample / "request.json", req)
        if repeat == 2 and behavior in {"hold", "hold-lock"}:
            sleep(20)
        if repeat == 2 and behavior == "lost":
            os._exit(77)
        reject = repeat == 0 and behavior in {"warmup-failure", "warmup-stop"}
        for filename in ("start.json.gz", "verified-start.json.gz"):
            run.atomic_gzip_json(sample / filename, {"iteration": req["ordinal"], "physical_start_sha256": "start"})
        run.publish(sample, req, "native_rejection" if reject else "accepted",
                    metrics=dict(native_status=-1 if reject else 0, start_sha256="start",
                                 common_coordinates_sha256="coords", native_options_sha256="opts",
                                 operating_cost=49., physical_objective=49., ens_mwh=None,
                                 build_to_extraction_seconds=1.), result={"Pg": [[1.]]}, audit={"passed": not reject})
        if reject:
            if behavior == "warmup-stop":
                sleep(20)
            break


def invoke(root, digest, behavior, resume):
    def command(root, directory, unit, repetitions):
        first = unit["fixture"] == study.PROBE
        mode = behavior if first else "normal"
        if mode == "warmup-sigint":
            mode = "warmup-stop"
        if mode in {"cleanup-crash", "cleanup-finalized"}:
            mode = "hold-lock"
        spec = ",".join(map(str, repetitions))
        executable = "/no/such/study-fake-worker" if mode == "spawn-failure" else sys.executable
        return [executable, "-B", "-m", MODULE, "worker", str(directory), spec, mode], os.environ.copy()

    def rss(_):
        if behavior == "missing-rss":
            return None
        if (behavior in {"cleanup-crash", "cleanup-finalized"}
                and (root / "attempts/attempt-000001/sample-02/request.json").exists()):
            return 100.
        return 10.

    def after(_):
        if behavior == "after-supervision":
            os._exit(74)

    def cleanup(_, supervision):
        trigger = root / "attempts/attempt-000001/stop-trigger.json"
        assert run.read(trigger)["disposition"] == "rss_limit"
        if behavior == "cleanup-crash":
            os._exit(76)
        supervision.update(child_reaped=False, returncode=None, cleanup_errors=["rehearsed cleanup timeout"])

    def verify(root, bound):
        if run.sha256_path(root / "fixture") != bound["input"]:
            raise ValueError("bound fixture changed")

    injection = (patch.object(run, "stop_owned_child", cleanup)
                 if behavior in {"cleanup-crash", "cleanup-finalized"} else nullcontext())
    with injection:
        print(study.execute(root, digest, resume=resume, verify=verify, worker_command=command,
                            rss_reader=rss, after=after))


@pytest.fixture
def rehearsal(tmp_path, monkeypatch):
    all_work = study.work_matrix()
    work = [all_work[0], all_work[4]]
    monkeypatch.setattr(study, "work_matrix", lambda: work)
    fixture = tmp_path / "fixture"
    fixture.write_text("fake case data")
    bound = dict(schema=study.SCHEMA, work=work, input=run.sha256_path(fixture), margins=study.MARGINS,
                 settings={"limits": dict(wall_seconds=8., rss_mib=50., poll_seconds=.02)})
    monkeypatch.setattr(study, "LIMITS", bound["settings"]["limits"])
    run.atomic_immutable_json(tmp_path / "binding.json", bound)
    digest = run.sha256_path(tmp_path / "binding.json")
    run.atomic_immutable_json(tmp_path / "authority.json", dict(binding_sha256=digest, independent_review="fake"))
    return tmp_path, digest


def start(rehearsal, mode="normal", resume=False):
    root, digest = rehearsal
    return subprocess.Popen([sys.executable, "-B", "-m", MODULE, "driver", str(root), digest, mode,
                             str(int(resume))], cwd=run.ROOT, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)


def finish(process, code=0):
    try:
        out = process.communicate(timeout=15)[0]
        assert process.returncode == code, out
        return out
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def wait_path(path):
    deadline = monotonic() + 10
    while not path.exists():
        assert monotonic() < deadline, path
        sleep(.01)


def probe(state):
    return state["groups"][f"{study.PROBE}:baseline"]


def test_work_matrix_is_serial_and_balanced():
    work = study.work_matrix()
    assert len(work) == 18 and sum(len(u["repetitions"]) for u in work) == 26
    assert tuple(u["revision"] for u in work[:4]) == study.ARMS
    assert [u["revision"] for u in work[4:16:2]] == ["baseline", "combined"] * 3
    assert len({u["fixture"] for u in work}) == 8


def test_twice_interrupted_resume_rewarms_but_keeps_observations(rehearsal):
    root, _ = rehearsal
    for ordinal in (1, 2):
        child = start(rehearsal, "hold", resume=ordinal > 1)
        directory = root / f"attempts/attempt-{ordinal:06d}"
        try:
            wait_path(directory / "sample-02/request.json")
        finally:
            run.request_stop(root)
            assert "operator_stop" in finish(child)
    old = root / "attempts/attempt-000001/sample-01/completion.json"
    digest = run.sha256_path(old)
    before = study.status(root)
    assert before["accepted_solves"] == 1
    assert "complete" in finish(start(rehearsal, resume=True))
    current = study.status(root)
    assert current["accepted_solves"] == 4 and current["worker_seconds"] > before["worker_seconds"]
    assert run.sha256_path(old) == digest
    assert len(probe(current)["warmups"]) == 3
    assert probe(current)["repetitions"][1]["ordinal"] == 1
    assert probe(current)["repetitions"][2]["ordinal"] == 3
    assert "complete" in finish(start(rehearsal, resume=True))
    assert study.status(root) == current


@pytest.mark.parametrize("mode", ["warmup-failure", "warmup-stop", "warmup-sigint"])
def test_failed_warmup_never_launches_timed_samples(rehearsal, mode):
    root, _ = rehearsal
    process = start(rehearsal, mode)
    if mode in {"warmup-stop", "warmup-sigint"}:
        wait_path(root / "attempts/attempt-000001/sample-00/completion.json")
        if mode == "warmup-sigint":
            process.send_signal(signal.SIGINT)
        else:
            run.request_stop(root)
        assert "operator_stop" in finish(process)
        stopped = study.status(root)
        assert len(stopped["attempts"]) == 1
        assert all(unit["fixture"] != study.PROBE for unit in stopped["pending"])
        process = start(rehearsal, resume=True)
    assert "complete" in finish(process)
    state = study.status(root)
    assert probe(state)["warmups"][0]["disposition"] == "native_rejection"
    assert all(r["disposition"] == "not_run" for r in probe(state)["repetitions"].values())
    assert not (root / "attempts/attempt-000001/sample-01").exists()
    assert state["accepted_solves"] == 1


@pytest.mark.parametrize("mode", ["after-supervision", "lost", "missing-rss", "spawn-failure"])
def test_finalize_before_progress_worker_loss_and_monitoring_failure(rehearsal, mode):
    root, _ = rehearsal
    out = finish(start(rehearsal, mode), 74 if mode == "after-supervision" else 0)
    before = study.status(root)
    accepted = {"after-supervision": 3, "lost": 1, "missing-rss": 0, "spawn-failure": 0}[mode]
    assert before["accepted_solves"] == accepted
    if mode == "missing-rss":
        assert "monitoring_failure" in out
    if mode == "spawn-failure":
        assert "launch_failure" in out
    assert "complete" in finish(start(rehearsal, resume=True))
    after = study.status(root)
    assert after["accepted_solves"] == 4
    for repeat, record in probe(before)["repetitions"].items():
        assert probe(after)["repetitions"][repeat] == record


@pytest.mark.parametrize("mode", ["cleanup-crash", "cleanup-finalized"])
def test_cleanup_recovery_does_not_reopen_censored_group(rehearsal, mode):
    root, _ = rehearsal
    directory = root / "attempts/attempt-000001"
    out = finish(start(rehearsal, mode), 76 if mode == "cleanup-crash" else 0)
    supervision = directory / "supervision.json"
    original = run.sha256_path(supervision) if mode == "cleanup-finalized" else None
    if original:
        assert "cleanup_failure" in out and run.read(supervision)["child_reaped"] is False
    wait_path(directory / "cleanup-waiting")
    try:
        flag = "cleanup_failed" if original else "cleanup_pending"
        assert study.status(root)["attempts"][0][flag]
        assert "BlockingIOError" in finish(start(rehearsal, resume=True), 1)
        assert not (root / "attempts/attempt-000002").exists()
    finally:
        (directory / "release-worker").touch()
    deadline = monotonic() + 5
    while True:
        process = start(rehearsal, resume=True)
        out, _ = process.communicate(timeout=15)
        if process.returncode == 0:
            assert "complete" in out
            break
        assert "BlockingIOError" in out and monotonic() < deadline, out
    state = study.status(root)
    assert [r["disposition"] for r in probe(state)["repetitions"].values()] == ["accepted", "rss_limit", "not_run"]
    assert state["unknown_effort_attempts"] == 1
    assert state["attempts"][1]["fixture"] != study.PROBE
    if original:
        assert run.sha256_path(supervision) == original
        assert run.read(directory / "cleanup-recovery.json")["supervision_sha256"] == original


def test_authority_and_scoped_input(rehearsal):
    root, _ = rehearsal
    with pytest.raises(ValueError, match="separate approval"):
        study.execute(root, "wrong", resume=False)
    (root / "unrelated").touch()
    finish(start(rehearsal, "after-supervision"), 74)
    (root / "fixture").write_text("changed input")
    assert "bound fixture changed" in finish(start(rehearsal, resume=True), 1)
    assert len(study.status(root)["attempts"]) == 1


def test_quiet_native_capture_verifies_after_return_without_walking_the_graph(monkeypatch):
    import numpy as np

    from . import study_worker

    _, _, kwargs = study_worker.fixture_inputs(study.PROBE, None)
    events = []

    class FakeNative:
        def __init__(self, **_):
            self.options = {}
            events.append("construct")

        def add_option(self, name, value):
            self.options[name] = value

        def solve(self, x0):
            events.append(self.options.copy())
            return x0, {"status": 2, "status_msg": b"synthetic rejection", "obj_val": 0., "x": np.array(x0)}

    monkeypatch.setattr(study_worker.cyipopt, "Problem", FakeNative)
    _, _, _, receipt = study_worker.measure(kwargs, "combined", {}, admission=True)
    assert not events  # Admission didn't even construct the fake optimizer.
    def forbidden(*_):
        raise AssertionError("Graph inspection is reserved for the separate admission build")

    monkeypatch.setattr(study_worker, "model_labels", forbidden)
    _, result, metrics, _ = study_worker.measure(kwargs, "combined", {}, expected=receipt["signature"])
    assert result is None and metrics["native_status"] == 2 and metrics["native_exit"] == "synthetic rejection"
    assert metrics["capture_seconds"] > 0 and metrics["build_to_extraction_seconds"] is None
    assert events[1]["print_level"] == 0 and events[1]["sb"] == "yes"
    events.clear()
    with pytest.raises(ValueError, match="differ from solver-free admission"):
        study_worker.measure(kwargs, "combined", {}, expected={**receipt["signature"], "ordered_sha256": "wrong"})
    assert events[0] == "construct" and events[1]["print_level"] == 0  # Rejected after the fake return.


def test_malformed_snapshot_result_is_published_as_audit_rejection(tmp_path, monkeypatch):
    from . import study_binding, study_worker

    _, _, kwargs = study_worker.fixture_inputs(study.PROBE, None)
    request = {"ordinal": 1, "id": "nominal-case118:baseline"}
    run.atomic_immutable_json(tmp_path / "request.json", request)
    result = dict(status="optimal", Vm=[float("nan")] * 118)
    monkeypatch.setattr(study_worker, "measure", lambda *_, **__: (
        None, result, {"native_status": 0, "start_sha256": "fake"}, {},
    ))
    disposition = study_worker.publish_sample(
        tmp_path, request, kwargs, study.PROBE, study_binding.settings(), {}, lambda _: None,
    )
    assert disposition == "audit_rejection"
    assert "Vm" in run.check_publication(tmp_path, "solve")["audit"]["reason"]


def test_report_keeps_individual_acceptance_separate_from_pair_margins(tmp_path):
    from . import study_report

    rows = []
    for i, (cost, ens) in enumerate(((49., 0.), (49.02, .02)), 1):
        root = tmp_path / str(i)
        root.mkdir()
        request = {"ordinal": i}
        run.atomic_immutable_json(root / "request.json", request)
        for name in ("start.json.gz", "verified-start.json.gz"):
            run.atomic_gzip_json(root / name, {"iteration": i, "physical_start_sha256": "start"})
        run.publish(root, request, "accepted", audit={"passed": True}, result={"Qg": [50. * i]},
                    metrics=dict(native_status=0, start_sha256="start", common_coordinates_sha256="coords",
                                 native_options_sha256="same",
                                 operating_cost=cost, ens_mwh=ens, physical_objective=cost + 100. * ens))
        rows.append(dict(path=str(i), disposition="accepted"))
    pair = study_report.comparison(tmp_path, *rows, study.MARGINS)
    assert pair["dispositions"] == ["accepted", "accepted"] and not pair["comparable"]
    assert not pair["within_cost_margin"] and not pair["within_ens_margin"]
    assert pair["trajectory_max_abs_differences"] == {"Qg": 50.}
    assert study_report.timing(1., 1.2, study.MARGINS)["observed_regression"]


if __name__ == "__main__":
    command, *params = sys.argv[1:]
    if command == "worker":
        directory, reps, behavior, fd = params
        fake_worker(Path(directory), [int(x) for x in reps.split(",")], behavior, int(fd))
    else:
        root, digest, behavior, resume = params
        bound = run.read(Path(root) / "binding.json")
        with (patch.object(study, "work_matrix", lambda: bound["work"]),
              patch.object(study, "LIMITS", bound["settings"]["limits"])):
            invoke(Path(root), digest, behavior, bool(int(resume)))
