"""Rehearse isolated scheduling and publication with fresh fake workers."""

import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from . import hour6047_isolated_timed as isolated
from .test_hour6047_timed import finish, wait_file, worker


RUN = isolated.run
MODULE = "experiments.case118_spacetime_pq_replay.test_hour6047_isolated_timed"


def fake_worker(directory, behavior, fd):
    publish = RUN.publish

    def reject(directory, request, outcome, **payload):
        assert outcome == "accepted"
        payload["audit"]["passed"] = False
        payload["metrics"]["native_status"] = -1
        publish(directory, request, "native_rejection", **payload)

    if behavior == "reject":
        with patch.object(RUN, "publish", reject):
            worker(directory, "finish", fd)
    else:
        worker(directory, behavior, fd)


def invoke(root, digest, mode, resume):
    def command(root, directory, unit):
        if unit["id"] == "limits-only":
            assert (root / "attempts/attempt-000001/supervision.json").is_file()
        behavior = {("stop", "limits-only"): "hold", ("reject", "maps-only"): "reject"}.get(
            (mode, unit["id"]), "finish",
        )
        executable = "/no/such/fake-isolated-worker" if mode == "spawn-failure" else sys.executable
        return [executable, "-B", "-m", MODULE, "worker", str(directory), behavior], os.environ.copy()

    def verify(bound):
        if bound["work"] != isolated.WORK or bound["kind"] != isolated.KIND:
            raise ValueError("Wrong fake protocol")
        isolated.legacy.verify_files(bound["sources"])

    def after(_):
        if mode == "after-supervision":
            os._exit(74)

    def rss(_):
        if mode == "missing-rss":
            return None
        if mode == "rss-limit" and not (root / "attempts/attempt-000002").exists():
            return 60.
        return 30.

    print(isolated.execute(root, digest, resume=resume, worker_command=command, verify=verify,
                           rss_reader=rss, after=after))


@pytest.fixture
def rehearsal(tmp_path):
    source = tmp_path / "fixture"
    source.write_text("fake isolated hour 6047")
    RUN.atomic_immutable_json(tmp_path / "binding.json", dict(
        kind=isolated.KIND, work=isolated.WORK, sources={str(source): RUN.sha256_path(source)},
        settings={"limits": dict(wall_seconds=5., rss_mib=50., poll_seconds=.02)},
    ))
    digest = RUN.sha256_path(tmp_path / "binding.json")
    RUN.atomic_immutable_json(tmp_path / "authority.json", dict(
        binding_sha256=digest, independent_timed_runner_review="synthetic-only"))
    return tmp_path, digest


