"""Solver-free replay of paired controls and deliberately invalid witnesses."""

from collections import Counter
from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.cone_margins.evidence import replay


def test_all_certificates(monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("solver, projection or proposal check used")

    monkeypatch.setattr(cp.Problem, "solve", forbid)
    monkeypatch.setattr(replay.run.transfer, "make_feasible", forbid)
    monkeypatch.setattr(replay.run.transfer, "bound", forbid)
    book = replay.lab.read(replay.BOOK)
    widths, stats = replay.verify(book)
    assert {a: s["total"] for a, s in stats.items()} == dict.fromkeys(
        replay.run.ARMS, 102
    )
    assert [stats[a]["projected"] for a in replay.run.ARMS] == [46, 39, 59]
    assert all(len(w) == 8 for w in widths.values())


def test_invalid_correction_or_request():
    case = replay.lab.read(replay.BOOK)["cases"][0]
    _, _, hours = replay.fixed.frozen(
        case["case"], replay.fixed.archive()[case["case"]]
    )
    r = next(r for r in case["arms"]["zero"]["records"] if r["raw"])
    b, c = next(
        (b, c)
        for h in hours
        for b, c in zip(h.blocks, h.controls, strict=True)
        if b.key == r["name"]
    )
    bad = r["eta"].copy()
    bad[int(next(iter(r["raw"])))] = -1
    for alteration in (
        dict(eta=bad),
        dict(lower=str(F(r["lower"]) + 1)),
        dict(margin=1e-7),
        dict(raw={"999": 0.0}),
    ):
        with pytest.raises(AssertionError):
            replay.audit_generator(
                b, c, dict(r, **alteration), 0.0, Counter(), Counter()
            )
