"""Negative controls and regression on the portable battery duals."""

from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.storage_stationarity.evidence import replay


def test_independent(monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("replay used recovery, two-charge bound routine or solver")

    for target, key in (
        (cp.Problem, "solve"),
        (replay.run.recover, "proposal"),
        (replay.run.recover, "balance"),
        (replay.run.recover.transfer, "bound"),
    ):
        monkeypatch.setattr(target, key, forbidden)
    gains, errors, widths = replay.verify(replay.lab.read(replay.BOOK))
    assert all(gains[m] == 24 for m in replay.MODES[1:])
    assert 0 < errors["joint"] < F(469, 10**17)
    equal = 0
    for s in replay.run.SOURCES:
        for old, disk, stationary, inv, joint in zip(
            *(widths[s, m] for m in replay.MODES), strict=True
        ):
            assert old > disk >= stationary > inv > joint > 0
            equal += int(disk == stationary)
    assert equal == 11


@pytest.mark.parametrize(
    "bad", ["price", "state", "tail", "aging", "fee", "identity", "wrong_rule"]
)
def test_corrupt(bad):
    # The third hour is the sole nonzero conversion charge.
    archive, books, *_ = replay.run.inputs()
    name = "case30_ramp"
    h = replay.fixed.frozen(name, archive[name])[2][2]
    b = next(b for b in h.blocks if b.family == "storage")
    case = next(c for c in books if c["case"] == name)
    prior = next(r for r in case["records"] if r["name"] == b.key)
    disk = replay.lab.read(replay.BOOK)
    row = next(c for c in disk["cases"] if c["case"] == name)["records"][2]
    if bad == "fee":
        fee = F(b.unit.apparent_power_rating) * abs(
            b.p - b.gamma - F(float(b.p - b.gamma))
        )
        assert fee > 0
        row["joint"]["lower"] = str(F(row["joint"]["lower"]) + fee)
    elif bad == "identity":
        row["name"] = "1/storage"
    elif bad == "wrong_rule":
        row["joint"] = row["inventory"]
    else:
        eta = row["joint"]["eta"]
        i = {"price": 2, "state": 1, "tail": 15, "aging": 7}[bad]
        eta[i] = str(F(eta[i]) + F(1, 10**25))
    with pytest.raises(AssertionError):
        replay.verify_one(b, prior, row)
