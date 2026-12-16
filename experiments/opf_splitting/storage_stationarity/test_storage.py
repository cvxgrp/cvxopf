"""Synthetic controls for the storage support calculation and batch restart."""

from fractions import Fraction as F

import pytest

from experiments.opf_splitting.storage_stationarity import recover, run


def seed():
    y = [F(0)] * 16
    y[5:9] = map(F, [4, 3, 2, 1])
    y[12], y[15] = F(1), F(-2)
    recover.balance(y, F(10))
    return y


@pytest.mark.parametrize("a", [-7, -2, -1, 0, 1, 2, 7])
@pytest.mark.parametrize("q", [0, -4, 3])
def test_signed_aging_and_boundary(a, q):
    y = seed()
    z = recover.proposal(y, F(a), F(q), F(2), F(10), "joint")
    assert z[:4] == [0, 0, a, q] and z[5:7] == [0, 0] and z[9] == 1
    assert z[7] + z[8] == 2 and min(z[7:9]) >= 0
    assert z[7] - z[8] == max(-2, min(2, a))
    assert z[12] * 2 == -a + z[7] - z[8] and z[15] * 2 == -q
    assert (z[4] == 0) == (abs(a) <= 2 and not q)
    for i in (10, 13):
        u, v, d = z[i : i + 3]
        assert u >= 0 and u + v == z[4] and u * u == v * v + d * d
    cost = 100 * z[4] + z[10] - z[11] + z[13] - z[14]
    assert cost**2 >= 100 * (max(0, abs(a) - 2) ** 2 + q * q)
    assert y == seed()


def test_partition():
    y = seed()

    def arm(name):
        return recover.proposal(y, F(-5), F(2), F(2), F(10), name)

    z = arm("disk")
    assert z[:4] == y[:4] and z[5:10] == y[5:10] and z[12:16:3] == y[12:16:3]
    z = arm("stationary")
    assert z[:2] == [1, 1] and z[5:7] == [4, 3] and z[12] == F(7, 2)
    z = arm("inventory")
    assert z[:2] == [0, 0] and z[7:9] == [F(3, 2), F(1, 2)] and z[12] == 3
    z = arm("joint")
    assert z[7:9] == [0, 2] and z[12] == F(3, 2)
    with pytest.raises(ValueError):
        arm("other")


def test_drift():
    archive, *_ = run.inputs()
    name = run.fixed.CASES[0]
    h = run.fixed.frozen(name, archive[name])[2][0]
    b = next(b for b in h.blocks if b.family == "storage")
    (_, _, K), mapping, _, _ = recover.devices.model(b)
    recover.check_layout(b, K, mapping)
    mapping[1][1][4] = 1
    with pytest.raises(ValueError):
        recover.check_layout(b, K, mapping)
    mapping[1][1][4] = -1
    K["direction"][0] = float(b.p + b.gamma)
    with pytest.raises(ValueError):
        recover.check_layout(b, K, mapping)


def test_repeated_resume(tmp_path, monkeypatch):
    cases = [dict(case=name, upper="2", old="1") for name in "ab"]
    monkeypatch.setattr(run.fixed, "CASES", list("ab"))
    monkeypatch.setattr(
        run, "inputs", lambda: (dict.fromkeys("ab"), cases, None, cases, cases)
    )
    monkeypatch.setattr(run.fixed, "frozen", lambda *_: (F(1), F(2), []))
    header = dict(prior=run.PRIOR, start="", revision="", local="", policy=1)
    monkeypatch.setattr(run, "metadata", header.copy)
    seen = []

    def fake(case, *_):
        seen.append(case["case"])
        if len(seen) in (2, 3):
            raise KeyboardInterrupt
        return dict(case=case["case"], bounds={"uniform": {"joint": "1"}})

    monkeypatch.setattr(run, "paired_case", fake)
    path = tmp_path / "demo"
    with pytest.raises(KeyboardInterrupt):
        run.process(path, "run")
    first = run.lab.digest(path / "a.json")
    header.update(policy=2)
    with pytest.raises(ValueError, match="configuration"):
        run.process(path, "resume")
    header.update(policy=1)
    with pytest.raises(KeyboardInterrupt):
        run.process(path, "resume")
    run.process(path, "resume")
    run.process(path, "resume")
    assert seen == list("abbb") and first == run.lab.digest(path / "a.json")
    run.process(path, "verify")
    assert seen == list("abbbab")