def start(rehearsal, mode="normal", resume=False):
    root, digest = rehearsal
    return subprocess.Popen(
        [sys.executable, "-B", "-m", MODULE, "invoke", str(root), digest, mode, str(int(resume))],
        cwd=isolated.prep.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


@pytest.mark.parametrize(("mode", "disposition"), [("reject", "native_rejection"), ("rss-limit", "rss_limit")])
def test_first_arm_terminal_failure_does_not_block_second(rehearsal, mode, disposition):
    root, _ = rehearsal
    finish(start(rehearsal, mode))
    state = RUN.status(root)
    assert state["accepted_solves"] == 1
    assert [(a["id"], a["disposition"]) for a in state["attempts"]] == [
        ("maps-only", disposition), ("limits-only", "accepted"),
    ]
    assert state["worker_seconds"] > 0.
    finish(start(rehearsal, resume=True))
    assert RUN.status(root) == state


def test_stop_resume_twice_reuses_accepted_maps(rehearsal):
    root, _ = rehearsal
    first = root / "attempts/attempt-000001/completion.json"
    maps_digest = None
    for ordinal in (2, 3):
        process = start(rehearsal, "stop", resume=ordinal > 2)
        partial = root / f"attempts/attempt-{ordinal:06d}/completion.json"
        try:
            wait_file(partial, process)
            assert RUN.status(root)["accepted_solves"] == 1  # Worker return alone is not acceptance.
            maps_digest = maps_digest or RUN.sha256_path(first)
            RUN.request_stop(root)
        finally:
            finish(process)
        assert RUN.read(root / "outcome.json")["outcome"] == "operator_stop"
    effort = RUN.status(root)["worker_seconds"]
    finish(start(rehearsal, resume=True))
    state = RUN.status(root)
    assert RUN.sha256_path(first) == maps_digest
    assert state["worker_seconds"] > effort > 0.
    assert [(a["id"], a["disposition"]) for a in state["attempts"]] == [
        ("maps-only", "accepted"), ("limits-only", "operator_stop"),
        ("limits-only", "operator_stop"), ("limits-only", "accepted"),
    ]


@pytest.mark.parametrize("mode", ["after-supervision", "spawn-failure", "missing-rss"])
def test_fresh_process_reconciles_publication_and_infrastructure_stops(rehearsal, mode):
    root, _ = rehearsal
    finish(start(rehearsal, mode), 74 if mode == "after-supervision" else 0)
    before = RUN.status(root)
    expected = {"after-supervision": "accepted", "spawn-failure": "launch_failure",
                "missing-rss": "monitoring_failure"}
    assert [(a["id"], a["disposition"]) for a in before["attempts"]] == [("maps-only", expected[mode])]
    finish(start(rehearsal, resume=True))
    after = RUN.status(root)
    assert after["accepted_solves"] == 2
    assert after["attempts"][0] == before["attempts"][0]
    assert len(after["attempts"]) == (2 if mode == "after-supervision" else 3)


def test_provenance_and_authority_checked_before_worker_reservation(rehearsal):
    root, _ = rehearsal
    with pytest.raises(ValueError, match="approved binding digest"):
        isolated.execute(root, "wrong-digest", resume=False)
    (root / "unrelated").touch()
    finish(start(rehearsal, "after-supervision"), 74)
    (root / "fixture").write_text("wrong fixture")
    finish(start(rehearsal, resume=True), 1)
    assert len(RUN.status(root)["attempts"]) == 1


def test_control_evidence_is_independent_of_rejected_sibling(tmp_path, monkeypatch):
    old = tmp_path / "timed-hour6047-001"
    old.mkdir()
    RUN.atomic_immutable_json(old / "binding.json", dict(
        kind="hour6047_timed_v1", work=isolated.legacy.WORK, settings={"limits": {}},
    ))
    digest = RUN.sha256_path(old / "binding.json")
    RUN.atomic_immutable_json(old / "authority.json", dict(
        binding_sha256=digest, independent_timed_runner_review="synthetic-only"))
    monkeypatch.setattr(isolated, "CONTROL", old)
    monkeypatch.setattr(isolated, "CONTROL_BINDING_SHA", digest)

    for ordinal, unit in enumerate(isolated.legacy.WORK, start=1):
        request = dict(**unit, ordinal=ordinal, binding_sha256=digest)
        directory = RUN.reserve(old, ordinal, request)
        (directory / "worker.log").write_text("synthetic\n")
        for name in isolated.HISTORICAL_RECEIPTS:
            writer = RUN.atomic_gzip_json if name.endswith(".gz") else RUN.atomic_immutable_json
            writer(directory / name, {"iteration": ordinal})
        RUN.atomic_gzip_json(directory / "start.json.gz", {"iteration": ordinal, "x0": [0.]})
        RUN.atomic_gzip_json(directory / "verified-start.json.gz", {
            "iteration": ordinal, "physical_start_sha256": "start",
        })
        accepted = unit["id"] == "control"
        RUN.publish(directory, request, "accepted" if accepted else "native_rejection",
                    audit={"passed": accepted}, metrics={"start_sha256": "start", "native_status": 0 if accepted else -1},
                    historical_receipts={name: RUN.sha256_path(directory / name)
                                         for name in isolated.HISTORICAL_RECEIPTS})
        RUN.atomic_immutable_json(directory / "supervision.json", dict(
            disposition="exited", returncode=0, child_reaped=True, samples=2, worker_seconds=.2))

    evidence = isolated.control_evidence()
    arm, files = evidence
    assert arm == isolated.legacy.status(old)["terminal"]["control"]
    assert not any("attempt-000002" in path for path in files)
    sibling_native = old / "attempts/attempt-000002/native-result.json.gz"
    sibling_native.rename(tmp_path / "omitted-sibling.json.gz")
    assert isolated.control_evidence() == evidence

    control_native = old / arm["path"] / "native-result.json.gz"
    control_native.rename(tmp_path / "omitted-control.json.gz")
    with pytest.raises(FileNotFoundError, match="native-result"):
        isolated.control_evidence()
    control_native.write_bytes(b"corrupt native evidence")
    with pytest.raises(ValueError, match="control audit or native evidence changed"):
        isolated.control_evidence()


def test_report_uses_bound_control_and_only_compares_accepted_arms(rehearsal, monkeypatch):
    root, _ = rehearsal
    finish(start(rehearsal, "reject"))
    control = {**RUN.status(root)["terminal"]["limits-only"], "id": "control"}
    monkeypatch.setattr(isolated, "CONTROL", root)
    monkeypatch.setattr(isolated, "control_evidence", lambda: (control, {}))
    state = isolated.report(root)
    assert not state["archived_control"]["counted_as_new_effort"]
    assert state["against_archived_control"] == {
        "limits-only": {"objective_difference": 0., "trajectory_max_abs_differences": {"Pg": 0.}},
    }
    monkeypatch.setattr(isolated, "control_evidence", lambda: (control, {"unexpected source": "changed"}))
    with pytest.raises(ValueError, match="archived control evidence"):
        isolated.report(root)


if __name__ == "__main__":
    verb, *args = sys.argv[1:]
    if verb == "worker":
        directory, behavior, fd = args
        fake_worker(Path(directory), behavior, int(fd))
    else:
        root, digest, mode, resume = args
        invoke(Path(root), digest, mode, bool(int(resume)))
