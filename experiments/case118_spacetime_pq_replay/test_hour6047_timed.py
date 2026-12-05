"""Fresh-process lifecycle rehearsals with no solver or historical build."""

from __future__ import annotations

import fcntl
import importlib
import os
import subprocess
import sys
from pathlib import Path
import time
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from . import hour6047_timed as timed


MODULE = "experiments.case118_spacetime_pq_replay.test_hour6047_timed"
RUN = timed.run


def worker(directory, behavior, fd):
    def parent_watch():
        with os.fdopen(fd, "rb") as pipe:
            pipe.read(1)
        if behavior == "hold-lock":
            (directory / "cleanup-waiting").touch()
            deadline = time.monotonic() + 5.
            while not (directory / "release-worker").exists() and time.monotonic() < deadline:
                time.sleep(.01)
        os._exit(75)

    Thread(target=parent_watch, daemon=True).start()
    request = RUN.read(directory / "request.json")
    (directory / "fake-ready").touch()
    time.sleep(.15)
    RUN.atomic_gzip_json(directory / "start.json.gz", {"iteration": request["ordinal"], "x0": [0.]})
    RUN.atomic_gzip_json(directory / "verified-start.json.gz", {
        "iteration": request["ordinal"], "physical_start_sha256": "frozen-causal-fake",
    })
    for name in timed.HISTORICAL_RECEIPTS:
        writer = RUN.atomic_gzip_json if name.endswith(".gz") else RUN.atomic_immutable_json
        writer(directory / name, {"iteration": request["ordinal"], "fake": True})
    RUN.publish(directory, request, "accepted", result={"Pg": [[1.0]]}, audit={"passed": True},
                metrics=dict(native_status=0, start_sha256="frozen-causal-fake",
                             native_options_sha256="frozen-fake-options", physical_objective=7.,
                             execution_seconds=.1, native_wall_seconds=.05),
                historical_receipts={name: RUN.sha256_path(directory / name)
                                     for name in timed.HISTORICAL_RECEIPTS})
    if behavior in {"hold", "hold-lock"}:
        time.sleep(20)


def invoke(root, digest, mode, resume):
    def command(root, directory, unit):
        behavior = "hold" if mode == "stop" and unit["id"] == "combined" else "finish"
        if mode == "rss-cleanup-crash":
            behavior = "hold-lock"
        executable = "/no/such/fake-hour6047-worker" if mode == "launch-failure" else sys.executable
        return [executable, "-B", "-m", MODULE, "worker", str(directory), behavior], os.environ.copy()

    def verify(bound):
        if bound["work"] != timed.WORK:
            raise ValueError("Fake work differs from the actual hour-6047 scheduler")
        timed.verify_files(bound["sources"])

    def after(directory):
        if mode == "after-supervision":
            os._exit(74)

    def rss(_):
        if mode == "rss" or (mode == "rss-cleanup-crash"
                             and (root / "attempts/attempt-000001/fake-ready").exists()):
            return 60.
        return 30.

    def stop_at_cleanup(*_):
        assert (root / "attempts/attempt-000001/stop-trigger.json").exists()
        os._exit(76)

    def execute():
        print(timed.execute(root, digest, resume=resume, worker_command=command, verify=verify,
                            rss_reader=rss, after=after))

    if mode == "rss-cleanup-crash":
        with patch.object(RUN, "stop_owned_child", stop_at_cleanup):
            execute()
    else:
        execute()


@pytest.fixture
def rehearsal(tmp_path):
    source = tmp_path / "fixture"
    source.write_text("fake hour 6047")
    RUN.atomic_immutable_json(tmp_path / "binding.json", dict(
        work=timed.WORK, sources={str(source): RUN.sha256_path(source)},
        settings={"limits": dict(wall_seconds=5., rss_mib=50., poll_seconds=.02)}))
    digest = RUN.sha256_path(tmp_path / "binding.json")
    RUN.atomic_immutable_json(tmp_path / "authority.json", dict(
        binding_sha256=digest, independent_timed_runner_review="synthetic-only"))
    return tmp_path, digest


