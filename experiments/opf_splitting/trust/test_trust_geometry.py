"""Check that the saved radius estimates and expansion costs are reproducible."""

import json

import pytest
from cvxopf import build_opf_multistep

from experiments.opf_splitting.trust import geometry_report as replay


def test_ladder_charges_failed_attempts_not_repeated_setup():
    failed = dict(
        outcome="solver_failure",
        status="infeasible",
        native=dict(status="PrimalInfeasible"),
    )
    solved = dict(outcome="passed", native=dict(status="Solved"), audit=dict(cost=12))
    rows = [dict(steps=[s], setup_s=1, wall_s=3) for s in [failed, failed, solved]]
    stats = replay.ladder(rows, 10)
    assert stats["calls"] == 3
    assert stats["statuses"] == "PrimalInfeasible|PrimalInfeasible|Solved"
    assert stats["correction_s"] == 7
    assert replay.ladder(rows[::-1], 10)["calls"] == 1


archived = pytest.mark.skipif(
    not (replay.batch.RESULTS / "radius_001").exists(), reason="Local evidence absent"
)


@archived
def test_geometry_and_charges():
    rows = replay.report()
    assert len(rows) == 32
    for arm, passes, calls in [
        ("wide16", 29, 42),
        ("wide32", 29, 42),
        ("wide64", 32, 48),
        ("ladder", 32, 54),
    ]:
        assert sum(r[f"{arm}_outcome"] == "passed" for r in rows) == passes
        assert sum(r[f"{arm}_calls"] for r in rows) == calls
    for r in rows:
        expanded = r["case"] == "case30_ramp" and r["budget"] < 100
        assert bool(r["scaled_lower_pu"] > 0.032) == expanded
        assert r["ladder_cost"] == r["wide64_cost" if expanded else "wide16_cost"]
        if expanded:
            assert r["ladder_calls"] == 5
            assert r["ladder_correction_s"] > r["wide64_correction_s"]


@archived
def test_reject_changed_multiplier_and_wrong_tangent():
    kw = replay.history.fixture("case30_ramp")
    build = build_opf_multistep(**kw)
    seed = json.loads((replay.history.SOURCE / "case30_ramp_10.json").read_text())
    origin = seed["best"]["audit"]["candidate"]
    path = replay.batch.RESULTS / "radius_001/case30_ramp_10_minimum.json"
    for field in ("z", "real"):
        row = json.loads(path.read_text())
        values = row["steps"][0][field]
        if field == "z":
            values[0] += 1
        else:
            values[0][0] += 1
        with pytest.raises((ValueError, AssertionError)):
            replay.minimum(build, origin, row)
