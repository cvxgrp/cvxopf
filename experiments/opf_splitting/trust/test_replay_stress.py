"""No solver calls: recheck retained attempts, recovery charges and corruption."""

import numpy as np
import pytest

from experiments.opf_splitting.trust import replay_stress as replay


def test_shared_perturbation():
    angle = dict(Vm=np.ones((3, 9)), Va_deg=np.zeros((3, 9)))
    a = replay.stressed("tree9_ramp", "mild", angle, 0)
    b = replay.stressed("tree9_valley", "strong", angle, 0)
    for key in angle:
        np.testing.assert_allclose(b[key] - angle[key], 2.5 * (a[key] - angle[key]))
    np.testing.assert_equal(a["Va_deg"][:, 0], 0)


root = replay.batch.RESULTS
local = pytest.mark.skipif(
    not (root / "restore_001").exists(), reason="Local evidence absent"
)


@local
def test_timing_outcomes():
    rows = replay.timing_report()
    assert len(rows) == 24
    for mode, calls in (("prepared", 186), ("fresh", 198), ("reuse", 192)):
        arm = [r for r in rows if r["mode"] == mode]
        assert sum(r["calls"] for r in arm) == calls
        assert sum(r["passes"] for r in arm) == 48
        for r in arm:
            assert 0 < r["min_s"] <= r["median_s"] <= r["max_s"]
            assert len(r["calls_by_round"].split("|")) == 6


@local
def test_failures_and_reset_charge():
    rows = replay.stress_report()
    assert len(rows) == 66
    for mode, n, passed, calls in (
        ("open", 24, 18, 78),
        ("expand", 24, 17, 97),
        ("blend", 6, 6, 31),
        ("elastic", 6, 2, 20),
        ("reset", 6, 6, 28),
    ):
        arm = [r for r in rows if r["mode"] == mode]
        assert len(arm) == n
        assert sum(r["outcome"] == "passed" for r in arm) == passed
        assert sum(r["calls"] for r in arm) == calls
        for r in arm:
            if r["outcome"] != "passed":
                assert "cost" not in r
            if mode != "reset":
                continue
            name, kind = r["case"], r["initial"]
            prior = replay.read(root / f"stress_001/{name}_{kind}_open.json")
            control = replay.read(root / f"box_001/{name}_0_open.json")
            assert r["wall_s"] == prior["wall_s"] + control["wall_s"]
            assert r["setup_s"] == prior["setup_s"] + control["setup_s"]
            assert r["calls"] == 1 + len(control["steps"])
            assert r["statuses"].startswith("PrimalInfeasible|")


@local
def test_reject_corrupted_elastic_evidence():
    kw = replay.batch.history.fixture("case14_ramp")
    build = replay.build_opf_multistep(**kw)
    row = replay.read(root / "restore_001/case14_ramp_strong_elastic.json")
    step = row["steps"][0]
    replay.elastic(build, kw, step, row["initial"])
    with pytest.raises(AssertionError):
        replay.elastic(
            build, kw, dict(step, objective=step["objective"] + 0.01), row["initial"]
        )
    step["optimized_residual_pu"][1][2][0] += 0.01
    with pytest.raises(AssertionError):
        replay.elastic(build, kw, step, row["initial"])
