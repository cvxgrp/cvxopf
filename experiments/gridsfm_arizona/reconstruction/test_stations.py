"""Screening is intentionally distinct from assigning a bus."""

from pathlib import Path
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent


def test_plant_census_and_shared_connection():
    s = pd.read_csv(HERE / "STATIONS.csv").set_index("plant_code")
    assert len(s) == s.index.nunique() == 169
    assert s.components.sum() == 402
    assert s.reference_mw.sum() == pytest.approx(34731.8)
    assert s.unresolved_mw.sum() == pytest.approx(687.1)
    assert set(s.index[s.county.ne(s.geographic_county)]) == {57318, 60467}
    assert s.direct_sales_annual_mwh.count() == 22
    assert s.direct_sales_annual_mwh.sum() == 738806
    assert s.loc[66263, "movers"] == "BA;PV"
    assert s.loc[66263, "direct_sales_annual_mwh"] == 667725
    assert (
        s.loc[s.screen.isin(["below_network", "no_modeled_voltage"]), "bus_1"]
        .isna()
        .all()
    )
    assert s.loc[8902, "km_1"] > 90


def test_registry_matches_preserve_technology():
    data = pd.read_csv(HERE / "REGISTRIES.csv")
    wind = data[data.prime_mover == "WT"]
    assert len(wind) == 9 and wind.registry_rows.sum() == 422
    assert wind.reference_mw.sum() == pytest.approx(1071.5)
    assert wind.unresolved_mw.sum() == 163
    assert data.loc[data.plant_code == 56812, "july_component_count"].item() == 0
    assert not data.duplicated(["plant_code", "prime_mover"]).any()


def test_prefer_voltage_and_preserve_alternatives():
    pytest.importorskip("geopandas")
    from .stations import candidates

    site = pd.Series(
        dict(
            latitude=33.0,
            longitude=-112.0,
            voltage_1_kv=230,
            voltage_2_kv=None,
            voltage_3_kv=None,
        )
    )
    buses = pd.DataFrame(
        dict(
            bus_i=[9, 2, 7, 4],
            site=[9, 2, 2, 4],
            lat=[33] * 4,
            lon=[-112.0, -112.001, -112.002, -112.003],
            base_kv=[69, 230, 230, 230],
            name=["A", "B", "B", "C"],
        )
    )
    result = candidates(site, buses)
    assert (result["nearest_bus"], result["bus_1"], result["bus_2"]) == (9, 2, 4)
    site.voltage_1_kv = 12
    assert candidates(site, buses)["screen"] == "below_network"
