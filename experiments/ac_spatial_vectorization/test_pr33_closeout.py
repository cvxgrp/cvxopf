"""Rehearse the closeout adapter using only fake workers and native entry points."""

import json
import os
from pathlib import Path
from subprocess import run as subprocess_run
import sys

import clarabel
import cvxpy as cp
import cyipopt
import pytest

from . import pr33_closeout as closeout, pr33_closeout_worker as worker, run, study
from .test_runner import TEST_MODULE


REHEARSAL_MODULE = f"{run.PACKAGE}.test_pr33_closeout"


@pytest.fixture
def rehearsal(tmp_path):
    path = tmp_path / "binding.json"
    units = [
        dict(id="probe:1:baseline", fixture="probe", revision="baseline", repetition=1, phase="solve"),
        dict(id="probe:1:socp-start", fixture="probe", revision="combined", repetition=1, phase="seeded"),
    ]
    run.atomic_immutable_json(path, dict(work=units, settings={
        "limits": dict(rss_mib=16384., wall_seconds=10., poll_seconds=.025),
    }))
    return tmp_path, run.sha256_path(path)


def invoke(root, digest, *, mode, resume):
    def command(root, directory, unit):
        behavior = "partial" if mode == "partial" and unit["phase"] == "seeded" else "complete"
        return ([sys.executable, "-B", "-m", TEST_MODULE, "worker", str(directory), behavior], os.environ)

    def after(directory):
        if mode == "stop":
            run.request_stop(root)
        elif mode == "after-publication":
            os._exit(74)

    print(closeout.execute(root, digest, resume=resume, command=command, verify=lambda *_: None,
                           rss_reader=lambda _: 30., after=after))


def supervisor(root, digest, mode="complete", *, resume=False):
    return subprocess_run(
        [sys.executable, "-B", "-m", REHEARSAL_MODULE, str(root), digest, mode, str(int(resume))],
        cwd=run.ROOT, capture_output=True, text=True, timeout=25,
    )


def set_rehearsal_authority(root, digest):
    run.atomic_immutable_json(root / "authority.json", dict(binding_sha256=digest, owner_approval="unit test"))


@pytest.mark.parametrize("mode", ["stop", "after-publication", "partial"])
def test_resume_retains_finalized_receipts_and_retries_only_pending(rehearsal, mode):
    root, digest = rehearsal
    set_rehearsal_authority(root, digest)
    first = supervisor(root, digest, mode)
    assert first.returncode == (74 if mode == "after-publication" else 0), first.stderr
    if mode == "stop":
        assert "operator_stop" in first.stdout
    if mode == "partial":
        assert "worker_failure" in first.stdout
    state = run.status(root)
    assert list(state["terminal"]) == ["probe:1:baseline"]
    assert [unit["id"] for unit in state["pending"]] == ["probe:1:socp-start"]
    receipt = root / state["terminal"]["probe:1:baseline"]["path"] / "completion.json"
    before = run.sha256_path(receipt)
    finished = supervisor(root, digest, resume=True)
    assert finished.returncode == 0, finished.stderr
    assert "complete" in finished.stdout
    state = run.status(root)
    assert state["accepted_solves"] == 2
    assert state["worker_seconds"] >= sum(a["worker_seconds"] for a in state["terminal"].values())
    assert len(state["attempts"]) == 2 + (mode == "partial")
    assert run.sha256_path(receipt) == before


def test_mismatched_authority_does_not_reserve(rehearsal):
    root, digest = rehearsal
    set_rehearsal_authority(root, "other")
    result = supervisor(root, digest)
    assert result.returncode == 1
    assert "No matching closeout launch authority" in result.stderr
    assert not run.directories(root)


