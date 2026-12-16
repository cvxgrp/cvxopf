"""Extract the Arizona network, retaining snapshot-dependent settings separately.

The network is a candidate equipment inventory, not a solve-ready input.
No case adapter, assignments, AC solution or demand data are needed.
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path
from urllib.request import urlopen

from .. import inputs
from ..snapshots import MORNING, SHA04, URL04

OUTPUT = inputs.INPUT_DIR.parent / "reconstruction"
SOURCES = {
    "16h": (
        inputs.MODEL,
        inputs.SHA256[inputs.MODEL],
        f"{inputs.BASE_URL}/{inputs.MODEL}",
    ),
    "04h": (MORNING, SHA04, URL04),
}
BUS = ("index", "bus_i", "name", "base_kv", "lat", "lon")
BRANCH = (
    "index",
    "circuit_key",
    "f_bus",
    "t_bus",
    "br_status",
    "transformer",
    "length_km",
    "br_r",
    "br_x",
    "g_fr",
    "g_to",
    "b_fr",
    "b_to",
    "tap",
    "tap_min",
    "tap_max",
    "shift",
    "rate_a",
    "rate_b",
    "rate_c",
    "angmin",
    "angmax",
)
WINDINGS = ("transformer_hv_kv", "transformer_lv_kv")


def canonical(data: dict) -> bytes:
    return (
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def read_sources(directory: Path, *, fetch: bool = False) -> dict:
    """Pin both raw files. In particular, never call the morning replay preparation."""
    models = {}
    for hour, (filename, digest, url) in SOURCES.items():
        path = directory / filename
        if fetch and not path.exists():
            with urlopen(url, timeout=60) as response:
                raw = response.read()
            if sha256(raw).hexdigest() != digest:
                raise ValueError(f"SHA-256 mismatch downloading {filename}")
            directory.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(raw)
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch: {filename}")
        model = json.loads(raw)
        if model["target_datetime"] != f"2024-07-15T{hour[:2]}:00":
            raise ValueError(f"wrong snapshot: {filename}")
        models[hour] = model
    return models


def _select(key: str, row: dict, fields: tuple) -> dict:
    if str(row["index"]) != key:
        raise ValueError(f"external index mismatch for {key}")
    result = {field: row[field] for field in fields}
    for field, value in result.items():
        if field in ("name", "circuit_key"):
            if not isinstance(value, str) or not value:
                raise ValueError(f"missing {field} at {key}")
        elif field == "transformer":
            if type(value) is not bool:
                raise ValueError(f"invalid transformer flag at {key}")
        elif type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"invalid {field} at {key}")
    return result


def extract(model: dict) -> dict:
    """Preserve IDs, orientation and per-unit data. Do not infer a bus role."""
    if model["per_unit"] is not True or model["baseMVA"] != 100:
        raise ValueError("expected a 100 MVA per-unit network")
    if model.get("switch") or model.get("dcline"):
        raise ValueError("unhandled switch or DC network")
    buses = {}
    for key, row in model["bus"].items():
        bus = _select(key, row, BUS)
        if (
            bus["bus_i"] != bus["index"]
            or bus["base_kv"] <= 0
            or not (-90 <= bus["lat"] <= 90 and -180 <= bus["lon"] <= 180)
        ):
            raise ValueError(f"invalid bus {key}")
        buses[key] = bus

    branches, keys = {}, set()
    for key, row in model["branch"].items():
        fields = BRANCH + WINDINGS if row["transformer"] else BRANCH
        line = _select(key, row, fields)
        f, t = str(line["f_bus"]), str(line["t_bus"])
        if f == t or f not in buses or t not in buses:
            raise ValueError(f"bad terminals on branch {key}")
        if line["circuit_key"] in keys:
            raise ValueError(f"duplicate circuit key on branch {key}")
        keys.add(line["circuit_key"])
        kv = (buses[f]["base_kv"], buses[t]["base_kv"])
        if line["transformer"]:
            if kv != tuple(line[k] for k in WINDINGS) or kv[0] <= kv[1]:
                raise ValueError(f"wrong transformer orientation on {key}")
        elif kv[0] != kv[1]:
            raise ValueError(f"line crosses voltage levels on {key}")
        if not (
            line["br_status"] in (0, 1)
            and line["length_km"] >= 0
            and line["br_r"] >= 0
            and line["br_x"] > 0
            and line["g_fr"] == line["g_to"] == 0
            and line["b_fr"] == line["b_to"] >= 0
            and 0 < line["tap_min"] <= line["tap"] <= line["tap_max"]
            and 0 < line["rate_a"] <= line["rate_b"] <= line["rate_c"]
            and -math.pi <= line["angmin"] < line["angmax"] <= math.pi
        ):
            raise ValueError(f"unexpected electrical data on branch {key}")
        branches[key] = line
    return {
        "per_unit": True,
        "baseMVA": model["baseMVA"],
        "bus": buses,
        "branch": branches,
    }


def components(network: dict) -> list[list[int]]:
    """Connected components of the in-service graph, including isolated buses."""
    adjacency = {int(k): set() for k in network["bus"]}
    for line in network["branch"].values():
        if line["br_status"]:
            f, t = line["f_bus"], line["t_bus"]
            adjacency[f].add(t)
            adjacency[t].add(f)
    remaining = set(adjacency)
    result = []
    while remaining:
        queue = [min(remaining)]
        reached = set()
        while queue:
            bus = queue.pop()
            if bus in reached:
                continue
            reached.add(bus)
            queue.extend(adjacency[bus] - reached)
        remaining -= reached
        result.append(sorted(reached))
    return result


def station_groups(grid: dict) -> list[list[int]]:
    """Provisional sites, joining voltage levels only through local transformers."""
    local = {
        k: r
        for k, r in grid["branch"].items()
        if r["transformer"]
        and r["length_km"] == 0
        and r["circuit_key"].startswith("XFMR_")
    }
    return components({"bus": grid["bus"], "branch": local})


def circuit_questions(grid: dict) -> bytes:
    """Locate alternative voltage levels for review. Never change a connection."""
    buses = grid["bus"]
    groups = {i: site for site in station_groups(grid) for i in site}
    table = StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(
        [
            "branch",
            "circuit_key",
            "source_type",
            "km",
            "source_A_MVA",
            "key_kV",
            "from_bus",
            "from_name",
            "from_kV",
            "to_bus",
            "to_name",
            "to_kV",
            "from_site_buses_at_key_kV",
            "to_site_buses_at_key_kV",
        ]
    )
    for k in sorted(grid["branch"], key=int):
        r = grid["branch"][k]
        if not r["length_km"]:
            continue
        key_kv = float(r["circuit_key"].split("_")[-2])
        ends = [buses[str(r[side])] for side in ("f_bus", "t_bus")]
        if all(b["base_kv"] == key_kv for b in ends):
            continue
        matches = [
            " ".join(
                str(i) for i in groups[b["bus_i"]] if buses[str(i)]["base_kv"] == key_kv
            )
            for b in ends
        ]
        writer.writerow(
            [
                k,
                r["circuit_key"],
                "transformer" if r["transformer"] else "line",
                round(r["length_km"], 3),
                round(r["rate_a"] * grid["baseMVA"], 6),
                key_kv,
                *(b[field] for b in ends for field in ("bus_i", "name", "base_kv")),
                *matches,
            ]
        )
    return table.getvalue().encode()


def review_settings(models: dict, grid: dict) -> dict:
    """Source settings are evidence only, never fields of the equipment extract."""
    am, pm = models["04h"], models["16h"]
    for model in (am, pm):
        if len(model["shunt"]) != 667 or len(model["interface"]) != 1:
            raise ValueError("unexpected Arizona shunt or interface inventory")
    if am["interface"] != pm["interface"]:
        raise ValueError("interface changed between snapshots")
    interface = pm["interface"]["1"]
    ids = interface["branch_ids"]
    if (
        len(ids) != len(set(ids))
        or len(ids) != interface["n_lines"]
        or any(k not in grid["branch"] for k in ids)
        or not math.isclose(
            math.fsum(grid["branch"][k]["rate_a"] for k in ids),
            interface["total_rate_a"],
        )
        or not interface["limit"] > 0
    ):
        raise ValueError("inconsistent internal interface")
    ranges = {}
    for k in grid["bus"]:
        lo, hi = pm["bus"][k]["vmin"], pm["bus"][k]["vmax"]
        if not (
            0 < lo <= hi and (lo, hi) == (am["bus"][k]["vmin"], am["bus"][k]["vmax"])
        ):
            raise ValueError(f"check voltage limits for bus {k}")
        ranges[k] = {"vmin": lo, "vmax": hi}

    shunts = {}
    for key, afternoon in pm["shunt"].items():
        fields = ("index", "shunt_bus", "status", "gs", "bs")
        first = _select(key, am["shunt"][key], fields)
        second = _select(key, afternoon, fields)
        bs04, bs16 = first.pop("bs"), second.pop("bs")
        if (
            first != second
            or str(first["shunt_bus"]) not in grid["bus"]
            or first["status"] != 1
            or first["gs"] != 0
        ):
            raise ValueError(f"unmatched shunt {key}")
        shunts[key] = {**first, "bs_04h": bs04, "bs_16h": bs16}
    return {
        "use": "snapshot evidence only; no fixed compensation or operating limits approved",
        "source_voltage_limits_pu": ranges,
        "synthetic_shunts_pu": shunts,
        "internal_interface": {
            "name": interface["name"],
            "signed_from_branch_ids": ids,
            "symmetric_limit_mw": interface["limit"] * grid["baseMVA"],
        },
    }


def _counts(values):
    return {str(k): v for k, v in Counter(values).items()}


def inventory(grid: dict, settings: dict) -> dict:
    """Report physical units for review without changing the source per-unit model."""
    base = grid["baseMVA"]
    buses = grid["bus"]
    lines = grid["branch"]
    rows = list(lines.values())
    shunts = settings["synthetic_shunts_pu"].values()
    interface = settings["internal_interface"]
    members = interface["signed_from_branch_ids"]
    groups = components(grid)
    pairs = Counter(tuple(sorted((r["f_bus"], r["t_bus"]))) for r in rows)
    angles = Counter((r["angmin"], r["angmax"]) for r in rows)
    # The key voltage is a clue, not authority to rewire or re-rate a circuit.
    different_kv = [
        r["index"]
        for r in rows
        if not r["transformer"]
        and float(r["circuit_key"].split("_")[-2]) != buses[str(r["f_bus"])]["base_kv"]
    ]
    return {
        "base_mva": base,
        "bus_count": len(buses),
        "provisional_station_count": len(station_groups(grid)),
        "buses_by_kv": _counts(r["base_kv"] for r in buses.values()),
        "in_service_component_sizes": [len(c) for c in groups],
        "provisional_angle_datums_bus_ids": [min(c) for c in groups],
        "branches": len(rows),
        "in_service": sum(r["br_status"] for r in rows),
        "parallelism_pairs_by_circuit_count": _counts(pairs.values()),
        "lines": sum(not r["transformer"] for r in rows),
        "transformers": sum(r["transformer"] for r in rows),
        "positive_length_transformer_ids": sorted(
            r["index"] for r in rows if r["transformer"] and r["length_km"] > 0
        ),
        "line_key_voltage_discrepancy_ids": sorted(different_kv),
        "tap_ratio_counts": _counts(r["tap"] for r in rows),
        "shift_rad_counts": _counts(r["shift"] for r in rows),
        "range_pu": {
            k: [min(r[k] for r in rows), max(r[k] for r in rows)]
            for k in ("br_r", "br_x", "b_fr", "b_to")
        },
        "branches_at_min_x": sorted(r["index"] for r in rows if r["br_x"] == 0.0001),
        "max_x_times_rating_pu": max(r["br_x"] * r["rate_a"] for r in rows),
        "angle_limits_degrees": [
            [round(math.degrees(lo), 8), round(math.degrees(hi), 8), n]
            for (lo, hi), n in sorted(angles.items())
        ],
        "rate_a_mva_both_ends": _counts(round(r["rate_a"] * base, 6) for r in rows),
        "source_vmax_pu": _counts(
            r["vmax"] for r in settings["source_voltage_limits_pu"].values()
        ),
        "terminal_charging_mvar_at_1pu": round(
            base
            * math.fsum(
                r["b_fr"] / r["tap"] ** 2 + r["b_to"] for r in rows if r["br_status"]
            ),
            6,
        ),
        "source_shunts": {
            "count": len(shunts),
            "fixed_adopted": 0,
            "changed": sum(r["bs_04h"] != r["bs_16h"] for r in shunts),
            "reversed_sign": sum(r["bs_04h"] * r["bs_16h"] < 0 for r in shunts),
            "absolute_changes_mvar_at_1pu": round(
                base * math.fsum(abs(r["bs_16h"] - r["bs_04h"]) for r in shunts), 6
            ),
            "net_injection_mvar_at_1pu": {
                h: round(base * math.fsum(r[f"bs_{h}"] for r in shunts), 6)
                for h in ("04h", "16h")
            },
        },
        "internal_interface": {
            **interface,
            "component_sizes_if_opened": [
                len(c)
                for c in components(
                    {
                        "bus": buses,
                        "branch": {k: v for k, v in lines.items() if k not in members},
                    }
                )
            ],
        },
    }


def assemble(models: dict) -> tuple[dict, dict[str, bytes]]:
    """Compare both raw snapshots before writing the backbone."""
    grid = extract(models["16h"])
    if canonical(grid) != canonical(extract(models["04h"])):
        raise ValueError("network changed between snapshots")
    settings = review_settings(models, grid)
    summary = inventory(grid, settings)
    artifacts = {
        "network.json": canonical(grid),
        "snapshot_settings.json": canonical(settings),
        "circuit_questions.csv": circuit_questions(grid),
    }
    summary["sha256"] = {k: sha256(v).hexdigest() for k, v in artifacts.items()}
    return summary, artifacts


def rebuild(source_dir: Path, directory: Path, *, fetch=False, verify=False) -> dict:
    summary, artifacts = assemble(read_sources(source_dir, fetch=fetch))
    summary["source_revision"] = inputs.REVISION
    summary["sources"] = {src: digest for src, digest, _ in SOURCES.values()}
    if verify:
        if summary != json.loads(Path(__file__).with_name("NETWORK.json").read_bytes()):
            raise ValueError("inventory differs from NETWORK.json")
        if (
            artifacts["circuit_questions.csv"]
            != Path(__file__).with_name("CIRCUITS.csv").read_bytes()
        ):
            raise ValueError("circuit questions differ from CIRCUITS.csv")
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in artifacts.items():
        (directory / name).write_bytes(content)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch", action="store_true", help="download only missing raw network files"
    )
    parser.add_argument(
        "--verify", action="store_true", help="compare with the retained inventory"
    )
    args = parser.parse_args()
    report = rebuild(inputs.INPUT_DIR, OUTPUT, fetch=args.fetch, verify=args.verify)
    print(json.dumps(report, sort_keys=True, indent=2))
