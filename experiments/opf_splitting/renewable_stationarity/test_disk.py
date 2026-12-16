"""Checks on the shared multiplier and experiment lifecycle."""

from fractions import Fraction as F

import pytest

from experiments.opf_splitting.renewable_stationarity import recover, run


@pytest.mark.parametrize("p,q", [(0, 0), (0, -3), (4, -3), (1, 1)])
@pytest.mark.parametrize("lam", [F(9), F(1, 10**10)])
def test_pair(p, q, lam):
    y = [F(0)] * 6 + list(map(F, [5, -1, p, 5, 1, q]))
    y[4] = lam
    for m in recover.MODES:
        z = recover.stationary(y, F(25), m)
        assert all(z[j] == old for j, old in enumerate(y) if j not in recover.CHANGED)
        if m != "balanced":
            assert z[4] == lam
        elif (p, q) == (4, -3):
            assert z[4] == 1
        elif p == q == 0:
            assert z[4] == 0
        else:
            assert (z[4] - F(1, 2**72)) ** 2 * 25 < p * p + q * q <= z[4] ** 2 * 25
        for i in (6, 9):
            a, b, d = z[i : i + 3]
            assert a + b == z[4] and a >= 0 and a * a >= b * b + d * d
            if m == "minimal":
                assert a - b == max(y[i] - y[i + 1], d * d / lam)
            else:
                assert a * a == b * b + d * d
    assert y[4] == lam


def test_bad_graph_and_price():
    with pytest.raises(ValueError):
        recover.stationary([F(0)] * 12, F(25), "boundary")
    original, *_ = run.inputs()
    name = run.fixed.CASES[0]
    h = run.fixed.frozen(name, original[name])[2][0]
    b = next(b for b in h.blocks if b.family == "nondispatchable")
    (_, _, K), mapping, _, _ = recover.devices.model(b)
    r2 = F(b.unit.apparent_power_rating) ** 2
    recover.check_layout(K, mapping, r2)
    mapping[0][4][-1] += 1
    with pytest.raises(ValueError, match="disk"):
        recover.check_layout(K, mapping, r2)
    mapping[0][4][-1] -= 1
    mapping[1][10][5] -= F(1, 10**15)
    with pytest.raises(ValueError, match="square"):
        recover.check_layout(K, mapping, r2)


def test_interruption(tmp_path, monkeypatch):
    cases = [dict(case=name, upper="2", old="1") for name in "ab"]
    monkeypatch.setattr(run.fixed, "CASES", list("ab"))
    monkeypatch.setattr(
        run, "inputs", lambda: (dict.fromkeys("ab"), cases, None, cases)
    )
    monkeypatch.setattr(run.fixed, "frozen", lambda *_: (F(1), F(2), []))
    header = dict(prior=run.PRIOR, start="", revision="", local="", policy=1)
    monkeypatch.setattr(run, "metadata", header.copy)
    seen = []

    def fake(case, *_):
        seen.append(case["case"])
        if len(seen) == 2:
            raise KeyboardInterrupt
        return dict(case=case["case"], bounds={"uniform": {"boundary": "1"}})

    monkeypatch.setattr(run, "paired_case", fake)
    path = tmp_path / "demo"
    with pytest.raises(KeyboardInterrupt):
        run.process(path, "run")
    header.update(policy=2)
    with pytest.raises(ValueError, match="configuration"):
        run.process(path, "resume")
    header.update(policy=1)
    run.process(path, "resume")
    assert seen == list("abb")
    run.process(path, "verify")
    assert seen == list("abbab")