@pytest.fixture
def detached_archive(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    protocol = source / "binding.json"
    sides = ("baseline", "combined")
    design = dict(
        revisions=dict.fromkeys(sides, "unused"),
        work=[dict(id=f"probe:1:{side}", fixture="probe", revision=side, repetition=1,
                   initialization="default") for side in sides],
        settings={"limits": dict(rss_mib=16384., wall_seconds=3600., poll_seconds=1.)},
        eligibility_preflight={side: {"probe": {"native": {}}} for side in sides},
        margins=study.MARGINS,
    )
    # Noncanonical whitespace makes this a byte-copy test, not a JSON round trip.
    exact = (json.dumps(design, indent=2) + "\n").encode()
    protocol.write_bytes(exact)
    monkeypatch.setattr(closeout, "PROTOCOL", source)
    monkeypatch.setattr(closeout, "PROTOCOL_SHA256", run.sha256_path(protocol))
    monkeypatch.setattr(closeout, "verify_frozen_inputs", lambda _: None)
    monkeypatch.setattr(closeout, "harness", lambda _: {})
    monkeypatch.setattr(closeout, "worker_json", lambda *_: {"probe": {"layout_sha256": "a" * 64}})

    root = tmp_path / "archive"
    digest = closeout.bind(root)
    assert (root / closeout.RETAINED_PROTOCOL).read_bytes() == exact
    protocol.unlink()
    for ordinal, (unit, seconds) in enumerate(zip(closeout.work(design), (6., 2.), strict=True), 1):
        request = dict(unit, ordinal=ordinal, binding_sha256=digest)
        directory = run.reserve(root, ordinal, request)
        run.atomic_gzip_json(directory / "start.json.gz", dict(iteration=ordinal, x0=[0.]))
        run.atomic_gzip_json(directory / "verified-start.json.gz", dict(
            iteration=ordinal, physical_start_sha256="same-start",
        ))
        run.publish(directory, request, "accepted", audit={"passed": True}, result={"Pg": [1.]},
                    metrics=dict(native_status=0, physical_objective=100., operating_cost=100.,
                                 ens_mwh=None, start_sha256="same-start", native_options_sha256="same-options",
                                 build_to_extraction_seconds=seconds))
        run.atomic_immutable_json(directory / "supervision.json", dict(
            disposition="exited", returncode=0, samples=1, worker_seconds=seconds + 1.,
        ))
    return root, digest


@pytest.mark.parametrize("action", ["status", "report"])
def test_reads_relocated_archive_without_original_inputs(detached_archive, monkeypatch, capsys, action):
    root, digest = detached_archive
    monkeypatch.setattr(sys, "argv", ["pr33_closeout", action, str(root)])
    closeout.main()
    state = json.loads(capsys.readouterr().out)
    assert state["binding_sha256"] == digest
    assert state["accepted_solves"] == 2
    if action == "report":
        [pair] = state["comparisons"]
        assert pair["comparable"] and pair["before_over_after"] == 3.


@pytest.mark.parametrize("reader", [closeout.status, closeout.report])
def test_refuses_missing_or_changed_protocol_copy(detached_archive, reader):
    root, _ = detached_archive
    path = root / closeout.RETAINED_PROTOCOL
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="approved closeout protocol changed"):
        reader(root)
    path.unlink()
    with pytest.raises(FileNotFoundError, match=closeout.RETAINED_PROTOCOL):
        reader(root)


def test_public_donor_failure_is_retained_without_ipopt(monkeypatch):
    from cvxopf.testcases import case9

    kwargs = dict(case=case9(), formulation="ac", automatic_sparse_dispatch=False)
    options = dict(warm_start=False)
    with monkeypatch.context() as hooks:
        hooks.setattr(cyipopt, "Problem", worker.forbid_native)
        hooks.setattr(clarabel, "DefaultSolver", worker.forbid_native)
        seen = {}
        def fake_solver(build, options):
            if build.formulation != "socp":
                pytest.fail("IPOPT must not be entered after donor failure")
            seen.update(solve_options=options, preparation=worker.asdict(build.numerical_preparation),
                        assembly=build.temporal_assembly, buses=build.data["nb"],
                        variables=sum(v.size for v in build.prob.variables()),
                        constraints=sum(c.size for c in build.prob.constraints))
            raise cp.error.SolverError("rehearsed donor failure")

        hooks.setattr(worker.OPFBuild, "_solve", fake_solver)
        with pytest.raises(cp.error.SolverError, match="rehearsed donor failure"):
            worker.sw.build_model(dict(kwargs, ac_initialization="socp")).solve(**options)
        with pytest.raises(ValueError, match="donor path differs"):
            worker.measure(kwargs, "combined", options, {}, donor={})
        build, result, clocks, receipt = worker.measure(kwargs, "combined", options, {}, donor=seen)
        assert build is None and result is None
        assert 0 <= clocks["initialization_seconds"] <= clocks["observed_public_seconds"]
        assert "rehearsed donor failure" in receipt["reason"]


if __name__ == "__main__":
    output, digest, mode, resume = sys.argv[1:]
    invoke(Path(output), digest, mode=mode, resume=bool(int(resume)))
