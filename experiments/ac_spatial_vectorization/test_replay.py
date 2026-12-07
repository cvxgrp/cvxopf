"""Non-solving rehearsals of the observer, archive and interpretation gates."""

import sys
from types import SimpleNamespace

import numpy as np
import pytest

from experiments.case118_tracy_2021 import stage_d_physics

from . import replay, replay_analysis as analysis, run, worker
from .test_runner import TEST_MODULE


def test_fake_native_worker_wraps_existing_handoff_and_publishes(tmp_path, monkeypatch):
    root = tmp_path / "replay"
    root.mkdir()
    old_request = dict(id=replay.ID, phase="solve", fixture="large-surplus", repeat=1, revision="batched")
    bound = dict(work=[old_request], settings={"limits": {}, "ipopt": {}, "snapshot_tolerances": {}}, trace_bytes=64)
    run.atomic_immutable_json(root / "binding.json", bound)
    req = dict(**old_request, binding_sha256=run.sha256_path(root / "binding.json"), ordinal=1)
    attempt = run.reserve(root, 1, req)
    run.atomic_immutable_json(attempt / "launch.json", {"pid": replay.os.getpid()})
    anchor = tmp_path / "history"
    archive_start = dict(x0=[0., 2.], full_canonical_layout=[dict(shape=[2], start=0, stop=2)],
                         native_add_options={"tol": 1e-7}, explicit_adapter_options={},
                         fixed=dict(free=[0, 1], fixed=[], values=[]))
    verified_start = dict(physical_start_sha256="physical")
    run.atomic_gzip_json(anchor / "start.json.gz", dict(iteration=45, **archive_start))
    run.atomic_gzip_json(anchor / "verified-start.json.gz", dict(iteration=45, **verified_start))
    calls = []

    class Native:
        def __init__(self, **kwargs):
            self.callbacks = kwargs["problem_obj"]
            self.options = {}

        def add_option(self, key, value):
            self.options[key] = value

        def get_current_iterate(self, *, scaled):
            assert scaled is False
            return self.point

        def solve(self, x0):
            assert self.options == {"tol": 1e-7}
            assert self.callbacks.objective(x0) == 2.
            assert np.array_equal(x0, [0., 2.])
            calls.append("native")
            self.point = {"x": np.array([0., 2.])}
            assert self.callbacks.intermediate(0, 0, 2., .01, .02, .03) is True
            self.point["x"][:] = [1., 2.]
            assert self.callbacks.intermediate(0, 1, 3., 0., 0., .01) is True
            return self.point["x"], {"status": 0, "obj_val": 3.}

    def adapter(self, data, warm_start, verbose, options, cache):
        x0 = data["x0"]
        nlp = worker.cyipopt.Problem(n=2, m=0, problem_obj=SimpleNamespace(objective=sum))
        nlp.add_option("tol", 1e-7)
        return nlp.solve(x0)[1]

    def solve(**kwargs):
        worker.IPOPT().solve_via_data({"x0": np.array([0., 2.])}, False, True, {}, {})

    monkeypatch.setattr(replay, "validate", lambda _: ({}, anchor, {}))
    monkeypatch.setattr(replay, "build_historical", lambda *args: (SimpleNamespace(solve=solve), {}, {}))
    monkeypatch.setattr(worker, "watch_supervisor", lambda fd: None)
    monkeypatch.setattr(worker.IPOPT, "solve_via_data", adapter)
    monkeypatch.setattr(worker.cyipopt, "Problem", Native)
    monkeypatch.setattr(worker, "start_receipt", lambda *args: archive_start)
    monkeypatch.setattr(worker, "verify_start", lambda *args: verified_start)
    monkeypatch.setattr(worker, "extract_results", lambda build: {"status": "optimal"})
    monkeypatch.setattr(worker, "audit", lambda *args: {"passed": True})
    for key, value in run.THREADS.items():
        monkeypatch.setenv(key, value)

    replay.replay_worker(root, attempt, 0)
    assert calls == ["native"]
    assert worker.cyipopt.Problem is Native and worker.IPOPT.solve_via_data is adapter
    archive = run.check_publication(attempt, "solve")
    assert archive["outcome"] == "accepted"
    evidence = archive["evidence"]
    assert evidence["native_elapsed"] >= evidence["capture_seconds"] >= 0
    assert evidence["final_native_cost"] == 3.
    rows = analysis.read_trace(attempt, evidence, 2)
    assert [r["offset"] for r in rows] == [0, 16]
    assert np.array_equal(np.fromfile(attempt / "iterates.f64", dtype="<f8"), [0., 2., 1., 2.])
    assert np.array_equal(np.load(attempt / "returned.npy"), [1., 2.])
    assert not run.status(root)["terminal"]  # worker publication is not supervised acceptance
    with (attempt / "iterates.f64").open("ab") as stream:
        stream.write(b"extra")
    with pytest.raises(ValueError, match="Trace checksum mismatch"):
        analysis.read_trace(attempt, evidence, 2)


