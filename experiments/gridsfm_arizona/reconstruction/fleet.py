"""Arizona July 2024 component and production ledgers. No network inputs."""

import argparse
from collections import defaultdict
from contextlib import closing
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from math import fsum, isclose, isfinite
from pathlib import Path
from zipfile import ZipFile

RESULTS = Path(__file__).resolve().parents[1] / "results"
OUT = RESULTS / "reconstruction/fleet"
EIA860 = "battery_sources/eia8602024.zip"
EIA923 = "generator_sources/f923_2024.zip"
EIA923_BOOK = "EIA923_Schedules_2_3_4_5_M_12_2024_Final.xlsx"
SOURCES = {
    EIA860: "0aaae04812cd4ab87a3e346bdf93848a3cc15053fd4dc2a4cf82d2aeac95f12b",
    EIA923: "272055f2d748f6486fc3076abd5a40ec736dbff45458bdb4c895761278c50f2b",
}


def workbook(member):
    """Pin the whole archive before opening a read-only workbook."""
    from openpyxl import load_workbook

    path = EIA923 if member.startswith("EIA923_") else EIA860
    data = (RESULTS / path).read_bytes()
    if sha256(data).hexdigest() != SOURCES[path]:
        raise ValueError(f"Unexpected SHA-256 for {path}")
    with ZipFile(BytesIO(data)) as archive:
        return load_workbook(
            BytesIO(archive.read(member)), read_only=True, data_only=True
        )


def rows(book, sheet, header=2):
    """Arizona records only. Keep row numbers, text IDs and workbook units."""
    records = book[sheet].iter_rows(min_row=header, values_only=True)
    names = [" ".join(str(x).split()) for x in next(records)]
    state = names.index("State" if "State" in names else "Plant State")
    for i, record in enumerate(records, header + 1):
        if record[state] == "AZ":
            yield dict(
                {
                    name: (x.strip() or None) if isinstance(x, str) else x
                    for name, x in zip(names, record, strict=True)
                },
                row=i,
            )


def groups(records, *keys):
    out = defaultdict(list)
    for r in records:
        out[tuple(r[k] for k in keys)].append(r)
    return out


def unique(records, *keys):
    out = {}
    for k, group in groups(records, *keys).items():
        if len(group) != 1 or None in k:
            raise ValueError(f"Duplicate or missing {keys}: {k}")
        out[k] = group[0]
    return out


def month(r, prefix):
    year, month = r.get(prefix + " Year"), r.get(prefix + " Month")
    if year is None or month is None:
        return None
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid {prefix} month: {month}")
    return year, month


def scope(sheet, r):
    """An inventory screen; annual status cannot establish hourly availability."""
    july = (2024, 7)
    if sheet == "Proposed":
        return "excluded", "proposal"
    if sheet == "Retired and Canceled":
        if r["Status"] in {"CN", "IP"}:
            return "excluded", "canceled_or_postponed"
        end = month(r, "Retirement")
        if end is None or r["Status"] != "RE":
            return "unresolved", "check_retirement"
        if end < july:
            return "excluded", "retired_before_july"
        if end == july:
            return "unresolved", "july_retirement"
        return "unresolved", "retired_after_july_check_status"
    if sheet != "Operable":
        raise ValueError(f"Unexpected generator sheet: {sheet}")
    start = month(r, "Operating")
    if start is None:
        return "unresolved", "check_start"
    if start > july:
        return "excluded", "later_start"
    if start == july:
        return "unresolved", "july_start"
    if r["Status"] != "OP":
        return "unresolved", "check_status_" + r["Status"]
    return "operating", "pre_july_start_annual_OP"


