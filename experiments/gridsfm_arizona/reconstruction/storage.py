"""July storage equipment and connection evidence. No dispatch or POI assignments."""

import argparse
from collections import defaultdict
from contextlib import closing
from hashlib import sha256
from math import fsum
from pathlib import Path

from . import fleet

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "reconstruction" / "storage"
COUPLING = {
    "AC Coupled": "AC",
    "DC Coupled": "DC",
    "DC Tightly Coupled": "tight_DC",
    "Independent": "independent",
}
MONTHS = (
    "January February March April May June July August September October "
    "November December"
).split()


def support_keys(row):
    """Retain the reported plant AND generator. A support link is not a POI."""
    targets = []
    for i in range(1, 4):
        plant = row[f"Direct Support Plant ID {i}"]
        gen = row[f"Direct Support Gen ID {i}"]
        if (plant is None) != (gen is None):
            raise ValueError("incomplete direct support key")
        if plant is not None:
            targets.append((int(plant), str(gen)))
    return targets


def labels(keys):
    return ";".join(f"{p}:{g}" for p, g in sorted(set(keys)))


def devices(components, records):
    """Reconcile every Arizona 3_4 record to the complete 3_1 inventory."""
    index = {(c["plant_code"], c["generator_id"]): c for c in components}
    if len(index) != len(components):
        raise ValueError("duplicate fleet key")
    remaining = {k for k, c in index.items() if c["prime_mover"] in ("BA", "CP")}
    result = []
    for sheet, row in records:
        key = (int(row["Plant Code"]), str(row["Generator ID"]))
        if key not in remaining:
            raise ValueError(f"duplicate or unmatched 3_4 key: {key}")
        remaining.remove(key)
        c = index[key]
        if sheet != c["sheet"]:
            raise ValueError(f"3_4 vs 3_1 sheet mismatch: {key}")
        fields = {
            "Status": "status",
            "Prime Mover": "prime_mover",
            "Nameplate Capacity (MW)": "nameplate_mw",
            "Summer Capacity (MW)": "summer_mw",
        }
        for event in ("Operating", "Retirement", "Current"):
            for part in ("Year", "Month"):
                fields[f"{event} {part}"] = f"{event}_{part}".lower()
        for field, name in fields.items():
            if row.get(field) != c[name]:
                raise ValueError(f"3_4 vs 3_1 {field} mismatch: {key}")
        modes = [v for k, v in COUPLING.items() if row[k] == "Y"]
        if len(modes) > 1:
            raise ValueError(f"ambiguous coupling: {key}")
        targets = support_keys(row)
        energy = row["Nameplate Energy Capacity (MWh)"]
        discharge = row["Maximum Discharge Rate (MW)"]
        result.append(
            {
                "sheet": sheet,
                "row_860_3_4": row["row"],
                **{
                    k: c[k]
                    for k in (
                        "plant_code",
                        "generator_id",
                        "plant_name",
                        "county",
                        "prime_mover",
                        "status",
                        "july_scope",
                        "operating_year",
                        "operating_month",
                        "retirement_year",
                        "retirement_month",
                        "current_year",
                        "current_month",
                        "nameplate_mw",
                        "summer_mw",
                        "nameplate_pf",
                    )
                },
                "chemistry": ";".join(
                    filter(None, (row[f"Storage Technology {i}"] for i in range(1, 5)))
                ),
                "charge_mw": row["Maximum Charge Rate (MW)"],
                "discharge_mw": discharge,
                "nameplate_mwh": energy,
                "duration_h": round(energy / discharge, 4)
                if discharge and energy is not None
                else None,
                "nameplate_mvar": row["Nameplate Reactive Power Rating"],
                "reactive_support": row["Voltage or Reactive Power Support"],
                "coupling": modes[0] if modes else None,
                "direct_support": row["Direct Support of Another Unit"],
                "support_ids": labels(targets),
                "unmatched_az_ids": labels(k for k in targets if k not in index),
            }
        )
    if remaining:
        raise ValueError(f"missing 3_4 records: {remaining}")
    return result


