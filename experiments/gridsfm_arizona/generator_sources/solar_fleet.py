"""Reconstruct the Arizona solar inventory and suggested buses, without solving.

Run from the repository root; see generator_sources/LAB_NOTES.md for inputs,
selection rules, manual evidence, and limits. Never edits the GridSFM case.
"""

import argparse
from collections import defaultdict
import csv
from io import BytesIO, StringIO
from math import asin, cos, isclose, radians, sin, sqrt

from openpyxl import load_workbook

from .audit import RESULTS, ROOT, verified, workbook
from ..data_sources.solar_weather import cached
from ..snapshots import load_model

OUT = ROOT / "generator_sources"
PROJECTS = (
    "https://energy.usgs.gov/api/uspvdb/v1/projects?p_state=eq.AZ&order=eia_id,case_id"
)
ARCHIVE = "0aaae04812cd4ab87a3e346bdf93848a3cc15053fd4dc2a4cf82d2aeac95f12b"
USGS = "9e79c317323ed2e27a9fd265c2a48c240f259e5ebd587e82b1f526eb76a7ee8a"
F923 = "272055f2d748f6486fc3076abd5a40ec736dbff45458bdb4c895761278c50f2b"
F930 = "469945cdfd85b6f9b3655008ff45668637a6949a1c7341a5ee427e75e4b7b554"

# Project ratings from operators or owners, applied once, after summing units.
# Retain the raw EIA MW even when they disagree. Never divide a project total
# among units without evidence (e.g. Agua Caliente has three generator IDs).
PROJECT_MW = {
    66627: (260, "SRP"),
    65956: (88, "SRP"),
    64426: (100, "TEP"),
    57373: (290, "Clearway"),
}

# Proposed sites, not utility-confirmed bus numbers. See the notebook for sources.
# Each pair is the chosen bus and a required neighboring bus on its path.
PATHS = {
    57373: (555, 176),  # Agua Caliente – Hoodoo Wash
    66636: (771, 176),  # McFarland A and B
    66637: (771, 176),
    60827: (518, 105),  # Sun Streams – Hassayampa
    63440: (518, 105),
    67285: (518, 105),
    66627: (710, 106),  # Sonoran – Jojoba
    66263: (608, 607),  # Eleven Mile: Pinal Central 230 kV side
    62899: (608, 607),  # East Line: same receiving station
    **dict.fromkeys((57707, 60307, 60308, 65962, 65963), (495, 179)),  # Mesquite
}


def unique(rows, key):
    result = {}
    for row in rows:
        k = key(row)
        if k in result:
            raise ValueError(f"ambiguous source key {k}")
        result[k] = row
    return result


def read860(name, tab, state):
    book = workbook("battery_sources/eia8602024.zip", ARCHIVE, name + "_Y2024.xlsx")
    try:
        return [
            (n, r)
            for n, r in enumerate(book[tab].iter_rows(min_row=3, values_only=True), 3)
            if r[state] == "AZ"
        ]
    finally:
        book.close()


def screening_data():
    """Annual observations: generator reporting, then plant-level use of energy."""
    data = verified(RESULTS / "generator_sources/EIA_930A_2024.xlsx", F930)
    book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    reported = defaultdict(set)
    for r in book["SCH 2"].iter_rows(min_row=2, max_col=9, values_only=True):
        if r[8] == "AZ":
            reported[r[2], str(r[3]).strip()].add(r[0])
    book.close()
    book = workbook(
        "generator_sources/f923_2024.zip",
        F923,
        "EIA923_Schedules_6_7_NU_SourceNDisposition_2024_Final.xlsx",
    )
    rows = book["Source_and_disposition"].iter_rows(min_row=6, values_only=True)
    disposition = unique(
        (r for r in rows if r[7] == "AZ" and isinstance(r[4], int)), lambda r: r[4]
    )
    book.close()
    return reported, disposition


def distance(a, b):
    """Great-circle km between two (latitude, longitude) points."""
    lat, lon = map(radians, a)
    lat2, lon2 = map(radians, b)
    h = sin((lat2 - lat) / 2) ** 2 + cos(lat) * cos(lat2) * sin((lon2 - lon) / 2) ** 2
    return 12742.0 * asin(sqrt(h))


