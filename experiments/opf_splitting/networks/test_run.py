"""Cheap checks of the frozen map and durable arm boundaries."""

from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np
import pytest

from experiments.opf_splitting.networks import run as runner
from experiments.opf_splitting.oracle import Oracle


def test_historical_seed_and_prox():
    from experiments.opf_splitting.oracle import fixture

    a, b = Oracle("base"), runner.NetworkOracle(fixture("base"), 1000)
    assert a.seed["start_sha256"] == b.seed["start_sha256"]
    np.testing.assert_allclose(
        a.prox(a.start, 1.0), b.prox(b.start, 1.0), rtol=0, atol=1e-12
    )


def test_interruption_failure_and_resume(monkeypatch):
    monkeypatch.setattr(runner, "CASES", ("example",))
    monkeypatch.setattr(
        runner, "setup", lambda: dict(limit=1000, inputs={"example": "hash"})
    )
    attempted = []

    def fail(case, method, limit):
        attempted.append(method)
        if method == "hybrid40":
            raise KeyboardInterrupt
        return dict(
            case=case,
            method=method,
            outcome="solver_error",
            exception="solver",
            calls=0,
            best=None,
            physical=None,
            handoff=None,
            wall_seconds=0.1,
        )

    monkeypatch.setattr(runner, "evaluate", fail)
    root = runner.ROOT / "results"
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root) as folder:
        path = Path(folder) / "rehearsal"
        with pytest.raises(KeyboardInterrupt):
            runner.execute(path)
        first = (path / "example_broyden.json").read_bytes()
        with pytest.raises(FileExistsError):
            runner.execute(path, resume=True)
        assert attempted == ["broyden", "hybrid40"]
        assert (path / "example_broyden.json").read_bytes() == first


def test_keep_physical_incumbent(monkeypatch):
    trial = runner.NetworkOracle.__new__(runner.NetworkOracle)
    trial.best, trial.physical, trial.calls, trial.trace = None, None, 0, []
    monkeypatch.setattr(
        trial,
        "audit",
        lambda w, r: dict(ac_feasible=trial.calls == 1, exact_products=True),
    )
    w = np.ones((1, 1, 1))
    for k in (1, 2):
        trial.calls = k
        trial.pending = dict(call=k)
        assert not trial.record(w, w + k**-1)
    assert trial.best["call"] == 2 and trial.physical["call"] == 1
