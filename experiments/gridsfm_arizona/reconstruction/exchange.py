"""Geographic state and three balancing authorities: keep the two accounts separate."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from . import exchange_data as src
from .july import clock, week_mask, REPORTERS

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / "results" / "generator_sources"
PINS = {
    "az_profile_2024.xlsx": "3617e5a9beaba1068072d7438de82b8d7ef0e378b591c9fe2ecfa715684f8cd4",
    "az_gen_jul.json": "7273e2803538c2a5cd14fa541859a9f1afbdcb9d1186b0168ac6fc44817c0263",
    "az_retail_jul.json": "d3502b3dfd87f577cc230f0914699e3ffcfbd45af084daac7247cf3d7889953b",
    "az_region_jul.json": "80119dbe3b41c567d579b72d06faff454127e4bf2a37819cadb411052f12ba9d",
    "az_he_20240801.json": "81745b3871c0995ed1c1cad41974afafd942f1f9a55b3c5275f737608652fb11",
    "SRP_ties.json": "dbbe2321c8b72a0b44353fd34e1135d58dbc30a5ba1734099f9fce5b4dc5e41d",
    "TEPC_ties.json": "d0661fc13bf7b20d72be13c2454772220829c712f4ec63d6029e5b7127a54ae3",
    "region_20240715-21.json": "502201c4e06213e2c14057c495cd7b3355d42f5604c4ac0dcb74b13d39db391d",
}


def api(name):
    data = json.loads((CACHE / name).read_bytes())["response"]
    if int(data["total"]) != len(data["data"]):
        raise ValueError(f"incomplete API result {name}")
    return pd.DataFrame(data["data"])


def state_account():
    book = load_workbook(CACHE / "az_profile_2024.xlsx", read_only=True, data_only=True)
    rows = list(book["10. Source-Disposition"].values)
    book.close()
    if rows[3][1].split()[-1] != "2024":
        raise ValueError("unexpected Table 10 year")
    annual = {
        rows[i - 1][0]: rows[i - 1][1] for i in [14, 15, 16, 23, 24, 25, 26, 27, 28]
    }
    if sum(list(annual.values())[:3]) != sum(list(annual.values())[3:]):
        raise ValueError("annual state accounts do not close")
    gen = api("az_gen_jul.json")
    sales = api("az_retail_jul.json")
    g = gen.loc[
        (gen.location == "AZ")
        & (gen.period == "2024-07")
        & (gen.sectorid == "99")
        & (gen.fueltypeid == "ALL")
    ]
    s = sales.loc[
        (sales.stateid == "AZ")
        & (sales.period == "2024-07")
        & (sales.sectorid == "ALL")
    ]
    if (
        g["generation-units"].item() != "thousand megawatthours"
        or s["sales-units"].item() != "million kilowatt hours"
    ):
        raise ValueError("unexpected state units")
    return {
        "annual_mwh": annual,
        "july_gwh": {
            "net_generation": float(g.generation.item()),
            "sales": float(s.sales.item()),
        },
    }


def compare_api(ops, ties):
    """Independent hour-ending checks, preserving differences between vintages."""
    operations = ops.melt(["end_utc", "reporter"], var_name="field", value_name="mwh")
    lookups = operations.set_index(["end_utc", "reporter", "field"]).mwh
    bilateral = ties.set_index(["end_utc", "reporter", "other"]).interchange
    diffs = []
    checks = {}
    for name in list(PINS)[3:]:
        data = api(name)
        ispair = "fromba" in data
        if set(data["value-units"]) != {"megawatthours"}:
            raise ValueError("unexpected EIA-930 units")
        data["end_utc"] = pd.to_datetime(data.period, utc=True)
        data["area"] = data["fromba" if ispair else "respondent"]
        data = data[
            data.area.isin(REPORTERS) & data.end_utc.isin(clock().end_utc)
        ].copy()
        data["field"] = (
            data.toba
            if ispair
            else data.type.map({"NG": "generation", "D": "demand", "TI": "interchange"})
        )
        observed = pd.to_numeric(data.set_index(["end_utc", "area", "field"]).value)
        if not observed.index.is_unique or observed.isna().any():
            raise ValueError(f"bad comparison series: {name}")
        other = (bilateral if ispair else lookups).loc[observed.index]
        checks[name] = len(other)
        for key, v, w in zip(observed.index, observed, other, strict=True):
            if v != w:
                diffs.append([key[0].isoformat(), key[1], key[2], v, w])
    return {"values_checked": checks, "differences_api_then_pudl_mwh": diffs}


def complete(frame):
    if frame.isna().any().any():
        raise ValueError("missing in-area observation")
    return frame


def reconcile(ops, ties):
    """Use exports positive. Never fill a missing reverse report with its partner."""
    intervals = clock().set_index("end_utc")

    def wide(field):
        table = ops.pivot(index="end_utc", columns="reporter", values=field)
        return complete(table.reindex(index=intervals.index, columns=REPORTERS))

    generation, demand, total = map(wide, ["generation", "demand", "interchange"])
    pairs = ties.pivot(
        index="end_utc", columns=["reporter", "other"], values="interchange"
    ).reindex(intervals.index)
    pool = complete(pairs.loc[:, pairs.columns.get_level_values(0).isin(REPORTERS)])
    inside = pool.loc[:, pool.columns.get_level_values(1).isin(REPORTERS)]
    exterior = pool.drop(columns=inside.columns)
    if pool.shape[1] != 21 or inside.shape[1] != 6:
        raise ValueError("changed three-area neighbor inventory")
    discrepancies = total - pool.T.groupby(level=0).sum().T
    frame = intervals.copy()
    frame["generation"] = generation.sum(axis=1)
    frame["demand"] = demand.sum(axis=1)
    frame["reported_out"] = total.sum(axis=1)
    frame["balance_error"] = frame.generation - frame.demand - frame.reported_out
    frame["uncancelled_internal"] = inside.sum(axis=1)
    frame["external_out"] = exterior.sum(axis=1)
    frame["total_minus_pairs"] = discrepancies.sum(axis=1)
    if not (
        frame.reported_out
        == frame.uncancelled_internal + frame.external_out + frame.total_minus_pairs
    ).all():
        raise ValueError("perimeter identity")
    frame["positive_external_reports"] = exterior.clip(lower=0).sum(axis=1)
    frame["negative_external_magnitude"] = -exterior.clip(upper=0).sum(axis=1)
    match = []
    for (a, b), series in pool.items():
        rev = -pairs[b, a]
        diff = series - rev
        match.append(
            dict(
                reporter=a,
                other=b,
                internal=b in REPORTERS,
                reporter_out_mwh=int(series.sum()),
                overlap_h=int(rev.count()),
                reporter_overlap_mwh=series[rev.notna()].sum(min_count=1),
                reverse_aligned_overlap_mwh=rev.sum(min_count=1),
                absolute_disagreement_mwh=diff.abs().sum(min_count=1),
            )
        )
    return frame.reset_index(), pd.DataFrame(match), discrepancies


def build(fetch=False):
    for name, h in PINS.items():
        if sha256((CACHE / name).read_bytes()).hexdigest() != h:
            raise ValueError(f"changed file {name}")
    ops, ties = src.load("operations", fetch), src.load("interchange", fetch)
    frame, pairs, differences = reconcile(ops, ties)
    result = {"state": state_account(), "source_comparison": compare_api(ops, ties)}
    result["pair_discrepancies_h"] = {
        k: int((v != 0).sum()) for k, v in differences.items()
    }
    for period, subset in [("july", frame), ("week", frame.loc[week_mask(frame)])]:
        result[period] = {
            "hours": len(subset),
            "mwh": {k: int(v) for k, v in subset.sum(numeric_only=True).items()},
            "max_abs_total_minus_pairs_mwh": int(subset.total_minus_pairs.abs().max()),
            "external_export_hours": int((subset.external_out > 0).sum()),
            "external_import_hours": int((subset.external_out < 0).sum()),
            "simultaneous_hours": int(
                (
                    (subset.positive_external_reports > 0)
                    & (subset.negative_external_magnitude > 0)
                ).sum()
            ),
        }
    hourly = frame.to_csv(index=False).encode()
    result["hourly_sha256"] = sha256(hourly).hexdigest()
    (src.ROOT / "three_area_hourly.csv").write_bytes(hourly)
    return result, pairs.to_csv(index=False, float_format="%.0f")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result, pairs = build(args.fetch)
    if args.verify:
        if (
            json.loads((HERE / "EXCHANGE.json").read_bytes()) != result
            or pairs.encode() != (HERE / "EXCHANGE.csv").read_bytes()
        ):
            raise ValueError("exchange inventory changed")
    print(json.dumps(result, indent=2, allow_nan=False))
    print(pairs, end="")
