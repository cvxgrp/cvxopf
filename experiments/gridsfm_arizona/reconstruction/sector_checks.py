"""Trace the archived AZ training inputs back to public inventories, offline.

See SECTOR_CHECKS.md for sources and invocation. Prints diagnostics only;
does not load an estimator, modify the archive or propose corrected profiles.
"""

from calendar import monthrange
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import demand

CACHE = demand.CACHE
SOURCES = {
    "west2019.xlsb": "ee0dc49c925849dd05b6fe08eff320cfcb83a1827e04343c2e0159df1e1c66bb",
    "comstock_amy2018_metadata.parquet": "15f3109cf69d524790c72eaaaa38899292023489c7c9bd0da6ec3aad3777efba",
    "County_industry_energy_use.gz": "56f77c9bf763f2fd290236dcaf8b6b9453950ec1042d46657691b9c52246636a",
    "agriculture_EndUse.gz": "afe920a6e6bee58f03c946b3e319a082a1ccd702a3abb7b6fcc9ebad47220dec",
    "cbp14co.zip": "e4a360acc0e63b7b5849fa6a983addfd21d8294d454d28f87889975bcfcc5f3b",
    "f8612014.zip": "7b53e6f1ef401c71fd99d4351b3d8529636efbea7fab93b61dc1fff7b4c065bd",
}
MW_PER_TBTU = 293100 / (365.2425 * 24)  # reproduce the source conversion


def commercial():
    """Check both annual total electricity and the sum of its eleven end uses."""
    area = pd.read_excel(
        CACHE / "west2019.xlsb",
        engine="calamine",
        sheet_name="County",
        usecols=["statecode", "countyid", "countyname", "area_sum", "doe_prototype"],
    )
    area = area.loc[area.statecode == "AZ"].dropna()
    names = area.groupby("countyid").countyname.first().str.removesuffix(" County")
    names = names.str.replace(" ", "_")
    if set(names) != set(demand.COUNTIES) or not names.is_unique:
        raise ValueError("unexpected Arizona floor-area counties")
    sqft = area.pivot_table(
        index="countyid", columns="doe_prototype", values="area_sum", aggfunc="sum"
    ).fillna(0)
    accepted = sqft.drop(columns=["apartment", "no_match"]).sum(axis=1)
    buildings = pd.read_parquet(
        CACHE / "comstock_amy2018_metadata.parquet",
        filters=[("in.state_abbreviation", "=", "AZ")],
    )
    # GISJOIN G0400110 -> county FIPS 04011.
    county = (
        buildings["in.county"].str.extract(r"^G040(\d{3})0$", expand=False).astype(int)
        + 4000
    )
    fields = buildings.filter(regex=r"^out\.electricity\..+\.energy_consumption$")
    kwh = fields.mul(buildings.weight, axis=0).groupby(county).sum()
    total = kwh.pop("out.electricity.total.energy_consumption")
    stock = (buildings["in.sqft"] * buildings.weight).groupby(county).sum()
    if (
        not stock.index.equals(names.index)
        or kwh.shape[1] != 11
        or not (stock > 0).all()
    ):
        raise ValueError("unexpected ComStock coverage")
    print(
        "AZ buildings, ft² before and after scaling:",
        len(buildings),
        stock.sum(),
        accepted.sum(),
    )
    print(
        "Greenlee building types:",
        buildings.loc[county == 4011, "in.building_type"].tolist(),
    )
    print("Excluded ft²:", sqft[["no_match", "apartment"]].sum().to_dict())
    return names, pd.DataFrame(
        {
            "stock_mwh": total / 1000,
            "total_mwh": total / stock * accepted / 1000,
            "end_uses_mwh": kwh.sum(axis=1) / stock * accepted / 1000,
            "unmatched_ratio": sqft.no_match / accepted,
        }
    )


def industrial():
    energy = pd.read_csv(CACHE / "County_industry_energy_use.gz", low_memory=False)
    energy = energy.loc[energy.fipstate == 4]
    farm = pd.read_csv(CACHE / "agriculture_EndUse.gz")
    farm = farm.loc[farm.fips_matching.between(4001, 4027)]
    keys = ["fips_matching", "naics"]
    uses = farm.pivot(index=keys, columns="Enduse", values="Net_electricity")
    agriculture = (
        energy.loc[energy.subsector == 11].set_index(keys).Net_electricity.sort_index()
    )
    if not uses.index.equals(agriculture.index) or len(uses) != 168:
        raise ValueError("unmatched agricultural county and industry codes")
    # Compare subtotals and detail separately, before converting TBtu to MW.
    groups = uses.filter(regex="^Direct Uses-Total ")
    for source in [groups, uses.drop(columns=groups.columns)]:
        np.testing.assert_allclose(source.sum(axis=1), agriculture, atol=1e-12, rtol=0)
    cbp = pd.read_csv(
        CACHE / "cbp14co.zip",
        encoding="latin1",
        usecols=["fipstate", "fipscty", "naics", "est", "n1_4", "n1000"],
    )
    mines = cbp.loc[(cbp.fipstate == 4) & (cbp.naics == "212234")].set_index("fipscty")
    mines.index = mines.index + 4000
    ore = energy.loc[energy.naics == 212234].set_index("fips_matching").Net_electricity
    if not ore.index.equals(mines.index) or len(mines) != 9:
        raise ValueError("unexpected mining counties")
    per_site = ore * MW_PER_TBTU / mines.est
    np.testing.assert_allclose(per_site, per_site.iloc[0], atol=1e-10, rtol=0)
    print("Mining: establishments, implied MW each:", mines.est.sum(), per_site.iloc[0])
    print(
        "Greenlee establishment size bins:",
        mines.loc[4011, ["n1_4", "n1000"]].to_dict(),
    )
    print(
        "Greenlee mining, all industry incl. agriculture (source MWh):",
        ore.loc[4011] * 293100,
        energy.loc[energy.fips_matching == 4011].Net_electricity.sum() * 293100,
    )
    return (
        pd.DataFrame(
            {
                "industry": energy.groupby("fips_matching").Net_electricity.sum(),
                "agriculture": farm.groupby("fips_matching").Net_electricity.sum(),
                "included_farm": agriculture.groupby(level=0).sum(),
            }
        )
        * MW_PER_TBTU
    )


