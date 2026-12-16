"""Run controls and checks of physical vs relaxed domains."""

from dataclasses import asdict
from fractions import Fraction as F

import pytest

from experiments.opf_splitting.inventory_changes import run


def test_changes_resume(tmp_path, monkeypatch):
    root = tmp_path / "cases"
    examples = run.inputs()[:2]
    monkeypatch.setattr(run, "inputs", lambda: examples)
    header = dict(run.config(), start="", revision="", local="", sources="abc")
    monkeypatch.setattr(run, "metadata", header.copy)
    calls = []

    def fake(a, seed):
        calls.append(a.name)
        if len(calls) in (2, 3):
            raise KeyboardInterrupt
        b = dict(eta=["0"] * 5, lower="1", upper="1")
        return dict(inputs=asdict(a), original=dict(full=b, constant=b)), len(calls)

    monkeypatch.setattr(run, "calculate", fake)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    pin = run.lab.digest(root / "II.json")
    header.update(sources="changed")
    with pytest.raises(ValueError):
        run.process(root, "resume")
    header.update(sources="abc")
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "resume")
    assert not (root / "summary.json").exists()
    run.process(root, "resume")
    run.process(root, "resume")
    assert run.lab.digest(root / "II.json") == pin and calls == ["II", "IU", "IU", "IU"]
    run.process(root, "verify")
    assert calls[-2:] == ["II", "IU"]


def test_exact_weak_price():
    a = run.cases.build("weak", {})
    run.check.reference(a, [2, 8, 2, 2], [F(10)] * 3)
    with pytest.raises(AssertionError):
        run.check.reference(a, [2, 8, 2, 2], [F(10), F(11), F(11)])
