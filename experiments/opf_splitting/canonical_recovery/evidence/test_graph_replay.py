"""Replay cannot propose, optimize, or rely on the emitted bound routine."""

from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.canonical_recovery.evidence import replay


def test_saved_proof(monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("unexpected optimization or automatic recovery during verification")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    monkeypatch.setattr(replay.run.canonical, "recover", forbidden)
    monkeypatch.setattr(replay.run.compare.transfer, "bound", forbidden)
    coverage, counts, errors, widths = replay.verify(replay.lab.read(replay.BOOK))
    assert coverage == dict(generators=102, storage=24, nondispatchable=48, loads=222)
    assert counts["same"] == 396
    for s in replay.run.storage.run.SOURCES:
        assert counts[s, "gain"] == 385 and counts[s, "tie"] == 11
        assert all(a < b for a, b in zip(widths["canonical"], widths[s], strict=True))
    for m in replay.ARMS:
        assert sum(errors[m, k] for k in coverage) < F(5059, 10**13)
    assert widths["canonical"] == widths["permuted"]


@pytest.mark.parametrize(
    "bad", ["price", "tail", "charge", "bound", "identity", "offset"]
)
def test_reject_bad_witness(bad):
    archive, cases, *_ = replay.run.inputs()
    name = "case14_ramp"
    case = next(c for c in cases if c["case"] == name)
    result = next(c for c in replay.lab.read(replay.BOOK)["cases"] if c["case"] == name)
    h = replay.fixed.frozen(name, archive[name])[2][0]
    j = next(i for i, b in enumerate(h.blocks) if b.leaf)
    row = result["records"][j]
    if bad == "identity":
        row["graph"] = "another graph"
    elif bad == "offset":
        row["offset"] = "0"
    elif bad in ("tail", "price"):
        i = -1 if bad == "tail" else 0
        y = row["permuted"]["eta"]
        y[i] = str(F(y[i]) + F(1, 10**30))
    elif bad == "bound":
        row["canonical"]["lower"] = str(h.controls[j] + 1)
    else:
        assert F(row["conversion"]) > 0
        row["conversion"] = "0"
    with pytest.raises(AssertionError):
        replay.verify_one(h.blocks[j], h.controls[j], case["records"][j], row)
