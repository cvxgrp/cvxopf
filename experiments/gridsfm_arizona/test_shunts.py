"""Solver-free checks of the release-specific reactive-budget arithmetic."""

from typing import Any

import pytest

from .shunts import reconstruct_reactors


def _transformer() -> dict[str, Any]:
    return {
        "per_unit": True,
        "_warm_start": {"warm_start_applied": True},
        "bus": {"7": {"va": 0.3}, "12": {"va": 0.1}},
        "branch": {
            "1": {
                "br_status": 1,
                "f_bus": 7,
                "t_bus": 12,
                "br_x": 0.2,
                "tap": 1.1,
                "b_fr": 0.3,
                "b_to": 0.2,
            }
        },
        "load": {"1": {"status": 1, "load_bus": 7, "qd": 0.02}},
        "gen": {"1": {"gen_status": 1, "gen_bus": 12, "qmin": -0.15, "qmax": 1.0}},
        "shunt": {"1": {"status": 1, "shunt_bus": 7, "bs": -0.04}},
    }


def test_reactors_use_series_x_and_existing_absorption() -> None:
    # Each bus gets half the estimated loss: (0.3 − 0.1)² / (2 × 0.2) = 0.1.
    # The generator can cover bus 12; only bus 7 needs a reactor.
    model = _transformer()
    expected = {7: pytest.approx(-(1.15 * (0.3 - 0.02 - 0.1) - 0.04))}
    assert reconstruct_reactors(model) == expected
    model["branch"]["1"]["tap"] = 0.95
    assert reconstruct_reactors(model) == expected


def test_reactor_only_replay_rejects_unexpected_deficit() -> None:
    model = _transformer()
    model["load"]["1"]["qd"] = 0.5
    with pytest.raises(ValueError, match="needs a capacitor"):
        reconstruct_reactors(model)
