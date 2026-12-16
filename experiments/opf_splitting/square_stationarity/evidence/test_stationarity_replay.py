"""Regression checks on saved rational witnesses, not the proposal routine."""

from copy import deepcopy

import cvxpy as cp
import pytest

from experiments.opf_splitting.square_stationarity.evidence import replay


def test_no_solver_or_recovery(monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("replay called a solver or recovery")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    monkeypatch.setattr(replay.run.recover, "coordinates", forbidden)
    monkeypatch.setattr(replay.run.recover.transfer, "bound", forbidden)
    counts, widths = replay.verify(replay.lab.read(replay.BOOK))
    for s in replay.run.SOURCES:
        assert counts[s, "boundary"] == 102
        assert all(
            0 < b <= m < o
            for b, m, o in zip(
                widths[s, "boundary"],
                widths[s, "minimal"],
                widths[s, "old"],
                strict=True,
            )
        )


@pytest.mark.parametrize(
    "bad", ["unstationary", "overclaim", "swapped", "not_boundary"]
)
def test_reject_wrong_certificate(bad):
    original, cases, arms = replay.run.inputs()
    case = cases[0]
    _, _, hours = replay.fixed.frozen(case["case"], original[case["case"]])
    b, c = hours[0].blocks[0], hours[0].controls[0]
    before = case["records"][0]
    row = deepcopy(replay.lab.read(replay.BOOK)["cases"][0]["records"]["reference"][0])
    if bad == "unstationary":
        row["boundary"]["ab"][0] = "999999999"
    elif bad == "overclaim":
        row["boundary"]["lower"] = str(c + 1)
    elif bad == "swapped":
        row["name"] = case["records"][1]["name"]
    else:
        row["boundary"] = row["minimal"]
    with pytest.raises(AssertionError):
        replay.verify_one(b, c, before, row)
