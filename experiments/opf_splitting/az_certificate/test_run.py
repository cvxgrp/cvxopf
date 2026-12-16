"""Qualification of proof assembly and interruption-safe local receipts."""

from fractions import Fraction as F
from types import SimpleNamespace

import numpy as np
import pytest

from experiments.opf_splitting.az_certificate import run, support


def test_interrupted(tmp_path):
    p = tmp_path / "run"
    setup = dict(hours=["one", "two"])
    calls = []

    def record(t):
        calls.append(t)
        if t == 1 and len(calls) < 4:
            raise KeyboardInterrupt
        return {"proof": {}}

    for resume in (False, True):
        with pytest.raises(KeyboardInterrupt):
            run.hours(p, setup, resume, record)
    with pytest.raises(ValueError, match="identity"):
        run.hours(p, dict(hours=["one", "three"]), True, record)
    rows, _ = run.hours(p, setup, True, record)
    assert calls == [0, 1, 1, 1] and [r["attempt"] for r in rows] == [0, 2]
    assert len(list(p.glob("*.failure"))) == 2


@pytest.mark.parametrize(
    "throughput,lossy,cyclic",
    [
        (False, False, False),
        (True, False, False),
        (True, True, False),
        (True, True, True),
    ],
)
def test_dual_support(throughput, lossy, cyclic):
    a = SimpleNamespace(
        M=100,
        T=3,
        study=SimpleNamespace(throughput=throughput, lossy=lossy, cyclic=cyclic),
        caps=np.array([100.0]),
        p=np.zeros((3, 1)),
        energy=np.array([[20.0], [75.0], [10.0], [20.0]]),
        bat=[0],
        cost=np.array([[10.0, 700.0, 0.0]]),
        buses=[0],
        pmax=np.ones((3, 1)),
        pmin=-np.ones((3, 1)),
    )
    xs, bill, _ = support.schedule(a)
    rho, ch, dis = support.factors(a)
    e0 = F(50) if not cyclic else F(50) - 30 * F(999999999, 10**9)
    e = e0
    for (x,) in xs:
        e = rho * e - 100 * x * (dis if x > 0 else ch)
        assert 0 <= e <= 100
    assert e == e0
    p = np.array([[30.0], [1.0], [23.0]])
    for g in (None, [[0.0, 17.0, 5.0]]):
        val, prices = support.storage(a, p, g)
        assert val == support.storage(a, p, prices)[0]
        assert val <= bill - sum(
            100 * support.f(y) * x[0] for y, x in zip(p[:, 0], xs, strict=True)
        )
    with pytest.raises(ValueError, match="energy prices"):
        support.storage(a, p, [[-22, 11, 12]])


def test_outward():
    val = F(1, 3)
    assert run.bound_display(val, False) < val < run.bound_display(val)


def test_no_feasible_upper_no_gap():
    a = SimpleNamespace(bat=[], obj=9, study=SimpleNamespace(lossy=False))
    rows = [
        dict(
            p=[0.0],
            proof={"failure": "over limit"},
            seconds=0.1,
            residual=0,
            conventional="8",
            gram=dict(lower="-1", repair_cost=0),
        )
    ]
    r = run.summarize(a, rows, F(0), 0)
    assert r["missing"] == {"0": "over limit"} and F(r["lower"]) == 7
    assert not {"upper", "upper_usd", "gap_ppm", "gap_usd"}.intersection(r)


def test_pair_subtraction():
    from experiments.opf_splitting.az_certificate.overview import compare

    a = {"lower": "101/3", "upper": "34"}
    b = {"lower": "12", "upper": "49/4"}
    assert compare(a, b) == (F(257, 12), F(22))


def test_altered_hour_receipt(tmp_path):
    from experiments.opf_splitting.az_certificate.overview import inspect

    setup = {"hours": ["a"]}
    path = tmp_path / "evidence"
    rows, hashes = run.hours(path, setup, False, lambda t: dict(proof={}))
    run.publish(
        path / "summary.json", dict(hours=hashes, setup=rows[0]["setup"], missing={})
    )
    assert inspect(path)["hours"] == hashes
    alt = tmp_path / "changed"
    alt.mkdir()
    for k in ("setup.json", "summary.json"):
        run.publish(alt / k, run.read(path / k))
    run.publish(alt / "hour-000.json.gz", dict(rows[0], proof={"upper": "101"}))
    with pytest.raises(ValueError, match="altered receipt"):
        inspect(alt)