def test_missing_capture_and_byte_ceiling_do_not_stop_observation(tmp_path):
    points = iter([None, {"x": [2.]}, {"x": [3.]}])
    native = SimpleNamespace(get_current_iterate=lambda **kw: next(points))
    with (tmp_path / "vectors").open("xb", buffering=0) as x, (tmp_path / "rows").open("x") as rows:
        trace = replay.Trace(x, rows, n=1, limit=8)
        for iteration in range(3):
            trace.record(native, float(iteration), 0, iteration, 49., 0., 0.)
    payload = (tmp_path / "rows").read_text()
    assert "primal_unavailable" in payload and "trace_byte_limit" in payload
    assert trace.seq == 3 and trace.offset == 8 and trace.missing == 2
    assert np.array_equal(np.fromfile(tmp_path / "vectors", dtype="<f8"), [2.])


def point(cost=49., ens=0., curtailed=25., residual=0., status=False):
    return dict(passed=status, costs={"storage_cost": cost},
                metrics=dict(energy_not_served_mwh=ens, curtailed_mwh=curtailed),
                residuals={"ac_p_balance_pu": residual, "objective_accounting": 0.},
                limits={"ac_p_balance_pu": .00001, "objective_accounting": .0001})


@pytest.mark.parametrize("candidate,passes,usable", [(point(), True, True),
    (point(cost=48.985), True, False), (point(ens=.000002), True, False),
    (point(curtailed=23.9), True, False), (point(residual=.00002), False, False)])
def test_existing_numeric_checks_and_each_materiality_margin(candidate, passes, usable):
    result = analysis.assess(candidate, point(), replay.MARGINS)
    assert result["audit_pass"] is passes and result["usable"] is usable
    assert result["limiting_constraint"] == "ac_p_balance_pu"


def test_landmarks_cannot_bridge_unknown_or_failing_points():
    rows = [dict(seq=i, iteration=i, phase=0, elapsed=float(i), usable=state)
            for i, state in enumerate((False, None, True, False, True, True))]
    result = analysis.landmarks(rows, True, 6.)
    assert result["first_usable"] is None and result["first_observed_usable"]["iteration"] == 2
    assert result["sustained_usable"]["remaining_native_wall_seconds"] == 2.
    assert analysis.landmarks(rows, False, 6.)["sustained_usable"] is None
    rows[1]["usable"] = False
    assert analysis.landmarks(rows, True, 6.)["first_usable"]["iteration"] == 2
    rows[-1]["usable"] = None
    assert analysis.landmarks(rows, True, 6.)["sustained_usable"] is None


def test_endpoint_must_match_both_native_views_and_physical_audit(monkeypatch):
    build = object()
    coordinates = SimpleNamespace(build=build, extract=lambda vec, status: dict(objective=49., Vm=[vec], status=status))
    published = dict(result={"objective": 49., "Vm": [1.], "status": "optimal"}, audit=point(status=True))
    monkeypatch.setattr(worker, "audit", lambda *args: point(status=True))

    def gate(a, b):
        return analysis.endpoint_gate(coordinates, a, b, published, {}, {}, replay.MARGINS)

    rounded = float(np.nextafter(1., 2.))
    assert gate(1., rounded)["Vm"] == rounded - 1.
    with pytest.raises(ValueError, match="public results differ"):
        gate(rounded, 1.)
    with pytest.raises(ValueError, match="physical parity differs: Vm"):
        gate(1., 1.0001)
    checks = iter([point(status=True), point(ens=.000002, status=True)])
    monkeypatch.setattr(worker, "audit", lambda *args: next(checks))
    with pytest.raises(ValueError, match="materiality margins"):
        gate(1., rounded)


