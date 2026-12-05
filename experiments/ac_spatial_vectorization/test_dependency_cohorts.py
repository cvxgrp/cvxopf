"""Exercise the two-cohort control path with disposable children, never IPOPT."""

from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from . import dependency_cohorts as c, dependency_report, dependency_study as design
from . import run, study, study_binding, test_study


FAKE_MODULE = f"{run.PACKAGE}.test_dependency_cohorts"


def fake_launch(root, directory, unit, repeats, mode):
    hold = mode == "hold" and unit["id"] == f"{study.PROBE}:limits-only"
    reject = mode == "reject-and-cleanup" and unit["id"] == f"{study.PROBE}:combined"
    worker_mode = "hold" if hold else "warmup-failure" if reject else "normal"
    return ([sys.executable, "-B", "-m", test_study.MODULE, "worker", str(directory),
             ",".join(map(str, repeats)), worker_mode], os.environ.copy())


def fake_execute(root, stack, digest, mode, resume):
    supervise = run.supervise
    stop = run.stop_owned_child

    def fast_poll(command, directory, root, limits, *args, **kwargs):
        return supervise(command, directory, root, {**limits, "poll_seconds": .02}, *args, **kwargs)

    def rss(_):
        if mode == "reject-and-cleanup":
            latest = run.directories(root / stack)[-1]
            if run.read(latest / "request.json")["fixture"] == study.CASES[-1]:
                return study.LIMITS["rss_mib"] + 1.
        return 12.

    def cleanup(process, record):
        stop(process, record)
        if mode == "reject-and-cleanup" and record["disposition"] == "rss_limit":
            # The disposable process is reaped. Persist the same receipt a
            # failed cleanup would leave to test recovery on the next resume.
            record.update(child_reaped=False, returncode=None, cleanup_errors=["fake cleanup failure"])

    with patch.object(run, "supervise", fast_poll), patch.object(run, "stop_owned_child", cleanup):
        outcome = c.execute(
            root, stack, digest, resume=resume,
            worker_command=lambda *args: fake_launch(*args, mode),
            verify=lambda *_: None, audit_history=lambda *_: None, rss_reader=rss,
        )
        print(outcome)


@pytest.fixture
def bound(tmp_path):
    digests = {}
    for stack in design.STACKS:
        cohort = tmp_path / stack
        cohort.mkdir()
        run.atomic_immutable_json(cohort / "binding.json", dict(
            schema=c.SCHEMA, stack=stack, work=design.work_matrix(stack),
            margins=study.MARGINS, settings=study_binding.settings(), revisions=design.REVISIONS,
            source_hashes={"limits-only": {study_binding.AC_FILE: "fake-derived-file-digest"}},
        ))
        digests[stack] = run.sha256_path(cohort / "binding.json")
    here = tmp_path / "comparison.json"
    historical = {"directory": str(design.HISTORICAL)}
    if design.HISTORICAL.exists():
        historical.update(design.admit_retained())
    run.atomic_immutable_json(here, dict(
        schema=c.PAIR_SCHEMA, cohorts=digests, historical=historical,
    ))
    return tmp_path, run.sha256_path(here)


def fake_authorize(bound, monkeypatch):
    root, digest = bound
    with monkeypatch.context() as setup:
        setup.setattr(c, "verify_execution", lambda *_: None)
        setup.setattr(c, "verify_history", lambda *_: design.HISTORICAL)
        c.authorize(root, digest, "fake-review")


def launch(bound, stack, mode="normal", resume=False):
    root, digest = bound
    return subprocess.Popen(
        [sys.executable, "-B", "-m", FAKE_MODULE, str(root), stack, digest, mode, str(int(resume))],
        cwd=run.ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )


def finish(child, code=0):
    try:
        output, _ = child.communicate(timeout=60)
        assert child.returncode == code, output
        return output
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


