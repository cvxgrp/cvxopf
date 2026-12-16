"""Deterministic, non-solving trust-region transition tests."""

from experiments.opf_splitting.trust import feedback as fb


def test_poor_trial_and_limits():
    miss = dict(outcome="miss", max_step=0.01, agreement=dict(ratio=0.1))
    assert fb.decision("resize", miss, 0.064, 0, None) == ("shrink", 0.005)
    assert fb.decision("reject", miss, 0.064, 0, None) == ("reject", 0.005)
    assert fb.decision("reject", miss, 0.016, 0.008, None) == ("reject", 0.012)
    miss["agreement"]["ratio"] = None
    assert fb.decision("reject", miss, 0.004, 0.0039999, 0.008) == ("stop", 0.004)
    miss.update(outcome="passed")
    assert fb.decision("reject", miss, 0.064, 0, None) == ("pass", 0.064)


def test_infeasible_after_shrink():
    fail = dict(
        outcome="solver_failure",
        status="infeasible",
        native={"status": "PrimalInfeasible"},
    )
    assert fb.decision("reject", fail, 0.005, 0, 0.064) == (
        "bisect",
        (0.064 + 0.005) / 2,
    )
    assert fb.decision("resize", fail, 0.005, 0, None) == ("expand", 0.01)
    assert fb.decision("resize", fail, 0.064, 0, None) == ("stop", 0.064)
    fail.update(exception="different_failure")
    assert fb.decision("reject", fail, 0.005, 0, 0.064) == ("stop", 0.005)


def test_good_uses_realized_step():
    miss = dict(outcome="miss", max_step=0.009, agreement=dict(ratio=0.95))
    assert fb.decision("resize", miss, 0.01, 0, None) == ("grow", 0.02)
    assert fb.decision("resize", miss, 0.064, 0, None) == ("keep", 0.064)
