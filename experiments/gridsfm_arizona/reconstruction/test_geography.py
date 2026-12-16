"""Offline geography checks; no legacy device assignments or solver."""

import pandas as pd
import pytest

from . import geography as geo


def test_map_rejects_changed_network_before_plotting(tmp_path):
    path = tmp_path / "network.json"
    path.write_text('{"bus": {}, "branch": {}}')
    with pytest.raises(ValueError, match="changed network"):
        geo.read_network(path)


def test_site_is_not_a_coordinate_name_or_electrical_island():
    buses = {
        str(i): dict(bus_i=i, name="Same", base_kv=kv, lat=33, lon=-112)
        for i, kv in [(8, 69), (3, 230), (22, 115), (41, 69)]
    }
    lines = {
        str(k): dict(
            f_bus=f,
            t_bus=t,
            circuit_key=key,
            transformer=True,
            length_km=length,
            br_status=status,
        )
        for k, (f, t, key, length, status) in enumerate(
            [
                (3, 8, "XFMR_1", 0, 1),
                (3, 22, "span", 5, 1),
                (3, 22, "parallel", 5, 1),
                (22, 41, "XFMR_2", 0, 0),
            ]
        )
    }
    table, spans = geo.inventory(dict(bus=buses, branch=lines))
    assert table.site.to_dict() == {3: 3, 8: 3, 22: 22, 41: 41}
    assert table.component.to_dict() == {3: 3, 8: 3, 22: 3, 41: 41}
    assert spans.circuit_key.tolist() == ["span", "parallel"]


def test_geographic_coverage_and_proximity():
    table = pd.read_csv(
        geo.HERE / "GEOGRAPHY.csv", index_col="bus_i", dtype={"FIPS": str}
    )
    assert len(table) == table.index.nunique() == 730
    assert len(table.drop_duplicates(["lat", "lon"])) == 724
    assert table.component.unique().tolist() == [1]
    assert table.site.nunique() == 604
    assert table.groupby("site").FIPS.nunique().eq(1).all()
    assert table.FIPS.nunique() == 15 and table.FIPS.str.startswith("04").all()
    assert table[table.COUNTYNAME == "La Paz"].index.tolist() == [125]
    assert table[table.COUNTYNAME == "Santa Cruz"].index.tolist() == [90, 690]
    assert table[table.km_MX <= 10].index.tolist() == [
        171,
        172,
        563,
        567,
        568,
        619,
        690,
        730,
        742,
        807,
    ]
    matched = pd.read_csv(geo.HERE / "BORDER.csv").dropna(subset=["az_bus"])
    assert len(matched) == 28
    assert (
        sum(
            table.loc[row.az_bus, f"km_{row.neighbor}"] <= 10
            for row in matched.itertuples()
        )
        == 8
    )
    assert table.km_NM.min() > 10 and (matched.neighbor == "NM").sum() == 13


def test_boundary_and_ambiguous_county_rejected():
    gpd = pytest.importorskip("geopandas")
    from shapely import box

    counties = gpd.GeoDataFrame(
        {"STATE": ["AZ", "AZ"], "FIPS": ["04001", "04003"]},
        geometry=[box(-113, 32, -112, 33), box(-112.5, 32, -111, 33)],
        crs=4326,
    )
    for lon in (-113, -112.25, -110):
        with pytest.raises(ValueError, match="exactly one interior"):
            geo.locate(pd.DataFrame({"lon": [lon], "lat": [32.5]}), counties)