def check_sales(state):
    with ZipFile(CACHE / "f8612014.zip") as z:
        for key in ["Sales_Ult_Cust", "Service_Territory"]:
            rows = pd.read_excel(
                BytesIO(z.read(f"{key}_2014.xls")), header=None, engine="xlrd"
            )
            row = rows.loc[rows[1] == 12919]
            if len(row) != 1:
                raise ValueError(f"check Morenci coverage in {key}")
            if key == "Sales_Ult_Cust":
                print(
                    "2014 Morenci industrial MWh, customers:",
                    row.iloc[0, 16:18].tolist(),
                )
            else:
                print("2014 Morenci service territory:", row.iloc[0, 3:5].tolist())

    # Compare monthly means rather than treating utility sales as hourly metering.
    monthly = demand.sheet(CACHE / demand.MONTHLY[2018])
    rows = [
        r for r in monthly if r[0] == 2018 and r[4] == "AZ" and r[2] in (12919, 88888)
    ]
    expected = {
        (month, utility) for month in range(1, 13) for utility in (12919, 88888)
    }
    if len(rows) != 24 or {(r[1], r[2]) for r in rows} != expected:
        raise ValueError("expected 12 months for state and utility")
    sales = {r[1]: r[11] for r in rows if r[2] == 88888}
    industrial = {r[1]: r[14] for r in rows if r[2] == 12919}
    print(
        "2018 AZ commercial and Morenci industrial MWh:",
        sum(sales.values()),
        sum(industrial.values()),
    )
    local = state.tz_convert("America/Phoenix")
    for month in range(1, 13):
        hours = 24 * monthrange(2018, month)[1]
        data = local.loc[f"2018-{month:02}"]
        coverage = data.sum() / sales[month] if len(data) == hours else None
        print(
            month,
            "commercial share, Morenci industrial MW:",
            coverage,
            industrial[month] / hours,
        )


def main():
    demand.verify_sources()
    for name, digest in SOURCES.items():
        if sha256((CACHE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"source changed: {name}")
    names, commercial_mwh = commercial()
    flat = industrial()
    if not flat.index.equals(names.index):
        raise ValueError("inconsistent source counties")
    series = {}
    for code, name in names.items():
        load = pd.read_csv(
            demand.ROOT / "county_inputs" / demand.files(name)[0],
            index_col="timestamp",
            parse_dates=["timestamp"],
        )
        demand.check_hours(load, 2018)
        for field, col in [("industrial", "industry"), ("agricultural", "agriculture")]:
            np.testing.assert_allclose(
                load[f"elec_{field}_MW"], flat.loc[code, col], atol=1e-10, rtol=0
            )
        series[code] = load.elec_commercial_MW
    hourly = pd.DataFrame(series)
    archived = hourly.sum()
    print("Archived commercial MWh:", archived.sum())
    for field in ["stock_mwh", "total_mwh", "end_uses_mwh"]:
        values = commercial_mwh[field]
        print(
            field,
            "sum, max county difference (MWh):",
            values.sum(),
            (values - archived).abs().max(),
        )
        if field != "stock_mwh":
            np.testing.assert_allclose(values, archived, atol=1, rtol=0)
    print(
        "Same intensity on unmatched floor area (diagnostic MWh only):",
        (archived * commercial_mwh.unmatched_ratio).sum(),
    )
    print("Greenlee commercial MWh:", archived.loc[4011])
    print("AZ annual MWh:", (8760 * flat.sum()).to_dict())
    print(
        "AZ industrial + agricultural MWh, archived vs. one count:",
        8760 * (flat.industry + flat.agriculture).sum(),
        8760 * flat.industry.sum(),
    )
    print("Greenlee MW:", flat.loc[4011].to_dict())
    print("Greenlee July MWh:", (744 * flat.loc[4011]).to_dict())
    check_sales(hourly.sum(axis=1))


if __name__ == "__main__":
    main()