def component(sheet, r, site):
    scope_name, reason = scope(sheet, r)
    code, gen, mover = r["Plant Code"], str(r["Generator ID"]), r["Prime Mover"]
    if not r["Generator ID"] or site["County"] != r["County"]:
        raise ValueError(f"Missing ID or inconsistent county at {code}/{gen}")
    unit = str(r["Unit Code"]) if r["Unit Code"] is not None else None
    disposition, block = scope_name, None
    if scope_name == "operating":
        if mover in ("CA", "CT"):
            if not unit:
                raise ValueError(f"Missing combined-cycle unit at {code}/{gen}")
            disposition, block = "aggregate", f"{code}/unit/{unit}"
        else:
            disposition, block = "individual", f"{code}/generator/{gen}"
    return dict(
        plant_code=code,
        generator_id=gen,
        plant_name=r["Plant Name"],
        sheet=sheet,
        generator_row=r["row"],
        plant_row=site["row"],
        county=site["County"].title() if site["County"] else None,
        latitude=site["Latitude"],
        longitude=site["Longitude"],
        voltage_1_kv=site["Grid Voltage (kV)"],
        voltage_2_kv=site["Grid Voltage 2 (kV)"],
        voltage_3_kv=site["Grid Voltage 3 (kV)"],
        grid_owner=site["Transmission or Distribution System Owner"],
        grid_owner_id=site["Transmission or Distribution System Owner ID"],
        ba_code=site["Balancing Authority Code"],
        utility_id=r["Utility ID"],
        utility_name=r["Utility Name"],
        ownership=r["Ownership"],
        unit_code=unit,
        technology=r["Technology"],
        prime_mover=mover,
        fuel=r["Energy Source 1"],
        status=r["Status"],
        other_fuels=";".join(
            r[f"Energy Source {i}"] for i in range(2, 7) if r[f"Energy Source {i}"]
        ),
        sector=r["Sector Name"],
        chp=r["Associated with Combined Heat and Power System"],
        nameplate_mw=r["Nameplate Capacity (MW)"],
        nameplate_pf=r["Nameplate Power Factor"],
        summer_mw=r["Summer Capacity (MW)"],
        winter_mw=r["Winter Capacity (MW)"],
        minimum_load_mw=r.get("Minimum Load (MW)"),
        operating_year=r.get("Operating Year"),
        operating_month=r.get("Operating Month"),
        retirement_year=r.get("Retirement Year"),
        retirement_month=r.get("Retirement Month"),
        planned_retirement_year=r.get("Planned Retirement Year"),
        planned_retirement_month=r.get("Planned Retirement Month"),
        current_year=r.get("Current Year"),
        current_month=r.get("Current Month"),
        effective_year=r.get("Effective Year"),
        effective_month=r.get("Effective Month"),
        rerating_year=r.get("Year Uprate or Derate Completed"),
        rerating_month=r.get("Month Uprate or Derate Completed"),
        july_scope=scope_name,
        reason=reason,
        disposition=disposition,
        block_id=block,
    )


KEY = ("plant_code", "generator_id")


def census():
    with closing(workbook("2___Plant_Y2024.xlsx")) as book:
        sites = unique(rows(book, "Plant"), "Plant Code")
    with closing(workbook("3_1_Generator_Y2024.xlsx")) as book:
        components = [
            component(sheet, r, sites[r["Plant Code"],])
            for sheet in book.sheetnames
            for r in rows(book, sheet)
        ]
    units = unique(components, *KEY)
    if sites.keys() != {(code,) for code, _ in units}:
        raise ValueError("Arizona plant and component sets differ")
    with closing(workbook("4___Owner_Y2024.xlsx")) as book:
        owners = [
            dict(
                plant_code=r["Plant Code"],
                generator_id=str(r["Generator ID"]),
                owner_id=r["Ownership ID"],
                owner=r["Owner Name"],
                fraction=r["Percent Owned"],
                status=r["Status"],
                owner_row=r["row"],
            )
            for r in rows(book, "Ownership")
        ]
    unique(owners, *KEY, "owner_id")
    links = groups(owners, *KEY)
    if links.keys() != {k for k, u in units.items() if u["ownership"] in {"J", "W"}}:
        raise ValueError("Unexpected ownership coverage")
    for k, shares in links.items():
        if any(
            r["status"] != units[k]["status"] or not 0 < r["fraction"] <= 1
            for r in shares
        ) or not isclose(fsum(r["fraction"] for r in shares), 1):
            raise ValueError(f"Check ownership at {k}")
    return components, owners


def number(x):
    if x is None or x == ".":
        return None
    if not isfinite(x):
        raise ValueError("Nonfinite EIA value")
    return x


def production():
    """Page 1 for totals; Page 4 independently for generator checks."""
    with closing(workbook(EIA923_BOOK)) as book:
        fuels = [
            dict(
                plant_code=r["Plant Id"],
                plant_name=r["Plant Name"],
                prime_mover=r["Reported Prime Mover"],
                fuel=r["Reported Fuel Type Code"],
                nuclear_unit=r["Nuclear Unit Id"],
                frequency=r["Respondent Frequency"],
                july_electric_mmbtu=number(r["Elec_MMBtu July"]),
                july_net_mwh=number(r["Netgen July"]),
                page1_row=r["row"],
                geography="state_increment" if r["Plant Id"] == 99999 else "plant",
            )
            for r in rows(book, "Page 1 Generation and Fuel Data", 6)
        ]
        generators = [
            dict(
                plant_code=r["Plant Id"],
                generator_id=str(r["Generator Id"]),
                prime_mover=r["Reported Prime Mover"],
                frequency=r["Respondent Frequency"],
                july_net_mwh=number(r["Net Generation July"]),
                page4_row=r["row"],
            )
            for r in rows(book, "Page 4 Generator Data", 6)
        ]
    return fuels, generators


def capacity(members):
    return dict(
        components=len(members),
        plants=len({r["plant_code"] for r in members}),
        nameplate_mw=round(fsum(r["nameplate_mw"] for r in members), 3),
        summer_mw=round(fsum(r["summer_mw"] for r in members), 3),
    )


