"""Offline, source-pinned Arizona demand inventory. Never fits or allocates loads."""

from __future__ import annotations

import argparse
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd

from ..data_sources.county_fetch import COUNTIES, LOADS, files
from .july import clock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "results"
CACHE = ROOT / "reconstruction/demand"
PUBLIC = "https://www.eia.gov/electricity/data/"
MONTHLY = {2018: "retail_sales_2018.xlsx", 2024: "sales_ult_cust_2024.xlsx"}
SECTORS = ("residential", "commercial", "industrial", "transportation", "total")
MWH = tuple(s + "_mwh" for s in SECTORS)


def verify_sources(fetch=False):
    """Only fetch named public supplements. Never contact a county data service."""
    sources = json.loads((HERE / "DEMAND_SOURCES.json").read_text())
    urls = {f"f861{y}.zip": f"{PUBLIC}eia861/archive/zip/f861{y}.zip" for y in MONTHLY}
    for name in [*MONTHLY.values(), "net_metering_2024.xlsx"]:
        urls[name] = PUBLIC + "eia861m/archive/xls/" + name
    for name in ["commercial.py", "comstock.py"]:
        urls[name] = LOADS + "/" + name
    for key, digest in sources.items():
        path = ROOT / key
        if fetch and not path.exists() and path.parent == CACHE:
            with urlopen(urls[path.name], timeout=45) as response:
                raw = response.read()
            if sha256(raw).hexdigest() != digest:
                raise ValueError(f"SHA-256 mismatch downloading {key}")
            CACHE.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(raw)
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch: {key}")


def check_hours(df, year):
    starts = pd.date_range(
        f"{year}-01-01", f"{year + 1}-01-01", freq="h", inclusive="left", tz="UTC"
    )
    if (
        not df.index.equals(starts.as_unit(df.index.unit))
        or not np.isfinite(df).all().all()
    ):
        raise ValueError(f"incomplete {year} UTC starts or nonfinite value")


def county_inputs():
    """Return aggregate diagnostics only; no estimates or legacy crosswalks."""
    totals, flat = {}, {}
    weather_hours = 0
    starts = pd.DatetimeIndex(clock().start_utc)
    july = starts - pd.DateOffset(years=6)
    for name in COUNTIES:
        load, _, weather18, weather24 = files(name)
        for key, year in [(weather18, 2018), (weather24, 2024), (load, 2018)]:
            df = pd.read_csv(
                ROOT / "county_inputs" / key,
                index_col="timestamp",
                parse_dates=["timestamp"],
            )
            if key != load:
                df = df[["temperature_degF", "humidity_pc"]]
            check_hours(df, year)
            if year == 2024:
                weather_hours += len(df.loc[starts])
        df.columns = df.columns.str.removeprefix("elec_").str.removesuffix("_MW")
        if set(df) != {*SECTORS, "agricultural"} or (df < 0).any().any():
            raise ValueError(f"invalid sectors: {name}")
        if not np.allclose(
            df.drop(columns="total").sum(axis=1), df.total, atol=1e-8, rtol=0
        ):
            raise ValueError(f"sector sum: {name}")
        flat[name] = sorted(df.columns[df.nunique() == 1])
        for period, part in [("2018", df), ("2018-07", df.loc[july])]:
            totals[period] = totals.get(period, 0) + part.sum()
            if name == "Greenlee" and period == "2018-07":
                greenlee = float(part[["industrial", "agricultural"]].sum().sum())
    return {
        "constant_sectors_by_county": flat,
        "annual_hours_per_county_2018": 8760,
        "weather_hours_per_county_2024": 8784,
        "july_weather_county_hours_2024": weather_hours,
        "greenlee_industry_plus_agriculture_july_2018_mwh": round(greenlee, 3),
        "modeled_state_mwh": {k: v.round(3).to_dict() for k, v in totals.items()},
    }


def sheet(source, name=None):
    from openpyxl import load_workbook

    book = load_workbook(source, read_only=True, data_only=True)
    try:
        return list((book[name] if name else book.worksheets[0]).values)
    finally:
        book.close()


def numeric_sales(record, row, start):
    """Preserve dots as absent; verify each row independently against its total."""
    values = row[start : start + 15 : 3]
    if abs(sum(v for v in values[:-1] if v != ".") - values[-1]) > 1e-6:
        raise ValueError(f"sales mismatch: {record}")
    return {
        **record,
        **dict(zip(MWH, values, strict=True)),
        "industrial_customers": row[start + 7],
    }


