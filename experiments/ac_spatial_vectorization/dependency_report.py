"""Read-only comparison of archived and new dependency-study receipts."""

from statistics import median

from . import dependency_cohorts as cohorts, dependency_study as design, run, study, study_binding, study_report


def _clock(row):
    return row["metrics"]["build_to_extraction_seconds"]


def _row(root, cohort, sample, invocations):
    row = dict(sample, cohort=cohort, session=None)
    if row.get("path"):
        directory = root / row["path"]
        path = directory.parent / "supervision.json"
        live = directory.parent / "launch.json"
        if live.exists():
            launch = run.read(live)["utc"]
            matching = [key for utc, key in invocations if utc <= launch]
            if matching:
                row["session"] = f"{cohort}/{matching[-1]}"
        if path.exists():
            supervision = run.read(path)
            row["worker_group_peak_rss_mib"] = supervision.get("peak_rss_mib")
        if row["disposition"] in run.WORKER_REPORTS:
            archive = run.check_publication(directory, "solve")
            row["audit"] = archive.get("audit")
    return row


def pair(root_a, a, root_b, b):
    """Never attribute a speedup to a mismatched, rejected, or unfinished pair."""
    dispositions = [r["disposition"] for r in (a, b)]
    row = dict(dispositions=dispositions, comparable=False, sessions=[a["session"], b["session"]],
               between_sessions=(a["session"] != b["session"]
                                 if a["session"] is not None and b["session"] is not None else None))
    if dispositions == ["accepted", "accepted"]:
        row.update(study_report.compare_accepted(
            run.check_publication(root_a / a["path"], "solve"),
            run.check_publication(root_b / b["path"], "solve"),
            study.MARGINS,
        ))
    return row


def comparisons(roots, cells):
    result = []
    pinned, upgraded = (design.work_matrix(side) for side in design.STACKS)
    identities = {u["id"]: u for u in upgraded}
    assert {u["id"] for u in pinned} <= identities.keys()
    paths = []
    for unit in upgraded:
        fixture, arm = unit["fixture"], unit["revision"]
        paths.append(("dependency", fixture, arm, "pinned", arm, "upgraded", arm, unit["repetitions"]))
        if arm == "combined":
            for stack in design.STACKS:
                paths.append(("assembly", fixture, arm, stack, "baseline", stack, arm, unit["repetitions"]))
    for axis, fixture, arm, stack_a, arm_a, stack_b, arm_b, repetitions in paths:
        rows = []
        pairs = []
        for i in repetitions:
            a, b = (cells[stack][f"{fixture}:{side}"][i] for stack, side in ((stack_a, arm_a), (stack_b, arm_b)))
            rows.append((a, b))
            pairs.append(pair(roots[a["cohort"]], a, roots[b["cohort"]], b))
        result.append(row := dict(axis=axis, fixture=fixture, arm=arm, baseline_stack=stack_a,
                                  candidate_stack=stack_b, repetitions=pairs,
                                  between_sessions=(
                                      any(item["between_sessions"] for item in pairs)
                                      if all(item["between_sessions"] is not None for item in pairs) else None
                                  )))
        if all(item["dispositions"] == ["accepted", "accepted"] for item in pairs):
            a, b = ([_clock(x[i]) for x in rows] for i in (0, 1))
            row["timing"] = study_report.timing(median(a), median(b), study.MARGINS)
            if len(repetitions) > 1:
                row["timing"].update(baseline_range_seconds=[min(a), max(a)],
                                     candidate_range_seconds=[min(b), max(b)])
            if all(item["comparable"] for item in pairs):
                row["baseline_over_candidate"] = median(a) / median(b)
    return result


def nominal_series(cells):
    """A completed series retains its own summary even without a matched pair."""
    series = {}
    for stack, groups in cells.items():
        series[stack] = {}
        for arm in study.ARMS:
            samples = groups[f"{study.PROBE}:{arm}"].values()
            accepted = [_clock(row) for row in samples if row["disposition"] == "accepted"]
            summary = dict(accepted=len(accepted), planned=len(samples))
            if len(accepted) == len(samples):
                summary.update(median_seconds=median(accepted),
                               range_seconds=[min(accepted), max(accepted)])
            series[stack][arm] = summary
    return series


def report(root):
    master = cohorts.comparison_binding(root)
    historical = cohorts.verify_history(master)
    cohorts_status = {stack: cohorts.cohort_status(root / stack) for stack in design.STACKS}
    old = study.status(historical)
    sessions = {"retained": historical, **{stack: root / stack for stack in design.STACKS}}
    invocations = {
        side: sorted((run.read(p)["utc"], p.parent.name) for p in path.glob("invocations/*/start.json"))
        for side, path in sessions.items()
    }
    cells = {stack: {} for stack in design.STACKS}
    admitted = master["historical"]["samples"]
    for stack, status in cohorts_status.items():
        for unit in design.work_matrix("upgraded"):
            group = unit["id"]
            if group in status["groups"]:
                session = stack
                raw = status["groups"][group]["repetitions"]
            else:
                session = "retained"
                raw = old["groups"][group]["repetitions"] if stack == "pinned" else {}
                if any(f"{group}:{i}" not in admitted for i in unit["repetitions"]):
                    raise ValueError(f"No retained admission receipt for {group}")
            cells[stack][group] = {
                i: _row(sessions[session], session, raw.get(i, {"disposition": "pending", "repetition": i}),
                        invocations[session])
                for i in unit["repetitions"]
            }
    bound = run.read(root / "pinned/binding.json")
    builders = {arm: {"revision": rev} for arm, rev in design.REVISIONS.items() if arm != "limits-only"}
    builders["limits-only"] = {
        "base_revision": design.REVISIONS["limits-only"],
        "thermal_helper_revision": design.REVISIONS["combined"],
        "derived_ac_problem_sha256": bound["source_hashes"]["limits-only"][study_binding.AC_FILE],
    }
    return dict(
        sessions={session: str(path) for session, path in sessions.items()},
        builders=builders,
        cohorts=cohorts_status,
        observations=cells,
        hour6047={stack: {arm: rows[f"{design.WINDOW}:{arm}"][1]["disposition"]
                          for arm in ("baseline", "combined")} for stack, rows in cells.items()},
        nominal_series=nominal_series(cells),
        comparisons=comparisons(sessions, cells),
        note="Time ratios across sessions are observations, not estimates of run-to-run variation.",
    )