def test_shared_log_and_callback_hole_cannot_prove_landmarks():
    def rows(labels):
        native = [[label] for label in labels]
        callbacks = [dict(seq=i, elapsed=float(i), phase=phase, iteration=it, usable=it >= 289)
                     for i, (phase, it) in enumerate(map(analysis.native_key, native))]
        return native, callbacks

    log, captures = rows([str(i) for i in range(392) if i != 288])
    aligned, coverage = analysis.trace_coverage(log, captures, 391)
    assert aligned and not coverage
    marks = analysis.landmarks(captures, aligned and coverage, 399.)
    assert marks["first_observed_usable"]["iteration"] == 289
    assert marks["first_usable"] is marks["sustained_usable"] is None
    log, captures = rows(["0", "1", "1r", "1r", "2", "3"])
    assert analysis.trace_coverage(log, captures, 3) == (True, True)
    assert analysis.trace_coverage(log, captures, 4) == (True, False)
    assert analysis.trace_coverage(log[1:], captures[1:], 3) == (True, False)
    assert analysis.trace_coverage(log, captures[:2]+captures[3:], 3) == (False, True)


def test_one_branch_equation_can_be_the_limiting_audit_check(monkeypatch):
    cycle = point()
    adm = SimpleNamespace(status=np.array([True]), rate_a_mva=np.array([10.]))
    monkeypatch.setattr(stage_d_physics, "make_branch_admittance", lambda _: adm)
    monkeypatch.setattr(stage_d_physics, "reindex_case_to_consecutive", lambda _: ({}, None))
    arrays = dict(Qg=np.empty((1, 0)), load_shed_fraction=np.empty((1, 0)), q_load_shed=np.empty((1, 0)),
                  q_load_served=np.empty((1, 0)), b=np.empty((1, 0)), b_q=np.empty((1, 0)),
                  p_nd=np.empty((1, 0)), q_nd=np.empty((1, 0)))
    for side, p in (("from", 2.), ("to", -1.)):
        for key, value in (("p", p), ("q", 0.), ("s", abs(p))):
            arrays[f"branch_{key}_{side}"] = np.array([[value]])

    def check(name, residual, limit):
        cycle["residuals"][name], cycle["limits"][name] = residual, limit

    kwargs = dict(case={}, generators=[], storage=[], nondispatchable=[],
                  df_load_q=SimpleNamespace(to_numpy=lambda: np.empty((1, 0))))
    stage_d_physics.audit_reactive_channels(arrays, kwargs, check, lambda *args: None,
                                            np.array([[1.+0j]]), np.array([[-1.+0j]]))
    assessment = analysis.assess(cycle, point(), replay.MARGINS)
    assert not assessment["audit_pass"]
    assert assessment["limiting_constraint"] == "branch_p_from_reporting"
    assert assessment["worst_audit_ratio"] == 10_000.