def mwh(rows):
    return np.array([sum(r[key] for r in rows if r[key] != ".") for key in MWH])


def annual(year, tables):
    with ZipFile(CACHE / f"f861{year}.zip") as archive:

        def az(prefix, state):
            records = sheet(BytesIO(archive.read(f"{prefix}_{year}.xlsx")))
            for i, r in enumerate(records, 1):
                if r[state] == "AZ" and r[0] == year:
                    yield i, r

        sales = []
        for i, r in az("Sales_Ult_Cust", 6):
            if r[4] != "Bundled":
                raise ValueError("check service duplication")
            record = dict(
                period=year,
                row=i,
                utility=r[1],
                name=r[2],
                ownership=r[7],
                ba=r[8],
                status=r[5],
                role="adjustment" if r[1] == 99999 else "provider",
            )
            sales.append(numeric_sales(record, r, 10))
        hosts = [
            numeric_sales(
                dict(year=year, row=i, facility=r[1], name=r[2], utility=r[3], ba=r[6]),
                r,
                8,
            )
            for i, r in az("Sales_Ult_Cust_CS", 5)
        ]
        short = [
            dict(year=year, row=i, utility=r[1], name=r[2], ba=r[5], total_mwh=r[7])
            for i, r in az("Short_Form", 4)
        ]
        territory = [
            dict(year=year, row=i, utility=r[1], name=r[2], county=r[-1])
            for i, r in az("Service_Territory", -2)
        ]
    if {r["county"].replace(" ", "_") for r in territory} != set(COUNTIES):
        raise ValueError("territory coverage")
    adjustments = [r for r in sales if r["role"] == "adjustment"]
    for ba in {r["ba"] for r in adjustments + short + hosts}:

        def energy(rows):
            return sum(r["total_mwh"] for r in rows if r["ba"] == ba)

        if energy(adjustments) != energy(short) + energy(hosts):
            raise ValueError(f"unreconciled annual adjustment: {year} {ba}")
    tables["SALES"].extend(sales)
    tables["HOSTS"].extend(hosts)
    tables["SHORT"].extend(short)
    tables["TERRITORY"].extend(territory)
    return mwh(sales)


def monthly(year, tables):
    rows = sheet(CACHE / MONTHLY[year])
    totals, july = {}, []
    for i, r in enumerate(rows, 1):
        if r[0] != year or r[4] != "AZ":
            continue
        if r[6] != "Final":
            raise ValueError("unexpected provisional sales")
        if r[2] == 88888:
            if r[1] in totals:
                raise ValueError("duplicate state total")
            totals[r[1]] = np.array(r[8::3])
        elif r[1] == 7:
            record = dict(
                period=f"{year}-07",
                row=i,
                utility=r[2],
                name=r[3],
                ownership=r[5],
                ba="",
                status=r[6],
                role="adjustment" if r[2] == 0 else "provider",
            )
            july.append(numeric_sales(record, r, 8))
    if set(totals) != set(range(1, 13)) or len({r["utility"] for r in july}) != len(
        july
    ):
        raise ValueError("invalid state months or duplicate utility")
    np.testing.assert_allclose(mwh(july), totals[7], rtol=0, atol=1e-6)
    tables["SALES"].extend(july)
    return totals[7], sum(totals.values())


def net_metering():
    output = []
    for i, r in enumerate(sheet(CACHE / "net_metering_2024.xlsx"), 1):
        if r[:3] != (2024, 7, "AZ"):
            continue
        result = dict(
            period="2024-07",
            row=i,
            utility=r[3],
            name=r[4],
            pv_basis=r[6],
            pv_capacity_mw=r[11],
        )
        result.update(
            zip(("pv_sold_back_" + key for key in MWH), r[17:22], strict=True)
        )
        result["sector_data_available"] = any(v != "." for v in r[17:21])
        output.append(result)
    return output


