"""Extract the 2024 EIA-860 components of the modeled combined-cycle blocks."""

from collections import defaultdict
import json

from .audit import RESULTS, records, verified, workbook

ZIP_SHA = "0aaae04812cd4ab87a3e346bdf93848a3cc15053fd4dc2a4cf82d2aeac95f12b"
CASE_SHA = "708b754fe4e52ff50cf7dd7dae1d8274740cf816eeedb43abb20988f817d6965"


def extract():
    source = json.loads(verified(RESULTS / "inputs/arizona_model.json", CASE_SHA))
    selected = {
        (g["eia_plant_id"], g["eia_generator_id"]): k
        for k, g in source["gen"].items()
        if g.get("prime_mover") in {"CA", "CT"}
    }
    if len(selected) != 11:
        raise ValueError("Expected 11 distinct component keys")
    book = workbook(
        "battery_sources/eia8602024.zip", ZIP_SHA, "3_1_Generator_Y2024.xlsx"
    )
    fields = [
        "Plant Code",
        "Generator ID",
        "Unit Code",
        "Prime Mover",
        "Nameplate Capacity (MW)",
        "Summer Capacity (MW)",
        "Status",
        "Energy Source 1",
        "Operating Year",
        "Operating Month",
    ]
    blocks = defaultdict(list)
    matches = {}
    for line, site, gen, unit, pm, rated, summer, status, fuel, year, month in records(
        book["Operable"], 2, fields
    ):
        plant, gen, unit = str(site), str(gen).strip(), str(unit or "").strip()
        if (plant, gen) in selected:
            k = selected[plant, gen]
            if not unit or k in matches:
                raise ValueError(f"Missing or ambiguous block for {k}")
            matches[k] = (plant, unit)
        if unit:
            blocks[plant, unit].append(
                (line, gen, pm, rated, summer, status, fuel, year, month)
            )
    book.close()
    entries = []
    for k in sorted(selected.values(), key=int):
        plant, unit = matches[k]
        for line, gen, pm, rated, summer, status, fuel, year, month in blocks[
            plant, unit
        ]:
            if (
                pm not in {"CA", "CT"}
                or status != "OP"
                or fuel != "NG"
                or (year, month) >= (2024, 7)
            ):
                raise ValueError(f"Check block at EIA row {line}")
            entries.append([int(k), plant, unit, line, gen, pm, rated, summer])
    return dict(
        archive_sha256=ZIP_SHA,
        case_sha256=CASE_SHA,
        columns=[
            "source_id",
            "plant",
            "unit_code",
            "row",
            "generator",
            "prime_mover",
            "nameplate_mw",
            "summer_mw",
        ],
        rows=entries,
    )


if __name__ == "__main__":
    print(json.dumps(extract()))
