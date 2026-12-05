"""Paired scientific comparison; never rerun an optimizer to fill missing data."""

from statistics import median

import numpy as np

from . import run, study


TRAJECTORIES = ("Pg", "Qg", "Vm", "Va_deg", "b", "b_q", "soc", "p_nd", "q_nd", "p_load_shed",
                "p_load_served", "curtailment", "p_net", "q_net", "branch_s_from", "branch_s_to")


def timing(a, b, margins):
    delta = b - a
    cutoff = max(margins["wall_abs"], margins["wall_rel"] * a)
    return dict(baseline_seconds=a, candidate_seconds=b, delta_seconds=delta,
                regression_margin_seconds=cutoff, observed_regression=delta > cutoff)


def comparison(root, baseline, other, margins):
    dispositions = [x.get("disposition", "pending") for x in (baseline, other)]
    if dispositions != ["accepted", "accepted"]:
        return dict(dispositions=dispositions, comparable=False)
    reference, variant = [run.check_publication(root / x["path"], "solve") for x in (baseline, other)]
    return compare_accepted(reference, variant, margins)


def compare_accepted(reference, variant, margins):
    pair = dict(dispositions=["accepted", "accepted"], comparable=False)
    a, b = reference["metrics"], variant["metrics"]
    if any(a[k] != b[k] for k in ("start_sha256", "common_coordinates_sha256", "native_options_sha256")):
        pair["reason"] = "Starts or effective native options differ"
        return pair
    return compare_physical_results(reference, variant, margins)


def compare_physical_results(reference, variant, margins):
    """Compare accepted outcomes after the caller verifies its pairing contract."""
    pair = dict(dispositions=["accepted", "accepted"], comparable=False)
    a, b = reference["metrics"], variant["metrics"]
    cost = b["operating_cost"] - a["operating_cost"]
    cost_limit = margins["cost_abs"] + margins["cost_rel"] * abs(a["operating_cost"])
    ens = None
    if (a["ens_mwh"] is None) != (b["ens_mwh"] is None):
        raise ValueError("Accepted pairs disagree about availability of ENS")
    if a["ens_mwh"] is not None:
        ens = b["ens_mwh"] - a["ens_mwh"]
    ens_limit = None if ens is None else margins["ens_abs"] + margins["ens_rel"] * a["ens_mwh"]
    deltas = {}
    for name in TRAJECTORIES:
        x, y = [r["result"].get(name) for r in (reference, variant)]
        if (x is None) != (y is None):
            raise ValueError(f"Accepted result channel disappeared: {name}")
        if x is not None:
            x, y = np.asarray(x), np.asarray(y)
            if x.shape != y.shape:
                raise ValueError(f"Accepted result shape changed: {name}")
            deltas[name] = float(np.max(np.abs(y - x), initial=0.))
    cost_ok = abs(cost) <= cost_limit
    ens_ok = ens is None or abs(ens) <= ens_limit
    pair.update(comparable=cost_ok and ens_ok,
                total_objective_delta=b["physical_objective"] - a["physical_objective"],
                operating_cost_delta=cost, operating_cost_margin=cost_limit, within_cost_margin=cost_ok,
                ens_delta_mwh=ens, ens_margin_mwh=ens_limit, within_ens_margin=None if ens is None else ens_ok,
                trajectory_max_abs_differences=deltas)
    return pair


def incorporate(root, state):
    margins = run.read(root / "binding.json")["margins"]
    comparisons, series = [], {}
    groups = state["groups"]

    for attempt in state["attempts"]:
        for item in attempt["observations"]:
            if item["disposition"] in run.WORKER_REPORTS:
                archive = run.check_publication(root / item["path"], "solve")
                item["audit"] = archive.get("audit")

    for key, group in groups.items():
        unit = group["unit"]
        fixture, side = unit["fixture"], unit["revision"]
        probe = fixture == study.PROBE
        repetitions = group["repetitions"]
        if probe:
            times = [r["metrics"]["build_to_extraction_seconds"] for r in repetitions.values()
                     if r["disposition"] == "accepted"]
            series[side] = dict(accepted=len(times), planned=3)
            if len(times) == 3:
                series[side].update(median_seconds=median(times), range_seconds=[min(times), max(times)])
        if side == "baseline":
            continue
        baseline = groups[f"{fixture}:baseline"]["repetitions"]
        pairs = [comparison(root, baseline.get(i, {}), repetitions.get(i, {}), margins)
                 for i in unit["repetitions"]]
        row = dict(fixture=fixture, candidate=side, repetitions=pairs)
        if probe:
            # Stability/margin are evaluated on the complete accepted series;
            # individual probe samples remain visible even if the series is not complete.
            if all(p["dispositions"] == ["accepted", "accepted"] for p in pairs):
                a, b = (median(items[i]["metrics"]["build_to_extraction_seconds"] for i in unit["repetitions"])
                        for items in (baseline, repetitions))
                row["timing"] = timing(a, b, margins)
                if side == "combined" and all(p["comparable"] for p in pairs):
                    row["baseline_over_candidate"] = a / b
        elif pairs[0]["dispositions"] == ["accepted", "accepted"]:
            a, b = (items[1]["metrics"]["build_to_extraction_seconds"] for items in (baseline, repetitions))
            row["timing"] = timing(a, b, margins)
            if pairs[0]["comparable"]:
                row["baseline_over_candidate"] = a / b
        comparisons.append(row)
    state.update(probe_series=series, paired_results=comparisons)
