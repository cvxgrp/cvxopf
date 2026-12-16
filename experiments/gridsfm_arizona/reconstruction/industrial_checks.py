"""Offline industrial evidence checks. No load allocation or hourly estimates.

See INDUSTRIAL.md for the source tables and interpretation. Print the mine
inventory to stdout; diagnostics go to stderr. Never overwrite inputs.
"""

import argparse
from calendar import monthrange
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Geod

from . import demand, geography, sector_checks

MSHA = {
    "Mines.zip": "1d6ca96e7539151d8d154c65f9ed2cb02b701931b375bedcfda7609613108857",
    "MinesProdQuarterly.zip": "97a42cf0db084f686e9ac6655f2c2f418fa38878baa5f7f80f267682574c7cb1",
}


def report(*items):
    print(*items, file=sys.stderr)


def mine_activity():
    """Count operator hours across all reported subunits, before filtering SIC."""
    for name, digest in MSHA.items():
        if sha256((demand.CACHE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"changed MSHA snapshot: {name}")
    fmt = dict(sep="|", dtype=str, encoding="latin-1")
    chunks = pd.read_csv(
        demand.CACHE / "MinesProdQuarterly.zip",
        usecols="MINE_ID STATE CAL_YR CAL_QTR HOURS_WORKED".split(),
        chunksize=150000,
        **fmt,
    )
    rows = pd.concat(
        c.loc[(c.STATE == "AZ") & (c.CAL_YR == "2024") & (c.CAL_QTR == "3")]
        for c in chunks
    )
    rows["hours"] = rows.HOURS_WORKED.astype(int)
    hours = rows.groupby("MINE_ID").hours.sum()
    mines = pd.read_csv(
        demand.CACHE / "Mines.zip",
        usecols="MINE_ID CURRENT_MINE_NAME STATE FIPS_CNTY_NM PRIMARY_SIC_CD_1 SECONDARY_SIC_CD_1 LATITUDE LONGITUDE".split(),
        **fmt,
    )
    az = mines.loc[mines.STATE == "AZ"].set_index("MINE_ID").loc[hours.index].copy()
    az["CURRENT_MINE_NAME"] = az.CURRENT_MINE_NAME.str.strip()
    az["hours"] = hours
    az = az.sort_values("hours", ascending=False, kind="stable")
    codes = az[["PRIMARY_SIC_CD_1", "SECONDARY_SIC_CD_1"]]
    copper = codes.eq("1021").any(axis=1) & (az.hours > 0)
    report(
        "AZ subunits, IDs, copper IDs reporting work:",
        len(rows),
        len(hours),
        copper.sum(),
    )
    report("Top seven (all commodities):", az.index[:7].tolist())
    return az.loc[copper | (codes.eq("3241").any(axis=1) & (az.hours >= 30000))]


def screen_sites(mines, counties, network):
    """Two different provisional sites per registry point; NOT delivery buses."""
    lon = mines.LONGITUDE.astype(float)
    lat = mines.LATITUDE.astype(float)
    points = gpd.GeoDataFrame(
        mines.drop(columns="STATE"), geometry=gpd.points_from_xy(lon, lat), crs=4326
    ).to_crs(counties.crs)
    joined = points.sjoin(counties, how="left", predicate="within")
    if not joined.index.is_unique or not joined.STATE.eq("AZ").all():
        raise ValueError("review registry coordinates against Arizona counties")
    out = joined[[*mines.columns.drop("STATE"), "COUNTYNAME"]].copy()
    buses, _ = geography.inventory(network)
    geod = Geod(ellps="WGS84")
    # Independent location check: ADEQ Silver Bell permit, p. 1.
    _, _, offset = geod.inv(
        lon["0200134"],
        lat["0200134"],
        -(111 + 27 / 60 + 43 / 3600),
        32 + 22 / 60 + 56 / 3600,
    )
    report("Silver Bell registry vs permit km:", offset / 1000)
    links = {
        frozenset((e["f_bus"], e["t_bus"]))
        for e in network["branch"].values()
        if e["br_status"] == 1
    }
    for path in [
        (369, 522, 812, 817, 816),
        (202, 288, 289, 751),
        (202, 290, 291, 367, 370),
    ]:
        if not all(frozenset(edge) in links for edge in pairwise(path)):
            raise ValueError(f"check candidate network path {path}")
        report(
            "GridSFM path, nominal kV:", path, buses.loc[list(path), "base_kv"].tolist()
        )
    for code in out.index:
        _, _, metres = geod.inv(
            np.full(len(buses), lon[code]),
            np.full(len(buses), lat[code]),
            buses.lon.to_numpy(),
            buses.lat.to_numpy(),
        )
        near = (
            buses.assign(km=metres / 1000)
            .sort_values("km", kind="stable")
            .drop_duplicates("site")
        )
        for rank, (bus, row) in enumerate(near.head(2).iterrows(), 1):
            for field, value in (
                ("site", row.site),
                ("bus", bus),
                ("kV", row.base_kv),
                ("km", round(row.km, 2)),
            ):
                out.at[code, f"{field}_{rank}"] = value
    return out.convert_dtypes()


def electricity():
    """Cross-check annual operator figures, utility sales and county proxies."""
    demand.verify_sources()
    source = demand.CACHE / "County_industry_energy_use.gz"
    if sha256(source.read_bytes()).hexdigest() != sector_checks.SOURCES[source.name]:
        raise ValueError("changed county industry inventory")
    energy = pd.read_csv(source, low_memory=False)
    ore = energy.loc[(energy.fipstate == 4) & (energy.naics == 212234)]
    proxy = ore.set_index("fips_matching").Net_electricity * 293.1
    report("212234 source GWh by county:", proxy.to_dict())
    report(
        "Source GWh, equivalent in 8760 h:", proxy.sum(), proxy.sum() * 365 / 365.2425
    )
    flagged = ore.loc[ore.subsector != 21, ["fips_matching", "subsector"]]
    report(
        "Unexpected subsectors:",
        flagged.to_dict("records"),
        "GWh:",
        proxy.loc[flagged.fips_matching].sum(),
    )
    sales = pd.read_csv(demand.HERE / "DEMAND_SALES.csv", na_values=".")
    mw = sales.loc[sales.utility == 12919].set_index("period")
    if not mw.index.is_unique or not mw.industrial_customers.eq(2).all():
        raise ValueError("review MW&E account boundaries")
    # FCX indirect TJ (not fuel); Capstone grid GJ. See INDUSTRIAL.md.
    pair_tj = {2018: (8608, 775), 2024: (8178, 1551)}
    report(
        "2018 pair plus Bagdad and Sierrita GWh:",
        (sum(pair_tj[2018]) + 2072 + 2067) / 3.6,
    )
    for year, (morenci, safford) in pair_tj.items():
        total = (morenci + safford) * 1000 / 3.6
        billed = mw.at[str(year), "industrial_mwh"]
        report(year, "pair MWh, EIA MWh, difference:", total, billed, total - billed)
        if abs(total - billed) > 1000 / 3.6 + 0.5:
            raise ValueError(
                "outside joint rounding of two TJ values and one MWh total"
            )
    morenci, safford = pair_tj[2024]
    sites = (
        pd.Series(
            {
                "Morenci": morenci * 1000,
                "Safford": safford * 1000,
                "Bagdad": 2115000,
                "Sierrita": 2424000,
                "Miami smelter and rod": 1902000,
                "Pinto Valley": 1189628,
            }
        )
        / 3.6
    )
    report("2024 MWh, annual mean MW:", pd.concat([sites, sites / 8784], axis=1))
    report("Total:", sites.sum(), sites.sum() / 8784)
    rows = [
        r
        for r in demand.sheet(demand.CACHE / demand.MONTHLY[2024])
        if r[0] == 2024 and r[2] == 12919 and r[4] == "AZ"
    ]
    if sorted(r[1] for r in rows) != list(range(1, 13)):
        raise ValueError("expected 12 months for utility 12919")
    months = {r[1]: r[14] / (24 * monthrange(2024, r[1])[1]) for r in rows}
    report("2024 monthly mean MW:", months)
    np.testing.assert_allclose(
        months[7] * 744, mw.at["2024-07", "industrial_mwh"], atol=1e-6, rtol=0
    )
    pair = sites.loc[["Morenci", "Safford"]]
    report(
        "July pair MW split IF annual shares:",
        months[7] * pair / pair.sum(),
    )
    for county in ("Greenlee", "Graham"):
        load = pd.read_csv(
            demand.ROOT / "county_inputs" / demand.files(county)[0],
            index_col="timestamp",
            parse_dates=["timestamp"],
        )
        demand.check_hours(load, 2018)
        industry = load.elec_industrial_MW
        archive = industry + load.elec_agricultural_MW
        report(
            county,
            "2018 archived MWh (industry alone, with extra agriculture; July combined):",
            industry.sum(),
            archive.sum(),
            archive.tz_convert("America/Phoenix").loc["2018-07"].sum(),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shp", type=Path)
    args = parser.parse_args()
    electricity()
    network = geography.read_network(geography.RESULTS / "network.json")
    counties = geography.load_counties(args.shp)
    screen_sites(mine_activity(), counties, network).to_csv(sys.stdout)


if __name__ == "__main__":
    main()
