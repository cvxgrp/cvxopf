"""Screen Arizona plant locations against the independent network. No final bus assignments."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Geod

from . import fleet, geography

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "results"
OUT = ROOT / "reconstruction"
WIND_SHA = "aac6f7490aace63ee45aada1a5776aa1046d4f74c3fcd6fbea7d7223c0fef43b"
PV_SHA = "9e79c317323ed2e27a9fd265c2a48c240f259e5ebd587e82b1f526eb76a7ee8a"
GEOD = Geod(ellps="WGS84")


def verify(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"changed {path.name}")
    return data


def plant_locations(counties, sites):
    """Also look for out-of-state reporting codes with points in Arizona."""
    book = fleet.workbook("2___Plant_Y2024.xlsx")
    rows = book["Plant"].iter_rows(min_row=2, values_only=True)
    frame = pd.DataFrame(rows, columns=next(rows))
    book.close()
    for col in ["Latitude", "Longitude"]:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    nearby = frame.loc[
        frame.Latitude.between(31, 37.1) & frame.Longitude.between(-115, -109)
    ].copy()
    points = gpd.GeoDataFrame(
        nearby, geometry=gpd.points_from_xy(nearby.Longitude, nearby.Latitude), crs=4326
    )
    hits = points.to_crs(counties.crs).sjoin(
        counties.loc[counties.STATE == "AZ"], predicate="within"
    )
    other = hits[hits.State != "AZ"]
    az = hits[hits.State == "AZ"].set_index("Plant Code")
    if not az.index.is_unique or not sites.index.isin(az.index).all():
        raise ValueError("missing or ambiguous geographic Arizona plant")
    return az.loc[sites.index, "COUNTYNAME"], other[
        ["Plant Code", "Plant Name", "State", "County", "COUNTYNAME"]
    ]


def resource_check(units):
    """Match by plant ID and technology, not capacity or proximity."""
    solar = pd.DataFrame(
        json.loads(verify(ROOT / "solar_inputs/az_projects.json", PV_SHA))["response"]
    )
    wind = pd.DataFrame(json.loads(verify(OUT / "az_turbines.json", WIND_SHA)))
    if (
        not solar.case_id.is_unique
        or not solar.eia_id.is_unique
        or not wind.case_id.is_unique
        or not wind.t_state.eq("AZ").all()
        or not solar.p_state.eq("AZ").all()
    ):
        raise ValueError("registry identity")
    records = []
    for mover, registry in [("WT", wind), ("PV", solar)]:
        sub = units[units.prime_mover == mover]
        for code in sorted(
            set(registry.eia_id.dropna().astype(int)) | set(sub.plant_code)
        ):
            rows = sub[sub.plant_code == code]
            reg = registry[registry.eia_id == code]
            is_wind = mover == "WT"
            name = reg.p_name.iloc[0] if len(reg) else ""
            reported = (
                reg.t_cap.sum(min_count=len(reg) or 1) / 1000
                if is_wind
                else reg.p_cap_ac.sum(min_count=1)
            )
            dist = None
            if len(rows) and len(reg):
                e = rows.iloc[0]
                dist = (
                    GEOD.inv(
                        e.longitude, e.latitude, reg.xlong.mean(), reg.ylat.mean()
                    )[2]
                    / 1000
                )
            records.append(
                dict(
                    plant_code=code,
                    prime_mover=mover,
                    registry_name=name,
                    registry_rows=len(reg),
                    registry_mw=reported,
                    registry_dc_mw=None if is_wind else reg.p_cap_dc.sum(min_count=1),
                    july_component_count=len(rows),
                    reference_mw=rows.loc[
                        rows.july_scope == "operating", "nameplate_mw"
                    ].sum(min_count=1),
                    unresolved_mw=rows.loc[
                        rows.july_scope == "unresolved", "nameplate_mw"
                    ].sum(min_count=1),
                    registry_center_offset_km=dist,
                )
            )
    unknown = wind[wind.eia_id.isna()]
    return pd.DataFrame(records), unknown[
        ["case_id", "p_name", "p_year", "t_cap", "ylat", "xlong"]
    ]


def candidates(site, buses):
    """First two distinct voltage-compatible stations, retaining the unfiltered nearest."""
    levels = {
        site[f"voltage_{i}_kv"]
        for i in range(1, 4)
        if pd.notna(site[f"voltage_{i}_kv"])
    }
    _, _, meters = GEOD.inv(
        np.full(len(buses), site.longitude),
        np.full(len(buses), site.latitude),
        buses.lon.to_numpy(),
        buses.lat.to_numpy(),
    )
    ranked = buses.assign(km=meters / 1000).sort_values(["km", "bus_i"])
    possible = ranked[ranked.base_kv.isin(levels)].drop_duplicates("site")
    nearest = ranked.iloc[0]
    screen = "missing_voltage" if not levels else "no_modeled_voltage"
    if len(possible):
        screen = (
            "near"
            if possible.km.iloc[0] <= 1
            else "local"
            if possible.km.iloc[0] <= 15
            else "distant"
        )
    elif levels and max(levels) < buses.base_kv.min():
        screen = "below_network"
    row = dict(
        voltages_kv=";".join(f"{k:g}" for k in sorted(levels)),
        nearest_bus=int(nearest.bus_i),
        nearest_km=nearest.km,
        screen=screen,
    )
    for pos, (_, point) in enumerate(possible.head(2).iterrows(), 1):
        row.update(
            {
                f"bus_{pos}": int(point.bus_i),
                f"station_{pos}": point["name"],
                f"km_{pos}": point.km,
            }
        )
    return row


def build(shp):
    pins = json.loads((HERE / "FLEET.json").read_text())["csv_sha256"]
    path = OUT / "fleet/components.csv"
    verify(path, pins[path.name])
    components = pd.read_csv(path, dtype={"generator_id": str})
    units = components.loc[components.july_scope != "excluded"]
    grid = geography.read_network(OUT / "network.json")
    buses = geography.inventory(grid)[0].reset_index()
    sites = units.drop_duplicates("plant_code").set_index("plant_code").sort_index()
    geo_county, other = plant_locations(geography.load_counties(shp), sites)
    hosts = HERE / "DEMAND_HOSTS.csv"
    verify(hosts, "316428e1b22bf4be30f6365855aab2114cc9f228ae4c3cad59aca2e1f4906bf6")
    customers = pd.read_csv(hosts)
    direct = customers[customers.year == 2024].groupby("facility").total_mwh.sum()
    rows = []
    for code, site in sites.iterrows():
        rows_here = units[units.plant_code == code]
        ref = rows_here[rows_here.july_scope == "operating"]
        unsure = rows_here[rows_here.july_scope == "unresolved"]
        rows.append(
            dict(
                plant_code=code,
                name=site.plant_name,
                county=site.county,
                geographic_county=geo_county.loc[code],
                latitude=site.latitude,
                longitude=site.longitude,
                movers=";".join(sorted(set(rows_here.prime_mover))),
                components=len(rows_here),
                reference_mw=ref.nameplate_mw.sum(min_count=1),
                unresolved_mw=unsure.nameplate_mw.sum(min_count=1),
                direct_sales_annual_mwh=direct.get(code),
                **candidates(site, buses),
            )
        )
    stations = pd.DataFrame(rows)
    if len(units) != stations.components.sum() or not np.isclose(
        units.nameplate_mw.sum(),
        stations.reference_mw.sum() + stations.unresolved_mw.sum(),
    ):
        raise ValueError("component accounting")
    for k in ["bus_1", "bus_2", "direct_sales_annual_mwh"]:
        stations[k] = stations[k].astype("Int64")
    registry, wind = resource_check(units)
    return {
        "STATIONS": stations,
        "REGISTRIES": registry,
        "BORDER_PLANTS": other,
        "UNKEYED_WIND": wind,
    }


def encode(table):
    return table.to_csv(index=False, float_format="%.6f").encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shp", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    tables = build(args.shp)
    for key, data in tables.items():
        body = encode(data)
        if (
            args.verify
            and key in ("STATIONS", "REGISTRIES")
            and body != (HERE / f"{key}.csv").read_bytes()
        ):
            raise ValueError(f"changed {key}")
        (OUT / f"{key}.csv").write_bytes(body)
        print(key, len(data), sha256(body).hexdigest())
    print(
        tables["STATIONS"]
        .groupby("screen")
        .agg(
            sites=("plant_code", "size"),
            reference_mw=("reference_mw", "sum"),
            unresolved_mw=("unresolved_mw", "sum"),
        )
    )
    print(tables["BORDER_PLANTS"].to_string(index=False))