def summarize(components, *keys):
    return [
        dict(zip(keys, k), **capacity(group))
        for k, group in groups(components, *keys).items()
    ]


def complete_sum(records):
    values = [r["july_net_mwh"] for r in records]
    return round(fsum(values), 6) if values and None not in values else None


def utilization(mwh, mw):
    return round(mwh / (744 * mw), 6) if mwh is not None and mw > 0 else None


def accounting_blocks(components, generators):
    """Each OP reference component contributes exactly once."""
    operating = [r for r in components if r["july_scope"] == "operating"]
    page4 = unique(generators, *KEY)
    units = unique(components, *KEY)
    for k, row in page4.items():
        if k not in units or row["prime_mover"] != units[k]["prime_mover"]:
            raise ValueError(f"EIA-923 page 4 generator mismatch: {k}")
    blocks = []
    for (key,), group in groups(operating, "block_id").items():
        first = group[0]
        movers = [r["prime_mover"] for r in group]
        if first["disposition"] == "aggregate" and sorted(movers) not in (
            ["CA", "CT"],
            ["CA", "CT", "CT"],
        ):
            raise ValueError(f"Incomplete or unfamiliar combined cycle {key}")
        ids = [(r["plant_code"], r["generator_id"]) for r in group]
        observed = [page4.get(k) for k in ids]
        net = complete_sum(observed) if all(observed) else None
        stats = capacity(group)
        blocks.append(
            dict(
                block_id=key,
                plant_code=first["plant_code"],
                plant_name=first["plant_name"],
                technology=first["technology"],
                movers=";".join(movers),
                generator_ids=";".join(gen for _, gen in ids),
                **stats,
                page4_matches=sum(r is not None for r in observed),
                page4_july_net_mwh=net,
                page4_summer_utilization=utilization(net, stats["summer_mw"]),
            )
        )
    return blocks


def production_check(components, fuels):
    """Side by side, without allocating a plant total among generators."""
    key = ("plant_code", "prime_mover")
    units = groups((r for r in components if r["july_scope"] != "excluded"), *key)
    energy = groups((r for r in fuels if r["geography"] == "plant"), *key)
    report = []
    for k in sorted(units.keys() | energy.keys()):
        active = capacity([r for r in units[k] if r["july_scope"] == "operating"])
        uncertain = capacity([r for r in units[k] if r["july_scope"] == "unresolved"])
        net = complete_sum(energy[k])
        report.append(
            dict(
                zip(key, k),
                operating_components=active["components"],
                operating_summer_mw=active["summer_mw"],
                unresolved_components=uncertain["components"],
                unresolved_summer_mw=uncertain["summer_mw"],
                page1_rows=";".join(str(r["page1_row"]) for r in energy[k]),
                page1_missing=sum(r["july_net_mwh"] is None for r in energy[k]),
                page1_july_net_mwh=net,
                page1_summer_utilization=None
                if uncertain["components"]
                else utilization(net, active["summer_mw"]),
            )
        )
    return report


def build():
    components, owners = census()
    fuels, generators = production()
    return dict(
        components=components,
        owners=owners,
        by_sheet=summarize(components, "sheet", "status", "july_scope", "reason"),
        by_technology=summarize(components, "july_scope", "technology"),
        by_county=summarize(components, "july_scope", "county"),
        by_plant=summarize(components, "july_scope", "plant_code", "plant_name"),
        blocks=accounting_blocks(components, generators),
        page1=fuels,
        page4=generators,
        production_check=production_check(components, fuels),
    )


def encode(records):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(records[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return out.getvalue().encode()


def manifest(tables):
    totals = []
    for (area, mover), records in groups(
        tables["page1"], "geography", "prime_mover"
    ).items():
        known = [r for r in records if r["july_net_mwh"] is not None]
        totals.append(
            dict(
                geography=area,
                prime_mover=mover,
                rows=len(records),
                missing=len(records) - len(known),
                numeric_net_mwh=complete_sum(known),
            )
        )
    return dict(
        source_sha256=SOURCES,
        csv_sha256={
            k + ".csv": sha256(encode(v)).hexdigest() for k, v in tables.items()
        },
        source=summarize(tables["components"], "sheet"),
        disposition=summarize(tables["components"], "disposition"),
        reference=summarize(tables["components"], "july_scope"),
        page1_july=totals,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="check review hashes before writing"
    )
    args = parser.parse_args()
    tables = build()
    report = manifest(tables)
    if args.verify and report != json.loads(
        Path(__file__).with_name("FLEET.json").read_bytes()
    ):
        raise ValueError("Fleet reconstruction differs from FLEET.json")
    OUT.mkdir(exist_ok=True, parents=True)
    for key, data in tables.items():
        (OUT / (key + ".csv")).write_bytes(encode(data))
    (OUT / "FLEET.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["reference"])


if __name__ == "__main__":
    main()
