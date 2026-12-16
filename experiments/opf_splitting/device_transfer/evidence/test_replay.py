"""Independent arithmetic replay must not fit multipliers, repair or solve."""

from fractions import Fraction as F
import cvxpy as cp
import pytest
from experiments.opf_splitting.device_transfer.evidence import replay


def test_archived_bounds(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("solver or multiplier repair invoked")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    monkeypatch.setattr(replay.transfer, "make_feasible", forbidden)
    monkeypatch.setattr(replay.transfer, "bound", forbidden)
    book = replay.lab.read(replay.BOOK)
    for a, record in zip(replay.fixtures.CASES, book["records"], strict=True):
        replay.direct_check(a, record)


def test_overclaim_and_corruption():
    a = replay.fixtures.CASES[-1]
    r = replay.lab.read(replay.BOOK)["records"][-1]
    # Still below the optimum, but the stored witness cannot justify removing
    # even this small part of the stationarity charge.
    better = F(r["lower"]) + F(1, 10**7)
    assert better < F(r["reference"])
    for change in (
        dict(lower=str(better)),
        dict(graph="other"),
        dict(inputs="other"),
        dict(eta=r["eta"][:-1]),
        dict(eta=[0] * len(r["eta"])),
    ):
        with pytest.raises(AssertionError):
            replay.direct_check(a, dict(r, **change))