def start(rehearsal, mode="normal", resume=False):
    root, digest = rehearsal
    return subprocess.Popen(
        [sys.executable, "-B", "-m", MODULE, "invoke", str(root), digest, mode, str(int(resume))],
        cwd=timed.prep.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


def finish(process, code=0):
    try:
        stdout, _ = process.communicate(timeout=12)
        assert process.returncode == code, stdout
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def wait_file(path, process):
    deadline = time.monotonic() + 5
    while not path.is_file():
        assert process.poll() is None, process.communicate()[0]
        assert time.monotonic() < deadline, path
        time.sleep(.01)


def test_stop_resume_twice_reuses_control_and_preserves_partial_effort(rehearsal):
    root, _ = rehearsal
    control = root / "attempts/attempt-000001/completion.json"
    hashes, seconds = [], []
    for ordinal in (2, 3):
        process = start(rehearsal, "stop", resume=ordinal > 2)
        directory = root / f"attempts/attempt-{ordinal:06d}"
        try:
            wait_file(directory / "completion.json", process)
            interim = RUN.status(root)
            assert interim["accepted_solves"] == 1
            assert interim["attempts"][-1]["disposition"] == "pending"
            hashes.append(RUN.sha256_path(control))
            RUN.request_stop(root)
        finally:
            finish(process)
        stopped = RUN.read(directory / "supervision.json")
        assert stopped["disposition"] == "operator_stop"
        assert stopped["returncode"] != 0 and stopped["child_reaped"] is True
        assert stopped["worker_seconds"] > 0
        seconds.append(stopped["worker_seconds"])
        assert RUN.read(root / "outcome.json")["outcome"] == "operator_stop"
    finish(start(rehearsal, resume=True))
    finish(start(rehearsal, resume=True))  # Idempotent after a completed pair.
    status = timed.report(root)
    assert [a["disposition"] for a in status["attempts"]] == [
        "accepted", "operator_stop", "operator_stop", "accepted",
    ]
    assert status["accepted_solves"] == 2
    assert status["worker_seconds"] > sum(seconds)
    assert status["limits"] == dict(wall_seconds=5., rss_mib=50., poll_seconds=.02)
    assert hashes == [RUN.sha256_path(control)] * 2
    assert len(list((root / "stops").glob("acknowledged-*.json"))) == 2
    assert status["pair"]["objective_difference"] == 0
    assert status["pair"]["execution_seconds"] == [.1, .1]


def test_resume_after_final_publication_does_not_repeat_control(rehearsal):
    root, _ = rehearsal
    finish(start(rehearsal, "after-supervision"), 74)
    assert RUN.status(root)["accepted_solves"] == 1
    finish(start(rehearsal, resume=True))
    assert [a["id"] for a in RUN.status(root)["attempts"]] == ["control", "combined"]


def test_resume_refuses_changed_accepted_audit_receipt(rehearsal):
    root, _ = rehearsal
    finish(start(rehearsal, "after-supervision"), 74)
    (root / "attempts/attempt-000001/result.json").write_text('{"fake": "tampered"}')
    finish(start(rehearsal, resume=True), 1)
    assert len(RUN.directories(root)) == 1


def test_failed_spawn_is_preserved_and_retry_requires_resume(rehearsal):
    root, _ = rehearsal
    finish(start(rehearsal, "launch-failure"))
    assert RUN.status(root)["attempts"][0]["disposition"] == "launch_failure"
    finish(start(rehearsal), 1)
    finish(start(rehearsal, resume=True))
    assert RUN.status(root)["accepted_solves"] == 2


def test_missing_authority_or_changed_source_cannot_launch(rehearsal):
    root, _ = rehearsal
    (root / "fixture").write_text("changed")
    finish(start(rehearsal), 1)
    assert not RUN.directories(root)
    (root / "authority.json").unlink()
    finish(start(rehearsal), 1)
    assert not RUN.directories(root)


def test_unverified_cleanup_blocks_fresh_resume(rehearsal):
    root, digest = rehearsal
    directory = RUN.reserve(root, 1, dict(**timed.WORK[0], ordinal=1, binding_sha256=digest))
    RUN.atomic_immutable_json(directory / "supervision.json", dict(
        disposition="operator_stop", child_reaped=False, returncode=None,
        cleanup_errors=["rehearsed wait failure"], worker_seconds=5., unknown_effort=True))
    finish(start(rehearsal, resume=True), 1)
    (attempt,) = RUN.status(root)["attempts"]
    assert attempt["supervisor_disposition"] == "operator_stop"
    assert attempt["cleanup_errors"] == ["rehearsed wait failure"]
    assert attempt["worker_seconds"] == 5.


def test_native_entry_checks_options_and_arrays_before_constructing_solver(tmp_path, monkeypatch):
    import numpy as np

    monkeypatch.syspath_prepend(str(timed.prep.EXPERIMENT))
    worker_module = importlib.import_module("hour6047_timed_worker")
    x0 = np.array([1.])
    arrays = dict(x0=x0, lb=np.array([0.]), ub=np.array([2.]),
                  cl=np.array([0.]), cu=np.array([0.]))
    settings = dict(native_options={"tol": 1e-7}, native_defaults={"max_iter": 3000, "linear_solver": "mumps"},
                    logging_override={"print_level": 5})
    calls = []

    class FakeNative:
        def __init__(self, **kwargs):
            calls.append("construct")

        def add_option(self, name, value):
            calls.append((name, value))

        def solve(self, x):
            calls.append("solve")
            return x, {"status": 0, "status_msg": b"FAKE"}

    def observer():
        return worker_module.native_observer(FakeNative, arrays, settings, tmp_path,
                                             {"ordinal": 1}, calls.append, RUN, np)

    kwargs = dict(n=1, m=1, **{k: v for k, v in arrays.items() if k != "x0"})
    hook, _ = observer()
    with pytest.raises(AssertionError, match="ub"):
        hook(**{**kwargs, "ub": np.array([3.])})
    hook, _ = observer()
    with pytest.raises(ValueError, match="options"):
        hook(**kwargs).solve(x0)
    assert not calls
    hook, state = observer()
    native = hook(**kwargs)
    native.add_option("tol", 1e-7)
    native.solve(x0)
    assert calls == ["construct", ("tol", 1e-7), ("print_level", 5), "native", "solve"]
    assert state["native_status"] == 0
    assert state["native_wall_seconds"] >= 0
    assert RUN.read(tmp_path / "start.json.gz")["effective_native_options"]["max_iter"] == 3000
    with pytest.raises(ValueError, match="Duplicate"):
        native.solve(x0)


def test_censored_control_stops_pair_without_scheduling_candidate(rehearsal):
    root, _ = rehearsal
    finish(start(rehearsal, "rss"))
    assert RUN.read(root / "outcome.json")["outcome"] == "control_not_accepted"
    state = timed.report(root)
    assert not state["pending"]
    assert state["not_run"]["combined"] == dict(
        disposition="not_run", reason="control_not_accepted", control_disposition="rss_limit",
    )
    assert state["terminal"]["control"]["child_reaped"] is True
    assert state["terminal"]["control"]["stop_trigger"]["disposition"] == "rss_limit"
    finish(start(rehearsal, resume=True))
    assert RUN.read(root / "outcome.json")["outcome"] == "control_not_accepted"
    assert len(RUN.directories(root)) == 1


def test_crash_before_cleanup_preserves_censoring_across_resume(rehearsal):
    root, _ = rehearsal
    directory = root / "attempts/attempt-000001"
    finish(start(rehearsal, "rss-cleanup-crash"), 76)
    try:
        assert not (directory / "supervision.json").exists()
        (attempt,) = timed.status(root)["attempts"]
        assert attempt["cleanup_pending"]
        assert attempt["stop_trigger"]["disposition"] == "rss_limit"
        finish(start(rehearsal, resume=True), 1)
        assert not (directory / "supervision.json").exists()
    finally:
        (directory / "release-worker").touch()

    # No stale-PID guess: the same lock is inherited until the fake child exits.
    deadline = time.monotonic() + 5.
    with (root / "supervisor.lock").open("rb") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                assert time.monotonic() < deadline
                time.sleep(.01)

    finish(start(rehearsal, resume=True))
    state = timed.status(root)
    assert not state["pending"]
    assert state["not_run"]["combined"]["control_disposition"] == "rss_limit"
    (attempt,) = state["attempts"]
    assert attempt["disposition"] == "rss_limit"
    assert attempt["cleanup_recovery"] == "lifetime_lock_reacquired_no_exit_status"
    assert attempt["returncode"] is None
    assert attempt["unknown_effort"] and attempt["worker_seconds"] >= 5.
    assert RUN.read(root / "outcome.json")["outcome"] == "control_not_accepted"


@pytest.mark.parametrize(("native_status", "expected"), [(-1, "native_rejection"), (0, "audit_rejection")])
def test_incomplete_log_does_not_retry_rejected_return_or_accept_unverified_success(
    rehearsal, monkeypatch, native_status, expected,
):
    root, digest = rehearsal
    monkeypatch.syspath_prepend(str(timed.prep.EXPERIMENT))
    worker_module = importlib.import_module("hour6047_timed_worker")
    request = dict(**timed.WORK[0], ordinal=1, binding_sha256=digest)
    directory = RUN.reserve(root, 1, request)
    (directory / "worker.log").write_text(" 1  1.234e+00\n")
    for name in timed.HISTORICAL_RECEIPTS:
        (directory / name).touch()
    audited = SimpleNamespace(completion=SimpleNamespace(outcome="accepted" if native_status == 0 else "rejected"),
                              payload={"attempt": {"result": {"objective": 11.}, "audit": {}}})
    worker_module.publish_return(directory, request, audited, dict(
        native_status=native_status, native_wall_seconds=.1, native_options_sha256="synthetic",
    ), {"physical_start_sha256": "synthetic"}, .2, {"native_defaults": {"max_iter": 3000}}, RUN, timed)
    RUN.atomic_immutable_json(directory / "supervision.json", dict(
        disposition="exited", returncode=0, child_reaped=True, samples=1, worker_seconds=.3))
    archive = RUN.check_publication(directory, "solve")
    assert archive["metrics"]["native_status"] == native_status
    assert archive["audit"]["physical_passed"] is (native_status == 0)
    assert not archive["audit"]["native_log"]["passed"]
    assert archive["outcome"] == expected and not archive["audit"]["passed"]
    final_control = timed.status(root)["terminal"]["control"]
    assert final_control["disposition"] == expected
    assert final_control["native_log_check"] == archive["audit"]["native_log"]
    finish(start(rehearsal, resume=True))
    assert len(RUN.directories(root)) == 1


if __name__ == "__main__":
    action, path, *args = sys.argv[1:]
    if action == "worker":
        worker(Path(path), args[0], int(args[1]))
    else:
        invoke(Path(path), args[0], args[1], bool(int(args[2])))
