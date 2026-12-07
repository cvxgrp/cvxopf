"""No optimizer runs: original-unit admission and disposable worker rehearsals."""

from datetime import date
import os
from pathlib import Path
from statistics import mean
import subprocess
import sys
from time import monotonic, sleep
from types import SimpleNamespace

import pytest

from experiments.ac_spatial_vectorization import run, socp_start_study

from . import fixtures, reporting, runner


MODULE = "experiments.tracy_ac_initialization.test_runner"


def test_sampling_independent_calendar_and_crosses():
    batteries = SimpleNamespace(itertuples=lambda: [
        SimpleNamespace(device_id=f"b{i}", capacity_mwh=10 + i, apparent_power_rating_mva=5)
        for i in range(27)])
    manifest = fixtures.sample(batteries)
    assert fixtures.sample(batteries) == manifest
    historical_hours = {hour for start, stop in fixtures.historical_windows() for hour in range(start, stop)}
    candidate_days = sorted(j for group in manifest["eligible"].values() for j in group)
    assert candidate_days == [j for j in range(365) if not set(range(24*j, 24*j+24)) & historical_hours]
    neutral_days = []
    for pairs in manifest["batches"].values():
        neutral, rest = pairs[:12], pairs[12:]
        assert len(pairs) == 30
        assert {r["month"] for r in neutral} == set(range(1, 13))
        assert all(r["cell"] == "neutral" and r["u"] == r["v"] == .5 for r in neutral)
        assert sum(r["ordinary_first"] for r in neutral) == 6
        assert sum(r["ordinary_first"] for r in rest if r["cell"] in fixtures.CELLS) == 8
        by_date = {r["date"]: r for r in neutral}
        neutral_days.extend(by_date)
        repeat = [r for r in rest if r["cell"] == "repeat"]
        assert len({(r["month"]-1)//3 for r in repeat}) == len(repeat) == 2
        assert all(r["ordinary_first"] != by_date[r["date"]]["ordinary_first"] for r in repeat)
        diagnostics = {r["date"] for r in rest if r["cell"] in fixtures.CELLS}
        assert {(date.fromisoformat(d).month - 1)//3 for d in diagnostics} == set(range(4))
        for day in diagnostics:
            a, b, c, d = (next(r for r in rest if r["date"] == day and r["cell"] == cell)
                          for cell in fixtures.CELLS)
            assert a["u"] == b["u"] < .5 <= c["u"] == d["u"]
            assert a["v"] == c["v"] < .5 <= b["v"] == d["v"]
            assert d["terminal_soc_mwh"] == [d["v"] * (10+i) for i in range(27)]
    assert len(set(neutral_days)) == len(neutral_days) == 24
    with pytest.raises(ValueError, match="unreachable"):
        fixtures.check_reachability(0, 30, 30, 1, 24, 1)


def make_binding(output, budget=14400., wall=3600.):
    """Real receipt format, tiny work list and settings; no production authority."""
    design = dict(month=1, u=.5, v=.5, cell="neutral")
    pairs = [dict(design, id="first", date="2021-01-02", ordinary_first=False),
             dict(design, id="second", date="2021-01-03", ordinary_first=True)]
    sampling = dict(batches={b: pairs for b in fixtures.BATCHES}, eligible={"1": list(range(12))})
    sampling_path = output / "sampling.json"
    run.atomic_immutable_json(sampling_path, sampling)
    common = dict(schema=runner.SCHEMA, revision=runner.REVISION, sampling_sha256=run.sha256_path(sampling_path))
    digests = {}
    for batch in fixtures.BATCHES:
        path = output / batch / "binding.json"
        run.atomic_immutable_json(path, dict(**common, batch=batch, work=fixtures.work(pairs),
                                             settings=dict(limits=dict(wall_seconds=wall, rss_mib=16384,
                                                                       poll_seconds=.02, batch_worker_seconds=budget)),
                                             fixtures={r["id"]: {} for r in pairs}))
        digests[batch] = run.sha256_path(path)
    run.atomic_immutable_json(output / "binding.json", dict(**common, batches=digests))
    return output / "pilot"


def fake_publish(root, directory):
    req = run.read(directory / "request.json")
    if req["phase"] == "donor":
        usable = req["fixture"] == "first"
        run.publish(directory, req, "recovered_candidate" if usable else "no_usable_seed",
                    metrics={"workflow_seconds": 2.})
    else:
        phase = req["phase"]
        donor = (socp_start_study.donor_reference(root, root / "attempts/attempt-000001")
                 if phase == "seeded" else None)
        run.atomic_gzip_json(directory / "start.json.gz", {"iteration": req["ordinal"]})
        run.atomic_gzip_json(directory / "verified-start.json.gz", dict(
            iteration=req["ordinal"], physical_start_sha256=phase))
        run.publish(directory, req, "accepted", donor=donor, audit={"passed": True}, result={"Pg": [1.]},
                    metrics=dict(start_sha256=phase, native_status=0, ens_mwh=0., curtailment_mwh=0.,
                                 layout_sha256="model", native_options_sha256="options", ordered_start_sha256=phase,
                                 build_to_extraction_seconds=3. if phase == "seeded" else 9.,
                                 operating_cost=100., physical_objective=100.))


def fake_worker(root, directory, mode, fd):
    from experiments.ac_spatial_vectorization.worker import watch_supervisor

    from .worker import live_request

    watch_supervisor(fd)
    live_request(root, directory, run.read(root / "binding.json"), run.sha256_path(root / "binding.json"))
    if mode == "worker-loss":
        sys.exit(9)
    if mode != "wait":
        fake_publish(root, directory)
    if mode == "wait" or (mode == "hold-seeded" and run.read(directory / "request.json")["phase"] == "seeded"):
        run.atomic_immutable_json(directory / "waiting.json", {})
        sleep(120)


def fake_execute(root, mode, resume):
    def command(batch, directory, _):
        python = "unavailable-tracy-test-python" if mode == "launch-failure" else sys.executable
        return ([python, "-B", "-m", MODULE, "worker", str(batch), str(directory), mode], os.environ.copy())

    def after(directory):
        if mode == "stop-after-donor" and run.read(directory / "request.json")["phase"] == "donor":
            run.request_stop(root)

    digest = run.sha256_path(root / "binding.json")
    outcome = runner.execute(root, digest, resume=resume, command=command, verify=lambda *_: None,
                             after=after, rss_reader=lambda _: None if mode == "monitor-loss" else 10.)
    return runner.print_execution_result(outcome)


def launch(root, mode="normal", *, resume=True):
    return subprocess.Popen([sys.executable, "-B", "-m", MODULE, "supervisor", str(root), mode, str(int(resume))],
                            cwd=run.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def finished(process, result=None, code=0):
    try:
        out, _ = process.communicate(timeout=20)
        assert process.returncode == code, out
        if result is not None:
            assert result in out, out
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def wait_path(path):
    deadline = monotonic() + 12
    while not path.exists() and monotonic() < deadline:
        sleep(.02)
    assert path.exists(), path


def allow_fake(root):
    run.atomic_immutable_json(root / "authority.json", dict(
        binding_sha256=run.sha256_path(root / "binding.json"), independent_review="fake-worker test only"))


def test_stop_resume_completion_and_confirmation_isolation(tmp_path):
    root = make_binding(tmp_path)
    confirmation = tmp_path / "confirmation"
    finished(launch(confirmation, resume=False), "Finish the pilot", code=1)
    allow_fake(root)
    finished(launch(root, "stop-after-donor", resume=False), "operator_stop")
    donor = root / "attempts/attempt-000001/completion.json"
    saved = run.sha256_path(donor)
    assert runner.status(root)["pending"][0]["phase"] == "seeded"
    child = launch(root, "hold-seeded")
    try:
        wait_path(root / "attempts/attempt-000002/waiting.json")
        state = runner.status(root)
        assert "first:seeded" not in state["terminal"]
        assert state["invocation"]["start"]["resume"] and state["outcome"] is None
        assert state["previous_invocation_outcome"]["outcome"] == "operator_stop"
        assert state["previous_invocation_outcome"]["invocation_id"] != state["invocation"]["id"]
        run.request_stop(root)
        finished(child, "operator_stop")
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
    finished(launch(root, "launch-failure"), '"launch_failure"', code=1)
    finished(launch(root, "monitor-loss"), '"monitoring_failure"', code=1)
    finished(launch(root, "worker-loss"), '"worker_failure"', code=1)
    finished(launch(root), "complete")
    assert run.sha256_path(donor) == saved
    result = reporting.report(root)
    assert [r["seeded"]["disposition"] for r in result["comparison"]] == ["accepted", "not_run"]
    assert result["comparison"][0]["seconds_saved"] == 4.
    assert result["neutral"]["accepted_by_one_policy"][0]["policy"] == "ordinary"
    attempts = result["state"]["attempts"]
    assert sum(a["phase"] == "donor" for a in attempts) == 2
    finished(launch(root), "complete")
    assert runner.status(root)["attempts"] == attempts
    finished(launch(confirmation, resume=False), "requires separate approval", code=1)
    assert not run.directories(confirmation)


def prime_elapsed(root, amounts):
    bound = run.read(root / "binding.json")
    digest = run.sha256_path(root / "binding.json")
    for ordinal, (unit, spent) in enumerate(zip(bound["work"], amounts), start=1):
        allowance = run.reservation_limit(bound["settings"]["limits"], sum(amounts[:ordinal - 1]))
        directory = run.reserve(root, ordinal, dict(**unit, ordinal=ordinal, binding_sha256=digest,
                                                    reserved_wall_seconds=allowance))
        fake_publish(root, directory)
        run.atomic_immutable_json(directory / "supervision.json", dict(
            disposition="exited", returncode=0, samples=1, child_reaped=True, worker_seconds=spent))


def test_lost_supervisor_charges_exact_clipped_reservation_once(tmp_path):
    root = make_binding(tmp_path)
    allow_fake(root)
    prime_elapsed(root, [3600., 3600., 3600., 3510.])
    child = launch(root, "wait")
    directory = root / "attempts/attempt-000005"
    try:
        wait_path(directory / "waiting.json")
        assert run.read(directory / "request.json")["reserved_wall_seconds"] == 90.
    finally:
        child.kill()
        child.wait(timeout=5)
        child.stdout.close()
    # Wait for the watchdog to finish its child before taking its inherited lock.
    import fcntl

    with (root / "supervisor.lock").open("rb") as lock:
        until = monotonic() + 5
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                assert monotonic() < until
                sleep(.02)
    assert not (directory / "supervision.json").exists()
    for _ in range(2):
        finished(launch(root), "budget_exhausted")
        state = runner.status(root)
        assert (state["worker_seconds"], state["estimated_worker_seconds"], state["remaining_worker_seconds"]) == (
            14400., 90., 0.)
        assert state["attempts"][-1]["disposition"] == "interrupted_supervisor"
        assert state["pending"] and len(state["attempts"]) == 5


def test_live_clipped_deadline_is_batch_exhaustion(tmp_path):
    root = make_binding(tmp_path, budget=2., wall=10.)
    allow_fake(root)
    finished(launch(root, "wait", resume=False), "budget_exhausted")
    state = runner.status(root)
    assert state["pending"] and not state["terminal"] and len(state["attempts"]) == 1
    attempt = state["attempts"][0]
    assert attempt["supervisor_disposition"] == "wall_limit" and attempt["disposition"] == "budget_exhausted"
    assert state["estimated_worker_seconds"] == 0. and attempt["worker_seconds"] >= 2.


def test_budget_stop_is_not_a_one_policy_win(tmp_path):
    root = make_binding(tmp_path, budget=60., wall=30.)
    allow_fake(root)
    prime_elapsed(root, [30., 30.])  # Donor and seeded finish; ordinary remains untried.
    finished(launch(root), '"budget_exhausted"')
    result = reporting.report(root)
    assert len(result["state"]["attempts"]) == 2
    assert result["comparison"][0]["seeded"]["disposition"] == "accepted"
    assert result["neutral"]["accepted_by_one_policy"] == []
    assert result["neutral"]["accepted_with_incomplete_counterpart"] == [dict(
        date="2021-01-02", policy="seeded", other_disposition="pending", other_reason="batch_budget_exhausted")]


def test_timing_population_requires_all_months():
    def row(m, x):
        return dict(design=dict(date=f"2021-{m:02d}-15", month=m), ordinary={"disposition": "accepted"},
                    seeded={"disposition": "accepted"}, pair=dict(comparable=True, timing=dict(delta_seconds=-x,
                    observed_regression=False, baseline_seconds=100., candidate_seconds=100.-x)))

    eligible = {str(m): list(range(m)) for m in range(1, 13)}
    rows = [row(m, m) for m in range(1, 13)]
    assert reporting.neutral_summary(rows, eligible)["weighted_mean_seconds"] == sum(m*m for m in range(1, 13))/78
    rows[2]["pair"]["comparable"] = False
    summary = reporting.neutral_summary(rows, eligible)
    assert summary["weighted_mean_seconds"] is None and summary["missing_months"] == [3]
    assert summary["conditional_mean_seconds"] == mean(m for m in range(1, 13) if m != 3)


@pytest.mark.skipif(not fixtures.prepare.SOURCE.is_file(), reason="owner-supplied Tracy CSV unavailable")
def test_actual_crossed_day_slices_and_targets():
    from experiments.ac_spatial_vectorization.socp_start_worker import donor_kwargs
    from experiments.ac_spatial_vectorization.study_worker import build_model

    from .worker import verify_build

    prepared = fixtures.e3_prepared.verified_inputs()
    manifest = fixtures.sample(prepared.batteries)
    pair = next(p for p in manifest["batches"]["pilot"] if p["cell"] == "low-high")
    ids = manifest["storage_device_ids"]
    ac = fixtures.kwargs_for(prepared, pair, ids)
    socp = donor_kwargs(ac)
    assert fixtures.physical_record(ac) == fixtures.physical_record(socp)
    for kw in (ac, socp):
        verify_build(build_model(kw), kw, prepared, pair, ids)


if __name__ == "__main__":
    action, root, *args = sys.argv[1:]
    if action == "worker":
        fake_worker(Path(root), Path(args[0]), args[1], int(args[2]))
    elif action == "supervisor":
        sys.exit(fake_execute(Path(root), args[0], bool(int(args[1]))))