def test_authority_order_serial_stop_and_repeat_resume(bound, monkeypatch):
    root, digest = bound
    # The CLI cannot start either cohort before the comparison is authorized.
    assert "authority.json" in finish(launch(bound, "pinned"), 1)
    fake_authorize(bound, monkeypatch)
    assert "Finish or resume the pinned cohort" in finish(launch(bound, "upgraded"), 1)
    assert not (root / "upgraded/attempts").exists()

    for ordinal in (3, 4):
        active = launch(bound, "pinned", mode="hold", resume=ordinal > 3)
        directory = root / "pinned/attempts" / f"attempt-{ordinal:06d}"
        try:
            test_study.wait_path(directory / "sample-02/request.json")
            assert "BlockingIOError" in finish(launch(bound, "upgraded"), 1)
        finally:
            run.request_stop(root / "pinned")
            assert "operator_stop" in finish(active)

    old = root / "pinned/attempts/attempt-000003/sample-01/completion.json"
    checksum = run.sha256_path(old)
    before = c.cohort_status(root / "pinned")
    assert before["accepted_solves"] == 3
    assert "cleanup_failure" in finish(launch(bound, "pinned", mode="reject-and-cleanup", resume=True))
    current = c.cohort_status(root / "pinned")
    assert not current["pending"] and current["attempts"][-1]["cleanup_failed"]
    assert "reconcile worker cleanup" in finish(launch(bound, "upgraded"), 1)
    assert not (root / "upgraded/attempts").exists()
    assert current["worker_seconds"] > before["worker_seconds"]
    assert current["accepted_solves"] == 11
    assert run.sha256_path(old) == checksum
    probe = current["groups"][f"{study.PROBE}:limits-only"]
    assert [row["ordinal"] for row in probe["repetitions"].values()] == [3, 5, 5]
    assert [row["disposition"] for row in current["groups"][f"{study.PROBE}:combined"]["repetitions"].values()
            ] == ["not_run"] * 3
    last = root / "pinned" / current["attempts"][-1]["path"]
    supervision_sha = run.sha256_path(last / "supervision.json")
    assert "complete" in finish(launch(bound, "pinned", resume=True))
    resumed = c.cohort_status(root / "pinned")
    assert len(resumed["attempts"]) == len(current["attempts"])
    assert not resumed["attempts"][-1]["cleanup_failed"]
    assert run.sha256_path(last / "supervision.json") == supervision_sha
    assert "complete" in finish(launch(bound, "upgraded"))
    assert "complete" in finish(launch(bound, "upgraded", resume=True))
    assert c.cohort_status(root / "upgraded")["accepted_solves"] == 28
    assert run.sha256_path(root / "comparison.json") == digest

    if design.HISTORICAL.exists():
        # Feed the real retained cells and the finalized fake cohorts through
        # the same reader and comparison path. Do not substitute historical
        # combined samples for the deliberate rejection on the pinned stack.
        report = dependency_report.report(root)
        assert report["hour6047"]["pinned"] == {"baseline": "accepted", "combined": "accepted"}
        assert set(report["observations"]["pinned"][f"{study.PROBE}:baseline"]) == {1, 2, 3}
        assert report["observations"]["pinned"][f"{study.PROBE}:baseline"][1]["cohort"] == "retained"
        row = next(row for row in report["comparisons"] if
                   (row["axis"], row["fixture"], row["arm"]) == ("dependency", study.PROBE, "combined"))
        assert "baseline_over_candidate" not in row
        assert row["repetitions"][0]["dispositions"] == ["not_run", "accepted"]
        assert report["nominal_series"]["upgraded"]["combined"] == dict(
            accepted=3, planned=3, median_seconds=1., range_seconds=[1., 1.],
        )
        assert "median_seconds" not in report["nominal_series"]["pinned"]["combined"]
        assert report["nominal_series"]["pinned"]["baseline"]["accepted"] == 3
        assert report["builders"]["limits-only"] == dict(
            base_revision=design.REVISIONS["baseline"], thermal_helper_revision=design.REVISIONS["combined"],
            derived_ac_problem_sha256="fake-derived-file-digest",
        )


def test_resume_honors_stop_during_historical_validation(bound, monkeypatch):
    root, digest = bound
    fake_authorize(bound, monkeypatch)
    run.request_stop(root / "pinned")
    (old,) = run.stop_requests(root / "pinned")

    def check_history(_):
        run.request_stop(root / "pinned")

    def forbid_launch(*_):
        pytest.fail("The supervisor attempted a launch after a fresh stop")

    result = c.execute(root, "pinned", digest, resume=True, worker_command=forbid_launch,
                       verify=lambda *_: None, audit_history=check_history)
    assert result == "operator_stop"
    assert not (root / "pinned/attempts").exists()
    assert old.with_name(old.name.replace("pending-", "acknowledged-", 1)).is_file()
    (live,) = run.stop_requests(root / "pinned")
    assert live != old


def test_rejects_runtime_drift():
    common = dict(
        platform="test", machine="test", python="3.11", ipopt={}, native_links=[], native_link_hashes={},
        study_threads={}, worker_threads={}, lockfile_sha256="lock",
        python_binary_sha256="python", fixed_numpy_scipy_binaries={"numpy.so": "numpy"},
        native_extensions={"cyipopt/extension": "ipopt"},
    )
    environments = {side: dict(
        **common, executable=f"/test/{side}/bin/python",
        installed={**versions, "numpy": "2.4.6"}, packages={**versions, "numpy": "2.4.6"},
    ) for side, versions in design.STACKS.items()}
    old = deepcopy(environments["pinned"])
    c.verify_runtimes(environments, old)
    drift = deepcopy(environments)
    drift["upgraded"]["installed"]["numpy"] = "2.4.7"
    with pytest.raises(ValueError, match="Other dependency changes"):
        c.verify_runtimes(drift, old)
    drift = deepcopy(environments)
    drift["upgraded"]["fixed_numpy_scipy_binaries"] = {"numpy.so": "different-binary"}
    with pytest.raises(ValueError, match="Unmatched dependency-study runtime"):
        c.verify_runtimes(drift, old)


if __name__ == "__main__":
    root, stack, digest, mode, resume = sys.argv[1:]
    fake_execute(Path(root), stack, digest, mode, bool(int(resume)))
