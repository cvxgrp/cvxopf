"""Compare GridSFM's nonbattery generators and the retained week with EIA.

Read-only. See LAB_NOTES.md for source files, interpretation and reproduction.
"""

import gzip
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
WEEK = RESULTS / "week005/short"


def verified(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected source: {path}")
    return data


def workbook(path, digest, member):
    with ZipFile(io.BytesIO(verified(RESULTS / path, digest))) as archive:
        return load_workbook(
            io.BytesIO(archive.read(member)), data_only=True, read_only=True
        )


def records(sheet, header, fields):
    """Select by heading, preserving the original Excel row for inspection."""
    rows = sheet.iter_rows(min_row=header, values_only=True)
    names = [" ".join(str(s).split()) for s in next(rows)]
    indices = [names.index(f) for f in fields]
    for index, row in enumerate(rows, header + 1):
        if isinstance(row[indices[0]], int):
            yield index, *(row[j] for j in indices)


def inventory(plants):
    book = workbook(
        "battery_sources/eia8602024.zip",
        "0aaae04812cd4ab87a3e346bdf93848a3cc15053fd4dc2a4cf82d2aeac95f12b",
        "3_1_Generator_Y2024.xlsx",
    )
    fields = [
        "Plant Code",
        "Generator ID",
        "Plant Name",
        "Prime Mover",
        "Energy Source 1",
        "Nameplate Capacity (MW)",
        "Summer Capacity (MW)",
        "Minimum Load (MW)",
        "Status",
        "Operating Year",
        "Operating Month",
    ]
    units = {}
    for i, plant, gen, *values in records(book["Operable"], 2, fields):
        key = str(plant), str(gen).strip()
        if key[0] in plants:
            if key in units:
                raise ValueError(f"Repeated EIA key: {key}")
            units[key] = dict(zip(fields[2:], values, strict=True), row=i)
    retired = fields[:6] + ["Status", "Retirement Year", "Retirement Month"]
    for i, plant, gen, *values in records(book["Retired and Canceled"], 2, retired):
        if str(plant) in plants and values[-3] == "RE":
            print("Retired:", i, plant, gen, *values)
    book.close()
    return units


def july_generation(plants):
    """Keep plant/prime-mover totals separate from generator-level generation."""
    book = workbook(
        "generator_sources/f923_2024.zip",
        "272055f2d748f6486fc3076abd5a40ec736dbff45458bdb4c895761278c50f2b",
        "EIA923_Schedules_2_3_4_5_M_12_2024_Final.xlsx",
    )
    fleet = defaultdict(float)
    units = {}
    fields = ["Plant Id", "Reported Prime Mover", "Netgen July"]
    for _, plant, pm, net in records(
        book["Page 1 Generation and Fuel Data"], 6, fields
    ):
        if str(plant) in plants and isinstance(net, (int, float)):
            fleet[str(plant), pm] += net
    fields = ["Plant Id", "Generator Id", "Net Generation July"]
    for i, plant, gen, net in records(book["Page 4 Generator Data"], 6, fields):
        key = str(plant), str(gen).strip()
        if key[0] in plants and isinstance(net, (int, float)):
            if key in units:
                raise ValueError(f"Repeated July generator: {key}")
            units[key] = (i, net)
    book.close()
    return fleet, units


def weekly_dispatch(gens):
    result = json.loads(
        verified(
            WEEK / "result.json",
            "d8d93b71701a759c5937171f0053ba0597a89454944ad8842bbd648e65446ab9",
        )
    )
    if result["outcome"] != "accepted" or result["audit"]["failed"]:
        raise ValueError("Expected the accepted free-cyclic week")
    hashes = result["artifacts"]
    ids = json.loads(verified(WEEK / "request.json", hashes["request.json"]))[
        "identity"
    ]["ids"]["gen"]
    primal = json.loads(
        gzip.decompress(verified(WEEK / "point.json.gz", hashes["point.json.gz"]))
    )["primal"]
    if ids != sorted(gens, key=int):
        raise ValueError("GridSFM and week generator ordering disagree")
    p, q = (
        {k: [100 * x for x in row] for k, row in zip(ids, primal[var], strict=True)}
        for var in ("Pg", "Qg")
    )
    if any(
        len(row) != 168 or not all(map(math.isfinite, row))
        for row in [*p.values(), *q.values()]
    ):
        raise ValueError("Expected complete hourly trajectories")
    weather = json.loads((ROOT / "WEEK_INPUTS.json").read_bytes())
    hours = result["audit"]["hourly"]
    if [r[0] for r in weather["rows"]] != hours["utc_start"]:
        raise ValueError("Weather and dispatch timestamps differ")
    dark = [
        i
        for i, r in enumerate(weather["rows"])
        if r[weather["columns"].index("GHI_Wh_m2")] == 0
    ]
    solar = [k for k in ids if gens[k]["fuel_type"] == "solar"]
    dark_q = [sum(q[k][i] for k in solar) for i in dark]
    print(
        "Zero GHI hours, aggregate solar MVAr min/max:",
        len(dark),
        min(dark_q),
        max(dark_q),
    )
    return p


def main():
    source = json.loads(
        verified(
            RESULTS / "inputs/arizona_model.json",
            "708b754fe4e52ff50cf7dd7dae1d8274740cf816eeedb43abb20988f817d6965",
        )
    )
    if source["baseMVA"] != 100 or not source["per_unit"]:
        raise ValueError("Expected 100 MVA per-unit source")
    p = weekly_dispatch(source["gen"])
    gens = {
        k: source["gen"][k] for k in p if source["gen"][k]["fuel_type"] != "battery"
    }
    keys = {
        k: (g["eia_plant_id"], g["eia_generator_id"])
        for k, g in gens.items()
        if g.get("eia_plant_id") and g.get("eia_generator_id")
    }
    if len(keys) != len(set(keys.values())):
        raise ValueError("Repeated model claim on EIA generator")
    plants = Counter(plant for plant, _ in keys.values())
    references = {
        g["ref_us_eia"]
        for k, g in gens.items()
        if k not in keys and g.get("ref_us_eia")
    }
    wanted = set(plants) | references
    units = inventory(wanted)
    fleet, july = july_generation(wanted)
    changed = [
        k
        for k, key in keys.items()
        if not math.isclose(
            100 * gens[k].get("pmax_nameplate", gens[k]["pmax"]),
            units[key]["Nameplate Capacity (MW)"],
        )
    ]
    print(len(keys), "distinct unit keys; different model ratings:", changed)
    for k, (plant, gen) in keys.items():
        if gens[k]["prime_mover"] == "CA":
            print(plant, gen, "July combustion turbine MWh:", fleet.get((plant, "CT")))
    counts = Counter(
        plant for (plant, _), u in units.items() if u["Prime Mover"] != "BA"
    )
    print(
        "Plants with additional operable nonbattery units:",
        sum(counts[site] > n for site, n in plants.items()),
        "of",
        len(plants),
    )
    for site in sorted(references):
        site_units = [u for (plant, _), u in units.items() if plant == site]
        if site == "58413":
            print("Copper Crossing:", site_units)
        print(
            "Plant reference only:",
            site,
            len(site_units),
            "rows, MW",
            sum(u["Nameplate Capacity (MW)"] for u in site_units),
            "July net MWh by prime mover:",
            {pm: x for (s, pm), x in fleet.items() if s == site},
        )
    summer_excess = [0.0] * 168
    above, nthermal = [], 0
    print(
        "| ID | GridSFM unit or bus | Model MW | EIA plant / unit | EIA MW | Summer MW | Week peak MW | Week MWh | July unit MWh |"
    )
    print("|---:|---|---:|---|---:|---:|---:|---:|---:|")
    for k, g in gens.items():
        mw = 100 * g.get("pmax_nameplate", g["pmax"])
        name = g.get("name") or f"Bus {g['gen_bus']} ({g['fuel_type'] or 'unknown'})"
        link = g.get("ref_us_eia") or "—"
        rated = summer = net = "—"
        if k in keys:
            key = keys[k]
            u = units[key]
            if (
                u["Prime Mover"] != g["prime_mover"]
                or u["Energy Source 1"] != g["fuel_type_eia"]
                or not math.isclose(100 * g["pmax_eia"], u["Nameplate Capacity (MW)"])
            ):
                raise ValueError(f"Source EIA attributes disagree for {k}")
            if u["Status"] != "OP" or (u["Operating Year"], u["Operating Month"]) >= (
                2024,
                7,
            ):
                raise ValueError(f"Check operating date/status: {k}, {u}")
            link = f"{key[0]} / {key[1]} ({u['Prime Mover']})"
            rated, summer = u["Nameplate Capacity (MW)"], u["Summer Capacity (MW)"]
            if key in july:
                net = f"{july[key][1]:,.0f}"
            if g["fuel_type"] not in ("solar", "hydro"):
                nthermal += 1
                if max(p[k]) > summer + 0.01:
                    above.append(k)
                for t, x in enumerate(p[k]):
                    summer_excess[t] += max(x - summer, 0)
        print(
            f"| {k} | {name} | {mw:g} | {link} | {rated} | {summer} | {max(p[k]):.1f} | {sum(p[k]):,.0f} | {net} |"
        )
    print(
        "Above summer MW by >0.01 MW:",
        above,
        "of",
        nthermal,
        "maximum simultaneous MW:",
        max(summer_excess),
    )
    for group in ("all", "solar", "hydro", "PS", "CA"):
        rows = [
            k
            for k, g in gens.items()
            if group in ("all", g["fuel_type"], g.get("prime_mover"))
        ]
        for label, subset in [
            ("total", rows),
            ("without unit ID", [k for k in rows if k not in keys]),
        ]:
            mw = sum(
                100 * gens[k].get("pmax_nameplate", gens[k]["pmax"]) for k in subset
            )
            print(
                group,
                label,
                len(subset),
                "MW",
                mw,
                "week MWh",
                sum(sum(p[k]) for k in subset),
            )
    for key in [("145", "PS"), ("7164", "PS"), ("56812", "CP")]:
        print("Plant / prime mover:", key, "July net MWh:", fleet.get(key))


if __name__ == "__main__":
    main()
