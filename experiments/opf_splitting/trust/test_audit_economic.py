"""Non-solving checks for the paired local-correction replay."""

import io
from pathlib import Path

import numpy as np
import pytest
from cvxopf import build_opf_multistep

from experiments.opf_splitting.trust import audit_economic as replay


def test_direct_network_with_tap_charging_and_shunt():
    case = dict(
        baseMVA=100,
        bus=np.array([[12, 1, 0, 0, 3, 2], [5, 1, 0, 0, 0, 0]]),
        branch=np.array([[12, 5, 0.1, 0.2, 0.02, 10, 0, 0, 2, 90, 1]]),
    )
    # Sending-side voltage 2j behind a 2j tap; series current 0.2 - 0.4j.
    power, excess, losses = replay.network(case, np.array([[2j, 0.9]]))
    expected = np.array([[32 + 31j, -18 - 36.81j]])
    np.testing.assert_allclose(power, expected)
    np.testing.assert_allclose(excess, np.abs([[20 + 39j], [-18 - 36.81j]]) - 10)
    np.testing.assert_allclose(losses, [14])


archived = pytest.mark.skipif(
    not (replay.batch.RESULTS / "econ_001").exists(), reason="Local evidence absent"
)


@archived
def test_paid_calls_and_paired_summary():
    rows = replay.report()
    assert len(rows) == 120
    for policy, counts in (
        ("proximity", [71, 39, 40, 1551]),
        ("economic", [278, 5, 5, 1758]),
        ("loss", [94, 35, 39, 1574]),
    ):
        group = [r for r in rows if r["policy"] == policy]
        assert len(group) == 40
        keys = ("calls", "pass3", "pass4", "paid_calls")
        assert [sum(r[k] for r in group) for k in keys] == counts
    failed = [r for r in rows if r["outcome"] == "solver_failure"]
    assert {r["statuses"].split("|")[-1] for r in failed} == {
        "InsufficientProgress",
        "NumericalError",
    }
    assert all(r["cost"] is None for r in rows if r["outcome"] != "passed")
    loss = [r for r in rows if r["policy"] == "loss"]
    assert max(abs(r["premium_pct"]) for r in loss) < 0.000015
    assert max(r["max_abs_delta_Pg"] for r in loss) < 0.004
    fourth = next(r for r in rows if r["policy"] == "proximity" and not r["pass3"])
    assert fourth["budget"] == 0 and fourth["paid_calls"] == 5
    prior = replay.read(replay.fourth.PREVIOUS)
    extra = replay.read(replay.batch.RESULTS / "trust_004/case30_ramp_0_fourth.json")
    assert fourth["correction_s"] == prior["wall_s"] + extra["wall_s"]
    out = io.StringIO()
    replay.audit.write(rows, out)
    assert out.getvalue() == Path(__file__).with_name("economic.csv").read_text()


@archived
@pytest.mark.parametrize("field", ["price", "omitted_mw", "objective"])
def test_bad_penalty_rejected(field):
    path = replay.batch.RESULTS / "econ_001/case30_ramp_0_loss.json"
    first, second = replay.read(path)["steps"][:2]
    if field == "objective":
        second[field] += 0.01
    else:
        second[field][0] += 0.01
    kw = replay.batch.history.fixture("case30_ramp")
    with pytest.raises(AssertionError):
        replay.economic_step(
            build_opf_multistep(**kw), kw, second, first["candidate"], "loss"
        )
