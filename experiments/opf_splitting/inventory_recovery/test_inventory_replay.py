"""Direct recovery-free replay and semantic corruption controls."""

from copy import deepcopy
from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.inventory_recovery import contact, run, separator
from experiments.opf_splitting.inventory_recovery.evidence import replay


def test_replay(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError(
            "replay may not optimize, refit or use the original bound evaluator"
        )

    for mod, attr in [
        (cp.Problem, "solve"),
        (separator, "recover"),
        (separator, "search"),
        (separator.canonical, "recover"),
        (run.transfer, "bound"),
        (contact, "proposal"),
        (contact, "evaluate"),
        (contact, "hourly"),
    ]:
        monkeypatch.setattr(mod, attr, forbidden)
    book = run.lab.read(replay.BOOK)
    out = replay.verify(book)
    assert len(out) == 8
    assert all(s["min_gain"] > 0 and s["raw_gain"] > 0 for s in out)
    assert max(s["gap"] for s in out) < F(135, 10**34)
    assert (
        sorted(s["ac_gain"] * run.fixed.GRID for s in out)
        == [-1] * 4 + [0] * 2 + [1] * 2
    )
    book["cases"][1]["result"]["seed"] -= 1
    with pytest.raises(AssertionError):
        replay.receipts(book)


@pytest.fixture(scope="module")
def frozen():
    archive, cases = run.inputs()
    i = run.fixed.CASES.index("case14_ramp")
    data = run.lab.read(replay.BOOK)["cases"][i]["result"]
    return i, cases[i], data, archive[cases[i]["case"]]


@pytest.mark.parametrize(
    "defect", ["inventory", "dual", "lower", "q", "state", "terms", "terminal"]
)
def test_corrupt(frozen, defect):
    i, case, result, original = frozen
    changed = deepcopy(result)
    a = changed["arms"]["permuted"]
    b = a["battery"]
    if defect == "inventory":
        b["price"] = "0"
    elif defect == "dual":
        a["eta"][0] = str(F(a["eta"][0]) + 1)
    elif defect == "lower":
        a["lower"] = str(F(a["lower"]) + F(1, 10**10))
    elif defect == "q":
        b["point"]["q"][1] = "11"
    elif defect == "state":
        b["states"][1] = "12"
    elif defect == "terms":
        b["terms"][0] = str(F(b["terms"][0]) + 1)
        b["terms"][1] = str(F(b["terms"][1]) - 1)
    else:
        b["states"][-1] = "19"
    with pytest.raises(AssertionError):
        replay.verify_case(i, case, changed, original)