def connection(code, site, voltages, model, at_site):
    """Return both a proposed reduced-network location and its geographic control."""
    buses = model["bus"]
    ranked = sorted(
        (distance(site, (b["lat"], b["lon"])), int(i))
        for i, b in buses.items()
        if b["bus_type"] != 4
    )
    d, first = ranked[0]
    nearest = {i: km for km, i in ranked}
    # A candidate in the same plant is not necessarily the same generator.
    solar = {g["gen_bus"] for g in at_site if g["fuel_type"] == "solar"}
    colocated = {g["gen_bus"] for g in at_site}
    if code in PATHS:
        bus, neighbor = PATHS[code]
        if not any(
            b["br_status"] and {b["f_bus"], b["t_bus"]} == {bus, neighbor}
            for b in model["branch"].values()
        ):
            raise ValueError(f"missing tie for {code}")
        method = "station_path"
    elif len(solar) == 1:
        method, bus = "existing_solar", next(iter(solar))
    elif len(colocated) == 1 and buses[str(min(colocated))]["base_kv"] in voltages:
        method, bus = "same_plant", min(colocated)
    elif d > 15:
        method, bus = "unresolved", None
    else:
        # Within 1 km of the closest distance, favor an exact reported voltage.
        # Never go searching far afield for a transformer absent from this grid.
        choices = [
            i
            for km, i in ranked
            if km <= min(15, d + 1) and buses[str(i)]["base_kv"] in voltages
        ]
        method, bus = (
            ("voltage_proxy", choices[0]) if choices else ("location_proxy", first)
        )
    b = buses[str(bus)] if bus else {}
    return dict(
        bus=bus,
        bus_name=b.get("name"),
        bus_kv=b.get("base_kv"),
        mapping=method,
        km=round(nearest[bus], 3) if bus else None,
        kv_match=(b["base_kv"] in voltages) if bus else None,
        nearest=first,
        nearest_km=round(d, 3),
        second=ranked[1][1],
        second_km=round(ranked[1][0], 3),
    )


def source_data(fetch):
    path = RESULTS / "solar_inputs/az_projects.json"
    projects = cached(path, PROJECTS, fetch)
    verified(path, USGS)
    registry = unique(projects, lambda p: p["eia_id"])
    plants = unique(read860("2___Plant", "Plant", 6), lambda row: row[1][2])
    rows = read860("3_3_Solar", "Operable", 4)
    if any(
        r[7] == "RE" and r[18] == 2024
        for _, r in read860("3_3_Solar", "Retired and Canceled", 4)
    ):
        raise ValueError(
            "reconstruct midyear retirements before using the operable sheet"
        )
    units = unique(rows, lambda row: (row[1][2], str(row[1][6]).strip()))
    # A second EIA schedule checks the unit key, technology, vintage, status and MW.
    generators = unique(
        (row for row in read860("3_1_Generator", "Operable", 4) if row[1][33] == "SUN"),
        lambda row: (row[1][2], str(row[1][6]).strip()),
    )
    if units.keys() != generators.keys():
        raise ValueError("solar unit keys disagree")
    return registry, plants, units, generators


def july_status(r):
    if r[7] == "OA":
        return "out_of_service"
    if r[7] != "OP" or (r[16], r[15]) == (2024, 7):
        raise ValueError(f"unresolved July status: {r[2:8]}")
    return "in_scope" if (r[16], r[15]) < (2024, 7) else "later_start"


def listed(items):
    return ";".join(map(str, sorted(items)))


def build(fetch=False):
    registry, plants, solar, generators = source_data(fetch)
    reported, disposition = screening_data()
    model = load_model("16h")
    keyed = defaultdict(list)
    for g in model["gen"].values():
        if g.get("eia_plant_id"):
            keyed[int(g["eia_plant_id"])].append(g)
    original = unique(
        (g for rows in keyed.values() for g in rows if g["fuel_type"] == "solar"),
        lambda g: (int(g["eia_plant_id"]), g["eia_generator_id"].strip()),
    )
    if not original.keys() <= solar.keys():
        raise ValueError("unmatched original unit")
    by_plant = defaultdict(list)
    units = []
    for key, (row, r) in sorted(solar.items()):
        code, gen = key
        gen_row, g = generators[key]
        if [g[i] for i in (23, 8, 15, 17, 25, 26)] != [
            r[i] for i in (7, 9, 12, 13, 15, 16)
        ]:
            raise ValueError(f"EIA disagreement at {key}")
        old = original.get(key)
        if old and not isclose(old["pmax_nameplate"] * model["baseMVA"], r[12]):
            raise ValueError(f"unexpected source rating at {key}")
        unit = dict(
            plant=code,
            unit=gen,
            name=r[3],
            status=r[7],
            start=f"{r[16]}-{r[15]:02d}",
            july=july_status(r),
            mover=r[9],
            nameplate_mw=r[12],
            summer_mw=r[13],
            dc_mw=r[30],
            old_gen=old["index"] if old else None,
            sector=r[10],
            net_meter=r[37],
            net_meter_dc_mw=r[38],
            virtual_net_meter=r[39],
            reported_930a=listed(reported[key]),
            nameplate_pf=g[16],
            single_axis=r[18],
            dual_axis=r[19],
            fixed=r[20],
            bifacial=r[21],
            east_west=r[22],
            azimuth=r[28],
            tilt=r[29],
            solar_row=row,
            generator_row=gen_row,
        )
        units.append(unit)
        by_plant[code].append(unit)
    return assemble_sites(plants, registry, disposition, by_plant, model, keyed), units


