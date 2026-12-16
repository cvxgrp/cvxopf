"""AC replay must not trust a solve, projection, or reported endpoint."""

from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.device_substitution.evidence import diagnose, replay


def test_direct_replay(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("solver, repair or original device bound routine invoked")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    monkeypatch.setattr(replay.transfer, "bound", forbidden)
    monkeypatch.setattr(replay.transfer, "make_feasible", forbidden)
    book = replay.lab.read(replay.BOOK)
    status, losses = replay.replay(book)
    assert status == {"optimal": 271, "optimal_inaccurate": 125}
    assert set(losses) == {"generators", "storage", "loads", "nondispatchable"}
    totals = diagnose.diagnose(book)
    assert sum(t.total() for t in totals.values()) == losses["generators"]


def test_corrupted_device_and_misassigned_record():
    case = replay.lab.read(replay.BOOK)["cases"][0]
    name = case["case"]
    _, _, hours = replay.fixed.frozen(name, replay.fixed.archive()[name])
    block = hours[0].blocks[0]
    r = case["records"][0]
    for change in (
        dict(name=case["records"][1]["name"]),
        dict(graph="wrong"),
        dict(eta=r["eta"][:-1]),
        dict(eta=[-1.0] * len(r["eta"])),
        dict(lower=str(F(r["lower"]) + 1)),
    ):
        with pytest.raises(AssertionError):
            replay.direct(block, dict(r, **change))