def energy_evidence(row):
    """Keep reported plant/prime-mover flows, including dots as missing values."""
    pm = row["Reported Prime Mover"]
    if pm != "CP" and row["Physical Unit Label"] != "megawatthours":
        raise ValueError("unexpected storage input units")

    def value(column):
        v = row[column]
        return None if v in (None, ".") else v

    # CP has solar input, not a reported electrical charging channel.
    charge = value("Quantity July") if pm != "CP" else None
    gross = value("Grossgen July")
    net = value("Netgen July")
    residual = None if None in (charge, gross, net) else gross - charge - net
    first = next(
        (
            i
            for i, m in enumerate(MONTHS, 1)
            if value(f"Grossgen {m}") or (pm != "CP" and value(f"Quantity {m}"))
        ),
        None,
    )
    return {
        "row_923": row["row"],
        "frequency": row["Respondent Frequency"],
        "first_nonzero_month_2024": first,
        "july_input_mwh": charge,
        "july_gross_mwh": gross,
        "july_net_mwh": net,
        "gross_minus_input_minus_net_mwh": residual,
        "year_input_mwh": value("Total Fuel Consumption Quantity")
        if pm != "CP"
        else None,
        "year_gross_mwh": value("Gross Generation (Megawatthours)"),
        "year_net_mwh": value("Net Generation (Megawatthours)"),
    }


def plants(components, equipment, records):
    """Audit station exposure without allocating plant energy to generators."""
    groups = defaultdict(list)
    pv = {}
    for c in components:
        p, g, pm = c["plant_code"], c["generator_id"], c["prime_mover"]
        if c["sheet"] == "Operable" and pm in ("BA", "PS", "CP"):
            groups[p, pm].append(c)
        if pm == "PV" and c["july_scope"] == "operating":
            pv[f"{p}:{g}"] = c
    result = []
    for row in records:
        p, pm = int(row["Plant Id"]), row["Reported Prime Mover"]
        if pm not in ("BA", "PS", "CP"):
            continue  # Page 1 Energy Storage also contains PV, gas, conventional hydro.
        if (p, pm) not in groups:
            raise ValueError(f"duplicate or unmatched 923 key: {(p, pm)}")
        units = groups.pop((p, pm))
        scopes = {u["july_scope"] for u in units}
        if len(scopes) != 1:
            raise ValueError("cannot assign a single July scope to this 923 group")
        same = {k for k, c in pv.items() if c["plant_code"] == p}
        linked = {
            k
            for d in equipment
            if d["plant_code"] == p and d["sheet"] == "Operable"
            for k in d["support_ids"].split(";")
            if k in pv
        }
        result.append(
            {
                "plant_code": p,
                "prime_mover": pm,
                "plant_name": units[0]["plant_name"],
                "generator_ids": ";".join(sorted(u["generator_id"] for u in units)),
                "july_scope": scopes.pop(),
                "nameplate_mw": round(sum(u["nameplate_mw"] for u in units), 4),
                "summer_mw": round(sum(u["summer_mw"] for u in units), 4),
                "same_code_july_pv": ";".join(sorted(same)),
                "linked_july_pv": ";".join(sorted(linked)),
                "linked_pv_summer_mw": fsum(pv[k]["summer_mw"] for k in linked),
                "candidate_pv_summer_mw": fsum(
                    pv[k]["summer_mw"] for k in same | linked
                ),
                **energy_evidence(row),
            }
        )
    if groups:
        raise ValueError(f"missing 923 plant groups: {list(groups)}")
    return result


def build(components=None):
    if components is None:
        components, _ = fleet.census()
    with closing(fleet.workbook("3_4_Energy_Storage_Y2024.xlsx")) as book:
        equipment = devices(
            components,
            (
                (sheet, row)
                for sheet in book.sheetnames
                for row in fleet.rows(book, sheet)
            ),
        )
    with closing(fleet.workbook(fleet.EIA923_BOOK)) as book:
        flows = fleet.rows(book, "Page 1 Energy Storage", 6)
        return {
            "STORAGE.csv": equipment,
            "STORAGE_PLANTS.csv": plants(components, equipment, flows),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in build().items():
        data = fleet.encode(rows)
        (OUT / name).write_bytes(data)
        print(name, len(rows), sha256(data).hexdigest())
        if args.verify and data != (HERE / name).read_bytes():
            raise ValueError(f"{name} differs from review copy")


if __name__ == "__main__":
    main()