def test_reanalyze_archived_trace_after_plot_only_change(tmp_path, monkeypatch):
    root = tmp_path / "replay"
    history = tmp_path / "history" / "attempt-000045"
    unit = dict(id=replay.ID, phase="solve", fixture="large-surplus", repeat=1, revision="batched")
    anchor = {"binding_sha256": "historical"}
    old = dict(harness={}, source_hashes={"batched": {}},
               settings={"limits": {}, "snapshot_tolerances": {}})
    reference = dict(objective=49., status="optimal", **{k: [[1.]] for k in (
        "Pg", "Qg", "Vm", "Va_deg", "b", "b_q", "soc", "p_nd", "q_nd", "p_load_shed",
    )})
    endpoint = dict(result=reference, audit=point(status=True))
    source_files = dict.fromkeys(replay.REPLAY_FILES, "as-executed")
    bound = replay.protocol(old, unit, anchor, files=source_files)
    run.atomic_immutable_json(root / "binding.json", bound)
    digest = run.sha256_path(root / "binding.json")
    request = dict(**unit, ordinal=1, binding_sha256=digest)
    directory = run.reserve(root, 1, request)
    fake_start = dict(x0=[1.], full_canonical_layout=[dict(shape=[1], start=0, stop=1)],
                      native_add_options={}, explicit_adapter_options={}, fixed=dict(free=[0], fixed=[], values=[]))
    for path in (history, directory):
        run.atomic_gzip_json(path / "start.json.gz", dict(iteration=1, **fake_start))
        (path / "worker.log").write_text("0  4.9000000e+01  0.00e+00\n"
                                         "Number of Iterations....: 0\nEXIT: Optimal Solution Found.\n")
    run.atomic_gzip_json(directory / "verified-start.json.gz", dict(iteration=1, physical_start_sha256="verified"))
    native = SimpleNamespace(get_current_iterate=lambda **_: {"x": [1.]})
    with (directory / "iterates.f64").open("xb", buffering=0) as data, (directory / "iterations.jsonl").open("x") as rows:
        replay.Trace(data, rows, 1, 8).record(native, 0., 0, 0, 49., 0., 0.)
    np.save(directory / "returned.npy", np.array([1.]))
    run.publish(directory, request, "accepted", metrics=dict(native_status=0, start_sha256="verified"), **endpoint,
                evidence=dict(trace=replay.trace_checksums(directory), callbacks=1, missing=0,
                              vector_bytes=8, native_elapsed=1., final_native_cost=49.))
    run.atomic_immutable_json(directory / "supervision.json",
                              dict(disposition="exited", returncode=0, samples=1, child_reaped=True))
    frozen = {p: run.sha256_path(p) for p in [root / "binding.json", *directory.iterdir(), *history.iterdir()]}
    monkeypatch.setattr(replay, "HISTORICAL", history.parent)
    monkeypatch.setattr(replay, "historical", lambda: (old, unit, history, endpoint, anchor))
    monkeypatch.setattr(replay.binding, "verify_context", analysis.forbidden)
    coordinates = SimpleNamespace(data={}, inverse=[], build=object(), mapping=SimpleNamespace(expand=lambda x: x),
                                  extract=lambda x, status="intermediate": dict(reference, status=status))
    monkeypatch.setattr(analysis, "verification", lambda *args: (coordinates, {}))
    monkeypatch.setattr(analysis, "canonical_objective", lambda *args: (49., None))
    monkeypatch.setattr(worker, "audit", lambda *args: point(status=args[1]["status"] == "optimal"))
    monkeypatch.setattr(analysis, "version", lambda _: "test")
    monkeypatch.setattr(replay, "replay_files", lambda: dict(source_files))
    monkeypatch.setattr(analysis, "plot", lambda *args: args[-1].write_bytes(b"original plot"))
    first = analysis.analyze(root)

    updated = dict(source_files, **{"replay_analysis.py": "new plot code"})
    monkeypatch.setattr(replay, "replay_files", lambda: updated)
    monkeypatch.setattr(analysis, "plot", lambda *args: args[-1].write_bytes(b"corrected plot"))
    with pytest.raises(ValueError, match="harness"):
        replay.validate(bound)
    second = analysis.analyze(root)
    a, b = (run.read(output / "audit.json") for output in (first, second))
    assert a["binding_sha256"] == b["binding_sha256"] == digest
    assert a["landmarks"] == b["landmarks"] and b["landmarks"]["first_usable"]["iteration"] == 0
    assert b["analyzer"]["files"] == updated
    assert (first / "trace.png").read_bytes() != (second / "trace.png").read_bytes()
    assert all(run.sha256_path(p) == sha for p, sha in frozen.items())


def test_real_serial_supervisor_resumes_fake_diagnostic_without_relaunch(tmp_path, monkeypatch):
    unit = dict(id=replay.ID, fixture="rehearsal", repeat=1, phase="solve", revision="batched")
    run.atomic_immutable_json(tmp_path / "binding.json", dict(work=[unit], settings={"limits": dict(
        rss_mib=16384., wall_seconds=10., poll_seconds=.025,
    )}))
    digest = run.sha256_path(tmp_path / "binding.json")
    monkeypatch.setattr(replay, "validate", lambda bound: None)
    monkeypatch.setattr(replay.signal, "signal", lambda *args: None)
    def command(root, directory, unit):
        return ([sys.executable, "-m", TEST_MODULE, "worker", str(directory), "complete"],
                dict(replay.os.environ, **run.THREADS))

    monkeypatch.setattr(replay, "command_for", command)
    execute = run.execute
    monkeypatch.setattr(run, "execute", lambda *a, **kw: execute(*a, **kw, rss_reader=lambda pid: 64.))
    with pytest.raises(ValueError, match="separate approval"):
        replay.launch(tmp_path, "0" * 64, resume=False)
    assert not run.directories(tmp_path)
    run.request_stop(tmp_path)
    assert replay.launch(tmp_path, digest, resume=False) == "operator_stop"
    assert replay.launch(tmp_path, digest, resume=True) == "complete"
    directory, = run.directories(tmp_path)
    receipt = run.sha256_path(directory / "supervision.json")
    assert replay.launch(tmp_path, digest, resume=True) == "complete"
    assert run.directories(tmp_path) == [directory]
    assert run.sha256_path(directory / "supervision.json") == receipt


def test_plot_marks_known_and_unknown_candidates(tmp_path):
    pytest.importorskip("matplotlib")
    rows = [dict(seq=i, phase=0, iteration=i, elapsed=float(i), **info) for i, info in enumerate([
        dict(audit_pass=None, usable=None),
        analysis.assess(point(residual=2e-5), point(), replay.MARGINS),
        analysis.assess(point(), point(), replay.MARGINS),
    ])]
    path = tmp_path / "trace.png"
    analysis.plot(rows, analysis.landmarks(rows, True, 3.), replay.MARGINS, path)
    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