def state_totals(tables):
    profile = ROOT / "generator_sources/az_profile_2024.xlsx"
    sales = sheet(profile, "8. Sales")
    result = {}
    for year, source in [(2018, "az_2018_jul.json"), (2024, "az_retail_jul.json")]:
        year_sales = annual(year, tables)
        july, all_months = monthly(year, tables)
        col = sales[2].index(f"Year\n{year}")
        np.testing.assert_array_equal(
            year_sales, [sales[i][col] for i in [4, 5, 6, 8, 9]]
        )
        # Annual MWh and monthly values are rounded separately.
        np.testing.assert_allclose(year_sales, all_months, rtol=0, atol=0.5)
        records = json.loads((ROOT / "generator_sources" / source).read_bytes())[
            "response"
        ]["data"]
        monthly_api = {
            r["sectorid"]: 1000 * float(r["sales"])
            for r in records
            if r["period"] == f"{year}-07"
            and r["stateid"] == "AZ"
            and r["sales-units"] == "million kilowatt hours"
        }
        np.testing.assert_allclose(
            july,
            [monthly_api[k] for k in ("RES", "COM", "IND", "TRA", "ALL")],
            rtol=0,
            atol=0.005001,
        )
        for period, energy in [(year, year_sales), (f"{year}-07", july)]:
            selected = [r for r in tables["SALES"] if r["period"] == period]
            result[str(period)] = {
                "sales_mwh": dict(zip(SECTORS, energy.astype(float), strict=True)),
                "adjustment_mwh": round(
                    float(mwh([r for r in selected if r["role"] == "adjustment"])[-1]),
                    3,
                ),
                "btm_sales_mwh": dict(
                    zip(
                        SECTORS,
                        mwh(
                            [
                                r
                                for r in selected
                                if r["ownership"] == "Behind the Meter"
                            ]
                        )
                        .astype(float)
                        .round(3),
                        strict=True,
                    )
                ),
            }
    for period, tab, col in [
        ("2018", "19. Small Scale Solar Annual", 7),
        ("2024", "19. Small Scale Solar Annual", 1),
        ("2024-07", "18. Small Scale Solar Monthly", 8),
    ]:
        rows = sheet(profile, tab)
        for label, offset in [("small_pv", 5), ("non_tpo", 9), ("tpo", 13)]:
            result[period][label + "_mwh"] = dict(
                zip(
                    ("total", *SECTORS[:3]),
                    [r[col] for r in rows[offset : offset + 4]],
                    strict=True,
                )
            )
        result[period]["small_pv_mw"] = rows[18][col]
    return result


def allocation_check(withdrawals, weights):
    """Check a candidate mapping of known hourly (MW, MVAr); no real assignments yet.

    Last dimension of withdrawals is (P, Q); weight rows are sources and
    columns are buses. All-zero rows retain the full unallocated source.
    """
    power = np.asarray(withdrawals, dtype=float)
    matrix = np.asarray(weights, dtype=float)
    if (
        power.ndim != 3
        or power.shape[2] != 2
        or matrix.ndim != 2
        or matrix.shape[0] != power.shape[1]
        or not np.isfinite(power).all()
        or not np.isfinite(matrix).all()
        or (matrix < 0).any()
    ):
        raise ValueError("expected known hourly P/Q and nonnegative source weights")
    allocated = matrix.any(axis=1)
    if not np.allclose(matrix[allocated].sum(axis=1), 1, atol=1e-12, rtol=0):
        raise ValueError("partial or duplicate allocation")
    mapped = np.einsum("tsc,sb->tbc", power, matrix)
    unresolved = power[:, ~allocated, :]
    np.testing.assert_allclose(
        mapped.sum(axis=1) + unresolved.sum(axis=1),
        power.sum(axis=1),
        atol=1e-8,
        rtol=0,
    )
    return mapped, unresolved


def audit(fetch=False):
    verify_sources(fetch)
    tables = dict(SALES=[], HOSTS=[], SHORT=[], TERRITORY=[], PV=net_metering())
    report = dict(county=county_inputs(), eia=state_totals(tables))
    out = {
        "DEMAND.json": json.dumps(report, allow_nan=False, sort_keys=True, indent=2)
        + "\n"
    }
    for key, rows in tables.items():
        stream = StringIO()
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        out[f"DEMAND_{key}.csv"] = stream.getvalue()
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--fetch", action="store_true", help="only public supplements")
    args = parser.parse_args()
    for filename, data in audit(args.fetch).items():
        if args.verify and data != (HERE / filename).read_text():
            raise ValueError(f"rebuild differs: {filename}")
        (CACHE / filename).write_text(data)
        print(filename, sha256(data.encode()).hexdigest())
