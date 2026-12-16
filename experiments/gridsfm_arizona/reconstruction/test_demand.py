"""Independent, non-solving demand checks; raw source verification when cached."""

import csv
import json

import numpy as np
import pandas as pd
import pytest

from . import demand


def rows(key):
    with (demand.HERE / f"DEMAND_{key}.csv").open() as file:
        return list(csv.DictReader(file))


def test_hourly_mapping_keeps_exports_and_unresolved_reactive_power():
    # 1 MW at 0.95 lagging PF plus unity-PF PV; a second source has no bus.
    q = np.tan(np.arccos(0.95))
    power = np.array([[[0, q], [4, -1]], [[-1, q], [2, 0]]])
    buses, unplaced = demand.allocation_check(power, [[0.4, 0.6], [0, 0]])
    np.testing.assert_allclose(buses[0, :, 1], [0.4 * q, 0.6 * q])
    np.testing.assert_allclose(buses[1, :, 0], [-0.4, -0.6])
    np.testing.assert_array_equal(unplaced, power[:, 1:])
    for bad in [[0.5, 0], [1, 1], [1.2, -0.2], [np.nan, 1]]:
        with pytest.raises(ValueError):
            demand.allocation_check(power, [bad, [0, 0]])
    power[0, 0, 1] = np.nan
    with pytest.raises(ValueError):
        demand.allocation_check(power, [[0, 0], [0, 1]])


def test_weather_clock_rejects_shift_gap_duplicate_and_missing_values():
    index = pd.date_range("2024-01-01", periods=8784, tz="UTC", freq="h")
    frame = pd.DataFrame(dict(temperature_degF=70.0, humidity_pc=50.0), index=index)
    demand.check_hours(frame, 2024)
    for bad in [
        frame.shift(freq="h"),
        frame.iloc[:-1],
        pd.concat([frame[1:], frame[-1:]]),
        frame.shift(),
    ]:
        with pytest.raises(ValueError):
            demand.check_hours(bad, 2024)


def test_commercial_scope_and_large_customer_screen():
    report = json.loads((demand.HERE / "DEMAND.json").read_text())
    model = report["county"]
    assert len(model["constant_sectors_by_county"]) == 15
    assert model["july_weather_county_hours_2024"] == 11160
    assert all(
        x == ["agricultural", "industrial", "transportation"]
        for x in model["constant_sectors_by_county"].values()
    )
    retail = report["eia"]["2018"]["sales_mwh"]
    gap = retail["commercial"] - model["modeled_state_mwh"]["2018"]["commercial"]
    assert gap == pytest.approx(12638444.5)
    utilities = rows("SALES")
    assert {r["county"] for r in rows("TERRITORY") if r["utility"] == "12919"} == {
        "Greenlee"
    }
    morenci = [
        r for r in utilities if r["period"] == "2018-07" and r["utility"] == "12919"
    ]
    assert len(morenci) == 1 and morenci[0]["industrial_customers"] == "2"
    assert (
        float(morenci[0]["industrial_mwh"])
        > 8 * model["greenlee_industry_plus_agriculture_july_2018_mwh"]
    )


def test_sales_subtotals_are_not_additive():
    jul = [r for r in rows("SALES") if r["period"] == "2024-07"]
    assert len({r["utility"] for r in jul}) == len(jul) == 23
    assert sum(float(r["total_mwh"]) for r in jul) == pytest.approx(
        11006179.785, abs=1e-6
    )
    hosts = sum(int(r["total_mwh"]) for r in rows("HOSTS") if r["year"] == "2024")
    short = sum(int(r["total_mwh"]) for r in rows("SHORT") if r["year"] == "2024")
    assert (hosts, short) == (738806, 1469226)
    assert hosts + short == sum(
        int(r["total_mwh"])
        for r in rows("SALES")
        if r["period"] == "2024" and r["role"] == "adjustment"
    )
    aps = next(r for r in rows("PV") if r["utility"] == "803")
    assert aps["pv_basis"] == "DC" and aps["sector_data_available"] == "False"
    assert aps["pv_sold_back_residential_mwh"] == "."


def test_verified_inputs_if_cached():
    paths = json.loads((demand.HERE / "DEMAND_SOURCES.json").read_text())
    if not all((demand.ROOT / k).is_file() for k in paths):
        pytest.skip("local county and EIA caches required")
    pytest.importorskip("openpyxl")
    for name, content in demand.audit().items():
        assert content == (demand.HERE / name).read_text()
