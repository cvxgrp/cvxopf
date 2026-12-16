"""Rehearse real publication paths without a numerical solver."""

from pathlib import Path
from tempfile import TemporaryDirectory
import pytest
from experiments.opf_splitting.trust import batch, fixed


def test_durable_batch(monkeypatch):
    cases = {("case9_ramp", 10): dict(call=10, candidate="p", source="s")}
    setup = fixed.settings("wide32", cases, dict(threads={"test": "1"}))
    calls = []

    def fake(key, src, experiment):
        calls.append(key)
        return dict(
            key=key, **src, setup_s=0.1, wall_s=0.2, steps=[dict(outcome="miss")]
        )

    def interrupt(*a):
        raise KeyboardInterrupt

    with TemporaryDirectory(dir=batch.RESULTS) as d:
        path = Path(d) / "complete"
        monkeypatch.setattr(batch, "evaluate", fake)
        batch.execute(path, setup, cases, None)
        batch.execute(path, setup, cases, None, True)
        assert calls == setup["order"]
        with pytest.raises(ValueError):
            batch.execute(path, dict(setup, policy={}), cases, None, True)
        other = path.parent / "incomplete"
        monkeypatch.setattr(batch, "evaluate", interrupt)
        with pytest.raises(KeyboardInterrupt):
            batch.execute(other, setup, cases, None)
        with pytest.raises(ValueError, match="interrupted"):
            batch.execute(other, setup, cases, None, True)


def test_fixed_keeps_origin(monkeypatch):
    calls = []

    def fake(radius, b, kw, center, origin):
        calls.append((radius, center, origin))
        return dict(outcome="miss", candidate=center + 1)

    monkeypatch.setattr(fixed.run, "trial", fake)
    fixed.experiment("wide32", None, None, 10)
    assert calls == [(0.032, 10, 10), (0.032, 11, 10), (0.032, 12, 10)]
