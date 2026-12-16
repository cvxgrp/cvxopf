"""Solver-free checks for the independent snapshots."""

import json
import subprocess

import pytest

from . import inputs, replay, snapshots
from .snapshot_audit import audit


@pytest.fixture(autouse=True)
def project_root(monkeypatch):
    # The pytest entry point may place experiments/, not its parent, on sys.path.
    monkeypatch.syspath_prepend(str(snapshots.HERE.parents[1]))


def test_replay_and_controls(monkeypatch):
    if not (inputs.INPUT_DIR / inputs.REFERENCE).exists():
        pytest.skip("fetch the 16h inputs to exercise the reference")
    model, ac = inputs.load_inputs(inputs.INPUT_DIR)
    reactors = snapshots.reconstruct_reactors(model)
    captured = {}
    assign = replay._assign_graph

    def capture(build, values):
        captured.update(build=build, primal=values, objective=ac["objective"])
        return assign(build, values)

    monkeypatch.setattr(replay, "_assign_graph", capture)
    replay.replay(model, ac, reactors)
    assert not audit(model, reactors, **captured)["failed"]
    assert (
        "balance_mvar"
        in audit(model, {k: -v for k, v in reactors.items()}, **captured)["failed"]
    )
    captured["primal"]["theta"] += 0.01
    assert "reference_rad" in audit(model, reactors, **captured)["failed"]
    captured["primal"]["Pg"][0] = float("nan")
    with pytest.raises(ValueError, match="invalid variable Pg"):
        audit(model, reactors, **captured)


def test_preparation_does_not_read_ac(tmp_path, monkeypatch):
    if not (inputs.INPUT_DIR / inputs.MODEL).exists():
        pytest.skip("fetch the 16h model")
    (tmp_path / inputs.MODEL).write_bytes(
        (inputs.INPUT_DIR / inputs.MODEL).read_bytes()
    )
    monkeypatch.setattr(inputs, "INPUT_DIR", tmp_path)
    _, _, build = snapshots.prepare("16h")
    assert (build.variables["theta"].value == 0).all()
    assert (build.variables["v"].value == 1).all()
    (tmp_path / snapshots.MORNING).write_bytes(b"{}")
    with pytest.raises(ValueError, match="SHA-256"):
        snapshots.prepare("04h")


def test_worker_publication_without_optimizer(tmp_path, monkeypatch):
    """Exercise the real archive writers with the assigned reference in a temp dir."""
    from experiments.ac_spatial_vectorization import worker

    if not (inputs.INPUT_DIR / inputs.REFERENCE).exists():
        pytest.skip("fetch the 16h inputs to rehearse publication")
    model, ac = inputs.load_inputs(inputs.INPUT_DIR)
    reactors = snapshots.reconstruct_reactors(model)
    build = replay.build_case(model, reactors)
    monkeypatch.setattr(replay, "build_case", lambda *a: build)
    replay.replay(model, ac, reactors)
    monkeypatch.setattr(snapshots, "prepare", lambda hour: (model, reactors, build))

    def simulate(build, settings, capture):
        capture({"problem": build.prob, "x0": build.variables["v"].value}, {}, {}, {})
        monkeypatch.setattr(build.prob, "_status", "optimal")
        monkeypatch.setattr(build.prob, "_value", ac["objective"])
        return {"native_status": 0}

    monkeypatch.setattr(worker, "solve", simulate)
    for name in ("worker.log", "request.json"):
        (tmp_path / name).touch()
    snapshots.worker("16h", tmp_path)
    for name in ("model", "start", "point", "result"):
        assert json.loads((tmp_path / f"{name}.json").read_text())
    with pytest.raises(ValueError, match="fresh attempt"):
        snapshots.worker("16h", tmp_path)


@pytest.mark.parametrize("event", ["worker_error", "timeout", "interrupted"])
def test_noncompletion_and_no_overwrite(tmp_path, monkeypatch, event):
    from experiments.ac_spatial_vectorization import run  # noqa: F401

    monkeypatch.setattr(snapshots, "RESULTS", tmp_path)
    path = tmp_path / "abc" / "16h"

    def simulate(cmd, **kwargs):
        (path / "result.json").write_text('{"outcome":"accepted"}')
        if event == "timeout":
            raise subprocess.TimeoutExpired(cmd, snapshots.TIMEOUT)
        if event == "interrupted":
            raise KeyboardInterrupt
        return subprocess.CompletedProcess(cmd, 1)

    monkeypatch.setattr(subprocess, "run", simulate)
    with pytest.raises(KeyboardInterrupt if event == "interrupted" else SystemExit):
        snapshots.run_one("16h", "abc")
    assert json.loads((path / "status.json").read_text())["outcome"] == event
    with pytest.raises(FileExistsError):
        snapshots.run_one("16h", "abc")
