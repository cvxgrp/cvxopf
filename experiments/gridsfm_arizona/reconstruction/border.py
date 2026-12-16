"""Compare pinned GridSFM extracts. No additions to the network."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import io
import json
from math import isclose
from pathlib import Path
from urllib.request import urlopen

from .. import inputs
from .network import components

HERE = Path(__file__).resolve().parent
RAW = HERE.parent / "results" / "reconstruction" / "border"
STATES = {
    "CA": "california",
    "CO": "colorado",
    "NM": "new_mexico",
    "NV": "nevada",
    "UT": "utah",
}
SHA256 = {
    "arizona": inputs.SHA256[inputs.MODEL],
    "california": "348fb50a11680806b5e226ab65b396b8bf44e585f53d657866e70161a4e1c575",
    "colorado": "d99233623548a54e61e9ddf3b670bbf7ae06344b018e244762ff89568a1e9eb3",
    "desert_sw": "292b51f903ad1a3cd8481c3122c8a6d843650b1161ab9894e227973854c2ca18",
    "nevada": "fcdf0f536d8b4f33f919a0d42cd73047bf370c27aa8fa204b3531d43341dd027",
    "new_mexico": "d4d890674c2055b040c4fa25345afe84237be05b6deb8ff48c3a003accb9425c",
    "utah": "5a4da1b5fdb164d029fd43fc0ea61e60097fcc61a4d31a11cd68a6ed1c22ed73",
    "western": "7a12508aefbca239ba8c6ae76a9e9eb6ee9fdf937340723abe518faa9882d80d",
}


def read_model(name, fetch=False):
    filename = f"{name}_model.json"
    path = (inputs.INPUT_DIR if name == "arizona" else RAW) / filename
    download = fetch and not path.exists()
    if download:
        with urlopen(f"{inputs.BASE_URL}/{filename}", timeout=60) as response:
            data = response.read()
    else:
        data = path.read_bytes()
    if sha256(data).hexdigest() != SHA256[name]:
        raise ValueError(f"changed {filename}")
    if download:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(data)
    model = json.loads(data)
    if (model["baseMVA"], model["per_unit"], model["target_datetime"]) != (
        100,
        True,
        "2024-07-15T16:00",
    ):
        raise ValueError(f"unexpected base, units or timestamp in {filename}")
    return {k: model[k] for k in ("bus", "branch", "dcline")}


def endpoints(row):
    return str(row["f_bus"]), str(row["t_bus"])


def circuits(model):
    rows = {row["circuit_key"]: row for row in model["branch"].values()}
    if len(rows) != len(model["branch"]):
        raise ValueError("duplicate circuit key within extract")
    return rows


def _signatures(lines):
    incident = defaultdict(set)
    for key, line in lines.items():
        for bus in endpoints(line):
            incident[bus].add(key)
    result = {frozenset(keys): bus for bus, keys in incident.items()}
    if len(result) != len(incident):
        raise ValueError("ambiguous incident circuit keys")
    return result


def match_buses(az, region):
    """Match by the full set of incident Arizona keys, invariant to direction."""
    base, other = circuits(az), circuits(region)
    if not base.keys() <= other.keys():
        raise ValueError("missing Arizona circuits")
    a = _signatures(base)
    b = _signatures({k: other[k] for k in base})
    if set(a.values()) != az["bus"].keys() or a.keys() != b.keys():
        raise ValueError("incomplete or changed Arizona incidence")
    match = {b[s]: a[s] for s in a}
    for i, j in match.items():
        if region["bus"][i]["base_kv"] != az["bus"][j]["base_kv"]:
            raise ValueError("voltage changed at shared bus")
    return match


def jurisdictions(model, counties):
    import geopandas as gpd

    buses = model["bus"]
    xy = gpd.points_from_xy(
        [b["lon"] for b in buses.values()], [b["lat"] for b in buses.values()]
    )
    points = gpd.GeoDataFrame(index=list(buses), geometry=xy, crs=4326)
    hits = points.to_crs(counties.crs).sjoin(counties, how="left", predicate="within")
    if hits.STATE.isna().any() or not hits.index.is_unique:
        raise ValueError(
            "unmatched or ambiguous county; review possible foreign endpoint"
        )
    return hits.STATE.to_dict()


def compare(az, model, state):
    """Report regional changes; return all geographic crossings by key."""
    base, other = circuits(az), circuits(model)
    match = match_buses(az, model)
    if any(state[i] != "AZ" for i in match):
        raise ValueError("shared bus outside Arizona")
    # A missing endpoint can still connect through additional in-state
    # circuits. Test that path without using any out-of-state branches.
    inside = {
        "bus": {k: row for k, row in model["bus"].items() if state[k] == "AZ"},
        "branch": {
            k: row
            for k, row in model["branch"].items()
            if all(state[i] == "AZ" for i in endpoints(row))
        },
    }
    groups = components(inside)
    island = {str(i): group for group in groups for i in group}
    joined = {group[0] for group in groups if any(str(i) in match for i in group)}
    print("AZ-only component sizes:", [len(group) for group in groups])
    changes = Counter()
    for key, row in base.items():
        alt = other[key]
        if tuple(match[i] for i in endpoints(alt)) != endpoints(row):
            changes[
                "reversed transformer" if row["transformer"] else "reversed line"
            ] += 1
        for field in ("rate_a", "rate_b", "rate_c"):
            changes[f"{field} doubled"] += alt[field] == 2 * row[field]
        for field in ("br_r", "br_x"):
            changes[f"{field} third"] += isclose(3 * alt[field], row[field])
            changes[f"{field} unchanged"] += alt[field] == row[field]
        for field in ("b_fr", "b_to"):
            if row[field]:
                changes[f"{field} tripled"] += isclose(alt[field], 3 * row[field])

    extra = Counter()
    pairs = Counter(frozenset(endpoints(row)) for row in base.values())
    parallel = {}
    ties = {}
    for i, row in model["branch"].items():
        u, v = endpoints(row)
        if state[u] == state[v] == "AZ" and row["circuit_key"] not in base:
            extra[
                "transformer" if row["transformer"] else "line",
                int(u in match) + int(v in match),
            ] += 1
            if u in match and v in match:
                pair = (match[u], match[v])
                parallel[i] = (pair, pairs[frozenset(pair)])
        if (state[u] == "AZ") == (state[v] == "AZ"):
            continue
        end = "f" if state[u] == "AZ" else "t"
        if end == "t":
            u, v = v, u
        a, b = model["bus"][u], model["bus"][v]
        if row["transformer"] or a["base_kv"] != b["base_kv"] or row["br_status"] != 1:
            raise ValueError("review nonstandard crossing")
        key = row["circuit_key"]
        ties[key] = dict(
            az_bus=match.get(u),
            az_lat=a["lat"],
            az_lon=a["lon"],
            neighbor=state[v],
            far_lat=b["lat"],
            far_lon=b["lon"],
            kv=a["base_kv"],
            circuit_key=key,
            branch=i,
            regional_az_bus=u,
            far_bus=v,
            az_end=end,
            rate_a_mva=round(row["rate_a"] * 100, 6),
            az_component=island[u][0],
            az_component_buses=len(island[u]),
            az_connection=(
                "direct"
                if u in match
                else "via_extra"
                if island[u][0] in joined
                else "separate"
            ),
        )
    print("AZ buses:", Counter(state.values())["AZ"], "matched:", len(match))
    print("Shared:", changes, "extra internal by # matched ends:", extra)
    print("Extra between matched buses (AZ pair, prior multiplicity):", parallel)
    print(
        "Crossings:",
        Counter((r["neighbor"], r["az_bus"] is not None) for r in ties.values()),
    )
    pairs = Counter((r["regional_az_bus"], r["far_bus"]) for r in ties.values())
    print("Corridors by multiplicity:", Counter(pairs.values()))
    return ties


def neighbor_candidates(tie, neighbor):
    """Nearby same-voltage buses are leads only; retain all or none."""
    from pyproj import Geod

    geod = Geod(ellps="WGS84")
    candidates = []
    for i, bus in neighbor["bus"].items():
        if bus["base_kv"] != tie["kv"]:
            continue
        _, _, meters = geod.inv(tie["far_lon"], tie["far_lat"], bus["lon"], bus["lat"])
        if meters <= 250:
            candidates.append((meters, i))
    return ";".join(f"{i}:{meters:.1f}" for meters, i in sorted(candidates))


def screen(models, counties):
    az = models["arizona"]
    base = circuits(az)
    for code, name in {"AZ": "arizona", **STATES}.items():
        model = models[name]
        if set(jurisdictions(model, counties).values()) != {code}:
            raise ValueError(f"bus outside {name}")
        print(
            name,
            len(model["bus"]),
            len(circuits(model)),
            "common AZ circuit keys:",
            len(base.keys() & circuits(model).keys()),
        )

    results = {}
    for name in ("desert_sw", "western"):
        model = models[name]
        state = jurisdictions(model, counties)
        print(name, len(model["bus"]), len(model["branch"]))
        if any(
            "AZ" in (state[u], state[v])
            for u, v in map(endpoints, model["dcline"].values())
        ):
            raise ValueError("review regional DC link touching Arizona")
        results[name] = compare(az, model, state)
    desert, western = results["desert_sw"], results["western"]
    for key, tie in desert.items():
        if any(
            tie[f] != western[key][f]
            for f in ("az_bus", "neighbor", "kv", "rate_a_mva")
        ):
            raise ValueError("different regional crossing records")
    for row in western.values():
        neighbor = models[STATES[row["neighbor"]]]
        row["neighbor_candidates"] = neighbor_candidates(row, neighbor)
    return desert, western


def evidence(desert, western):
    out = io.StringIO()
    columns = (
        "az_bus az_lat az_lon neighbor far_lat far_lon kv circuit_key "
        "western_branch western_az_bus western_far_bus az_end "
        "western_rate_a_mva desert_sw_branch neighbor_candidates "
        "az_component az_component_buses az_connection"
    ).split()
    writer = csv.DictWriter(out, columns, lineterminator="\n")
    writer.writeheader()
    for row in sorted(western.values(), key=lambda r: int(r["branch"])):
        entry = row.copy()
        entry["western_branch"] = entry.pop("branch")
        entry["western_az_bus"] = entry.pop("regional_az_bus")
        entry["western_far_bus"] = entry.pop("far_bus")
        entry["western_rate_a_mva"] = entry.pop("rate_a_mva")
        entry["desert_sw_branch"] = desert.get(row["circuit_key"], {}).get("branch")
        writer.writerow(entry)
    return out.getvalue().encode()


def main():
    from .geography import load_counties

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shp", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    counties = load_counties(args.shp)
    models = {k: read_model(k, args.fetch) for k in SHA256}
    content = evidence(*screen(models, counties))
    path = HERE / "BORDER.csv"
    if path.exists():
        if content != path.read_bytes():
            raise ValueError("changed border evidence")
    else:
        with path.open("xb") as out:
            out.write(content)
    print(sha256(content).hexdigest())


if __name__ == "__main__":
    main()
