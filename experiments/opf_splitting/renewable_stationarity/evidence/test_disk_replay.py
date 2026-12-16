"""Regression checks independent of the dual recovery and charge routine."""

from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.renewable_stationarity.evidence import replay


def test_solver_free_replay(monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("unexpected recovery, charge routine or solve")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    monkeypatch.setattr(replay.run.recover, "stationary", forbidden)
    monkeypatch.setattr(replay.run.recover.transfer, "bound", forbidden)
    counts, widths = replay.verify(replay.lab.read(replay.BOOK))
    assert counts["minimal", "gain"] == 33 and counts["minimal", "tie"] == 15
    assert counts["balanced", "gain"] == counts["boundary", "gain"] == 48
    for s in replay.run.gen.SOURCES:
        assert all(
            0 < a < b < m < o
            for o, m, b, a in zip(*(widths[s, k] for k in replay.MODES), strict=True)
        )


@pytest.mark.parametrize(
    "bad", ["P", "Q", "lambda", "interior", "overclaim", "identity", "wrong_price"]
)
def test_wrong_disk(bad):
    original, cases, _, _ = replay.run.inputs()
    case = cases[0]
    h = replay.fixed.frozen(case["case"], original[case["case"]])[2][0]
    j = next(i for i, b in enumerate(h.blocks) if b.family == "nondispatchable")
    row = replay.lab.read(replay.BOOK)["cases"][0]["records"][0]
    if bad in ("P", "Q", "lambda"):
        i = {"P": 1, "Q": 3, "lambda": 0}[bad]
        dual = row["boundary"]["dual"]
        dual[i] = str(F(dual[i]) + F(1, 10**30))
    elif bad == "interior":
        row["boundary"] = row["minimal"]
    elif bad == "overclaim":
        row["balanced"]["lower"] = str(h.controls[j] + 1)
    elif bad == "wrong_price":
        row["balanced"] = row["boundary"]
    else:
        row["name"] = "another device"
    with pytest.raises(AssertionError):
        replay.verify_one(h.blocks[j], h.controls[j], case["records"][j], row)