def assemble_sites(plants, registry, disposition, by_plant, model, keyed):
    sites = []
    if not (PROJECT_MW.keys() | PATHS.keys()) <= by_plant.keys():
        raise ValueError("unmatched manual evidence")
    if registry.keys() - by_plant.keys() != {57939, 58466, 67291, 67321}:
        raise ValueError("review unmatched USPVDB records")
    for code, group in by_plant.items():
        row, p = plants[code]
        project = registry.get(code, {})
        coords = (p[9], p[10])
        center = (project["ylat"], project["xlong"]) if project else None
        # USPVDB labels Solana PV. EIA identifies two trough generators instead.
        use_center = center is not None and all(u["mover"] == "PV" for u in group)
        site = center if use_center else coords
        kv = [x for x in p[31:34] if isinstance(x, (float, int))]
        location = connection(code, site, kv, model, keyed[code])
        active = [u for u in group if u["july"] == "in_scope"]
        old = [u for u in active if u["old_gen"]]
        july = round(sum(u["nameplate_mw"] for u in active), 3)
        if code in PROJECT_MW and len(active) != len(group):
            raise ValueError(f"review project rating for partial site {code}")
        equipment, source = PROJECT_MW.get(code, (july, "EIA-860"))
        d = disposition.get(code)
        direct = (
            None
            if not d
            else d[8] > 0
            and d[12] == d[8]
            and all(d[i] == 0 for i in (9, 14, 15, 16, 17))
        )
        tags = []
        if p[12] == "CISO":
            tags.append("CISO")
        if direct:
            tags.append("direct_only")
        if any(u["net_meter"] == "Y" or u["virtual_net_meter"] == "Y" for u in active):
            tags.append("net_meter")
        if any(not u["reported_930a"] for u in active):
            tags.append("930A_gap")
        if center and distance(coords, center) > 5:
            tags.append("coordinates")
        if location["kv_match"] is False:
            tags.append("voltage")
        if location["mapping"] == "unresolved":
            tags.append("remote")
        if location["second_km"] - location["nearest_km"] < 0.5:
            tags.append("close_alternative")
        total = round(sum(u["nameplate_mw"] for u in group), 3)
        if project and round(abs(project["p_cap_ac"] - total), 3) > 0.1:
            tags.append("rating")
        if code in PROJECT_MW:
            tags.append("project_adjustment")
        sites.append(
            dict(
                plant=code,
                name=p[3],
                county=p[8],
                ba=p[12],
                july_units=len(active),
                july_nameplate_mw=july,
                july_equipment_mw=equipment,
                rating_source=source if active else None,
                old_solar_gens=listed(u["old_gen"] for u in old),
                other_gens=listed(
                    g["index"] for g in keyed[code] if g["fuel_type"] != "solar"
                ),
                original_buses=listed({g["gen_bus"] for g in keyed[code]}),
                **location,
                review=listed(tags),
                site_source="USPVDB" if use_center else "EIA",
                lat=site[0],
                lon=site[1],
                eia_lat=p[9],
                eia_lon=p[10],
                eia_kv=listed(kv),
                grid_owner=p[28],
                storage=p[34],
                plant_row=row,
                uspvdb_id=project.get("case_id"),
                uspvdb_ac_mw=project.get("p_cap_ac"),
                uspvdb_dc_mw=project.get("p_cap_dc"),
                offset_km=round(distance(center, coords), 3) if center else None,
                disposition_923_direct_only=direct,
            )
        )
    return sites


def encode(rows):
    stream = StringIO()
    out = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    out.writeheader()
    for row in rows:
        out.writerow(
            {k: v.strip() if isinstance(v, str) else v for k, v in row.items()}
        )
    return stream.getvalue().encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch", action="store_true", help="fetch missing USPVDB records"
    )
    parser.add_argument(
        "--create",
        action="store_true",
        help="create missing crosswalks, never overwrite",
    )
    args = parser.parse_args()
    sites, units = build(args.fetch)
    for name, rows in (("PLANTS", sites), ("UNITS", units)):
        path = OUT / f"SOLAR_{name}_2024.csv"
        raw = encode(rows)
        if args.create and not path.exists():
            with path.open("xb") as f:
                f.write(raw)
        if path.read_bytes() != raw:
            raise ValueError(f"inventory differs: {path}")
        print(path.name, len(rows), "rows checked")
    print(
        "July MW, nameplate / project-adjusted:",
        *(
            round(sum(p[k] for p in sites), 2)
            for k in ("july_nameplate_mw", "july_equipment_mw")
        ),
    )


if __name__ == "__main__":
    main()
