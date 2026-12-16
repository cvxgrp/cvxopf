"""Solver-free checks of the 11 combined-cycle blocks."""

from copy import deepcopy
import json

import pytest

from .generator_sources import summer


def test_component_coverage_and_ratings():
    # Independently summed block MW from EIA-860, not component derating.
    totals = {
        6: (713, 580),
        7: (559.8, 437),
        8: (691.6, 620),
        9: (425.7, 359.7),
        10: (619, 570),
        11: (655, 570),
        12: (646.1, 617),
        15: (569.6, 472),
        16: (708, 487),
        19: (622.1, 616),
        42: (292, 254),
    }
    rows = json.loads(summer.BLOCKS.read_bytes())["rows"]
    assert len(rows) == 31
    for key, expected in totals.items():
        parts = [r for r in rows if r[0] == key]
        assert [sum(r[i] for r in parts) for i in (6, 7)] == pytest.approx(expected)


def test_one_block():
    gen = dict(
        prime_mover="CT", eia_plant_id="147", eia_generator_id="KY7", pmax=1.7, pmin=0
    )
    model = {"baseMVA": 100, "gen": {"42": gen}}
    rows = [r for r in json.loads(summer.BLOCKS.read_bytes())["rows"] if r[0] == 42]
    assert summer.derive(model, rows)["42"] == pytest.approx(170 * 254 / 292)
    for bad in (rows[:1], rows * 2, [rows[0], [42, "147", "other", *rows[1][3:]]]):
        with pytest.raises(ValueError):
            summer.derive(model, bad)


def test_only_real_power_ceilings_change():
    from . import inputs, snapshots

    if not (summer.BLOCKS.parents[1] / "results" / "inputs" / inputs.MODEL).exists():
        pytest.skip("requires the retained 16h model")
    source = snapshots.load_model("16h")
    original = deepcopy(source)
    candidate = deepcopy(summer.apply(source))
    assert source == original
    keys = {"6", "7", "8", "9", "10", "11", "12", "15", "16", "19", "42"}
    assert sum(candidate["gen"][k]["pmax"] * 100 for k in keys) == pytest.approx(
        2502.792, abs=0.001
    )
    for k in keys:
        assert (
            source["gen"][k]["pmin"]
            < candidate["gen"][k]["pmax"]
            < source["gen"][k]["pmax"]
        )
        candidate["gen"][k]["pmax"] = source["gen"][k]["pmax"]
    assert candidate == original
