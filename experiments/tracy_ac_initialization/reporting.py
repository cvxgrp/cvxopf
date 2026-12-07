"""Reconstruct the neutral-day and endpoint comparisons from published receipts."""

from collections import Counter
from statistics import mean, median

from experiments.ac_spatial_vectorization import socp_start_study

from . import fixtures, runner


def saving(row):
    if row.get("pair", {}).get("comparable"):
        return -row["pair"]["timing"]["delta_seconds"]
    return None


def neutral_summary(rows, eligible):
    comparable = [row for row in rows if saving(row) is not None]
    seconds = [saving(row) for row in comparable]
    by_month = {str(row["design"]["month"]): saving(row) for row in comparable}
    missing = [int(month) for month in eligible if month not in by_month]
    one_accepted = [dict(date=row["design"]["date"], policy=key,
                         other_disposition=row[other]["disposition"], other_reason=row[other].get("reason"))
                    for row in rows for key, other in (("ordinary", "seeded"), ("seeded", "ordinary"))
                    if row[key]["disposition"] == "accepted" and row[other]["disposition"] != "accepted"]
    # A terminal not_run for seeded AC means the SOCP-first workflow was
    # attempted and could not supply a usable seed. Pending is not a loss.
    scientific = {"native_rejection", "audit_rejection", "wall_limit", "rss_limit", "not_run"}
    summary = dict(
        comparison_dates=len(comparable), selected_dates=len(rows),
        missing_months=missing, missing_dates=[dict(date=row["design"]["date"], ordinary=row["ordinary"]["disposition"],
                                                seeded=row["seeded"]["disposition"],
                                                reason="outside_cost_or_ens_margin" if "pair" in row else None)
                                             for row in rows if saving(row) is None],
        policy_outcomes={key: dict(Counter(row[key]["disposition"] for row in rows))
                         for key in ("ordinary", "seeded")},
        accepted_by_one_policy=[row for row in one_accepted if row["other_disposition"] in scientific],
        accepted_with_incomplete_counterpart=[row for row in one_accepted if row["other_disposition"] not in scientific],
        conditional_mean_seconds=mean(seconds) if seconds else None,
        conditional_median_seconds=median(seconds) if seconds else None,
        weighted_mean_seconds=None, weighted_without_largest_saving_contribution_seconds=None,
        flagged_slowdowns=[row["design"]["date"] for row in comparable if row["pair"]["timing"]["observed_regression"]],
        slowest_dates={key: [row["design"]["date"] for row in sorted(
            comparable, key=lambda row: row["pair"]["timing"][key], reverse=True)[:3]]
                       for key in ("baseline_seconds", "candidate_seconds")},
    )
    if seconds:
        biggest = max(comparable, key=saving)
        summary.update(largest_saving_date=biggest["design"]["date"], largest_saving_seconds=saving(biggest),
                       conditional_mean_without_largest_saving_seconds=(
                           mean(saving(row) for row in comparable if row is not biggest) if len(seconds) > 1 else None))
        if not missing:
            population = sum(map(len, eligible.values()))
            weighted = sum(by_month[m] * len(days) for m, days in eligible.items()) / population
            summary["weighted_mean_seconds"] = weighted
            # A sensitivity display: zero this contribution, not a replacement
            # observation or a second estimate of the population mean.
            summary["weighted_without_largest_saving_contribution_seconds"] = (
                weighted - saving(biggest) * len(eligible[str(biggest["design"]["month"])]) / population)
    return summary


def contrasts(cells):
    fixed_initial = [("low-low", "low-high"), ("high-low", "high-high")]
    fixed_terminal = [("low-low", "high-low"), ("low-high", "high-high")]
    items = []
    for varied, pairs in (("terminal", fixed_initial), ("initial", fixed_terminal)):
        for a, b in pairs:
            x, y = saving(cells[a]), saving(cells[b])
            items.append(dict(varied=varied, lower=a, upper=b, lower_saving_seconds=x, upper_saving_seconds=y,
                              saving_change_seconds=None if x is None or y is None else y - x,
                              faster_start_switched=None if not x or not y else (x > 0) != (y > 0)))
    return items


def report(root):
    _, sampling, pairs = runner.read_batch(root)
    state = runner.status(root)
    rows = socp_start_study.comparison_rows(root, state, [p["id"] for p in pairs])
    by_id = {}
    by_date = {}
    neutral = []
    repeats = []
    for design, row in zip(pairs, rows, strict=True):
        row["design"] = design
        if state["outcome"] and state["outcome"]["outcome"] == "budget_exhausted":
            for key in ("ordinary", "donor", "seeded"):
                if row[key]["disposition"] == "pending":
                    row[key]["reason"] = "batch_budget_exhausted"
        row["seconds_saved"] = saving(row)
        row["all_attempt_worker_seconds"] = dict.fromkeys(("ordinary", "socp_first"), 0.)
        by_id[design["id"]] = row
        if design["cell"] == "neutral":
            neutral.append(row)
        elif design["cell"] == "repeat":
            repeats.append(dict(original=design["repeat_of"], repeat=design["id"],
                                original_timing=by_id[design["repeat_of"]].get("pair", {}).get("timing"),
                                repeat_timing=row.get("pair", {}).get("timing")))
        else:
            by_date.setdefault(design["date"], {})[design["cell"]] = row
    for attempt in state["attempts"]:
        key = "ordinary" if attempt["phase"] == "solve" else "socp_first"
        by_id[attempt["fixture"]]["all_attempt_worker_seconds"][key] += attempt.get("worker_seconds", 0.)

    diagnostic_days = {}
    for date, cells in by_date.items():
        seconds = [saving(cells[cell]) for cell in fixtures.CELLS]
        diagnostic_days[date] = dict(
            neutral_anchor=by_id[f"{date}:neutral"]["seconds_saved"],
            cells={cell: {key: row[key]["disposition"] for key in ("ordinary", "seeded")} |
                   dict(seconds_saved=row["seconds_saved"]) for cell, row in cells.items()},
            contrasts=contrasts(cells),
            uniform_endpoint_mean_seconds=None if None in seconds else mean(seconds),
        )
    observed = [r["uniform_endpoint_mean_seconds"] for r in diagnostic_days.values()
                if r["uniform_endpoint_mean_seconds"] is not None]
    return dict(state=state, comparison=rows,
                neutral=neutral_summary(neutral, sampling["eligible"]), repeats=repeats,
                endpoint_days=diagnostic_days, complete_endpoint_days=len(observed),
                conditional_endpoint_day_mean_seconds=mean(observed) if observed else None)


def plot_endpoints(report, path):
    """Plot only physics-comparable pairs; their dispositions remain in the report."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(5.8, 3.6), layout="constrained")
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    for date in report["endpoint_days"]:
        points = [(r["design"]["v"] - r["design"]["u"], r["seconds_saved"])
                  for r in report["comparison"] if r["design"]["date"] == date
                  and r["design"]["cell"] in fixtures.CELLS and r["seconds_saved"] is not None]
        if points:
            ax.scatter(*zip(*points, strict=True), label=date)
    ax.axhline(0, color=".5", linewidth=.8)
    ax.set(xlabel="Terminal minus initial state-of-charge fraction", ylabel="Seconds saved by SOCP-first")
    if ax.collections:
        ax.legend(frameon=False)
    fig.savefig(path, dpi=180)
