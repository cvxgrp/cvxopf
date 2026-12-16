"""Exact controls on the two-coordinate recovery."""

from fractions import Fraction as F
import pytest
from experiments.opf_splitting.square_stationarity import recover, run


@pytest.mark.parametrize("d", [F(0), F(2), F(-2)])
@pytest.mark.parametrize("target", [F(1, 3), F(8)])
def test_both_sides(d, target):
    for mode in recover.MODES:
        a, b = recover.coordinates(F(2), F(3), d, target, mode)
        assert a + b == target and a > 0
        assert (a - b) == (
            max(F(3), d * d / target) if mode == "minimal" else d * d / target
        )
        assert a * a >= b * b + d * d
        if mode == "boundary":
            assert a * a == b * b + d * d


def test_invalid_cone_or_price():
    with pytest.raises(ValueError):
        recover.coordinates(F(2), F(1), F(2), F(1), "boundary")
    with pytest.raises(ValueError):
        recover.coordinates(F(2), F(3), F(2), F(0), "boundary")


def test_lift_drift():
    original, _, _ = run.inputs()
    _, _, hours = run.fixed.frozen("case14_ramp", original["case14_ramp"])
    b = next(b for b in hours[0].blocks if b.leaf)
    (_, _, K), mapping, offset, charge = run.devices.model(b)
    assert offset < 0 and charge > 0
    c = recover.check_layout(K, mapping)
    assert c == F(float(F(b.unit.cost_coeffs[2]) - b.leaf))
    mapping[0][6][5] += F(1, 10**20)
    with pytest.raises(ValueError, match="wrong priced square"):
        recover.check_layout(K, mapping)


def test_resume(tmp_path, monkeypatch):
    original, books, arms = run.inputs()
    monkeypatch.setattr(run.fixed, "CASES", tuple(c["case"] for c in books[:2]))
    monkeypatch.setattr(run, "inputs", lambda: (original, books[:2], arms[:2]))
    monkeypatch.setattr(run.fixed, "frozen", lambda *_: (F(1), F(2), []))
    for case in books[:2]:
        case.update(old="1", upper="2")
    calls = []

    def fake(case, *_):
        calls.append(case["case"])
        if len(calls) == 2:
            raise KeyboardInterrupt
        return dict(case=case["case"], bounds={"test": dict(boundary="1")})

    header = dict(
        start="", revision="", local="", prior=[run.margins.run.PIN, run.PIN], policy=1
    )
    monkeypatch.setattr(run, "metadata", lambda: header.copy())
    monkeypatch.setattr(run, "paired_case", fake)
    root = tmp_path / "trial"
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    header.update(policy=2)
    with pytest.raises(ValueError):
        run.process(root, "resume")
    header.update(policy=1, revision="new")
    run.process(root, "resume")
    run.process(root, "resume")
    assert calls == ["case9_ramp", "case9_valley", "case9_valley"]
    run.process(root, "verify")
    assert calls[-2:] == ["case9_ramp", "case9_valley"]
