"""Serial local correction replays; no seed, splitting or direct AC solve."""

import argparse
from datetime import datetime, timezone
import json
from time import perf_counter

import numpy as np
from cvxopf import build_opf_multistep
from tests.socp_matched import digest, json_value

from ..correction import method
from ..correction.run import fingerprint, publish, step
from ..early.report import report as replay_early, selected
from ..early.run import BUDGETS, CASES, ROOT, fixture, manifest as early_manifest
from .geometry import lower_bound

SOURCE = ROOT / "results/early_001"
POLICIES = ("wide", "expand", "screened")
RADII = (0.001, 0.002, 0.004, 0.008, 0.016)
EPS = 1e-10


def order():
    for i, case in enumerate(CASES):
        for j, budget in enumerate(BUDGETS):
            start = (i + j) % len(POLICIES)
            for policy in POLICIES[start:] + POLICIES[:start]:
                yield case, budget, policy


def prepare():
    """Admit all historical inputs and reference results before comparing policies."""
    historical = replay_early(SOURCE)
    if len(historical) != len(CASES) * (1 + len(BUDGETS)):
        raise ValueError("Incomplete comparison")
    references = {}
    cases = {}
    hashes = {"setup.json": fingerprint(SOURCE / "setup.json")}
    for summary in historical:
        case, arm = summary["case"], summary["arm"]
        name = f"{case}_{arm}.json"
        path = SOURCE / name
        hashes[name] = fingerprint(path)
        if arm == "ipopt":
            if summary["outcome"] != "passed":
                raise ValueError("Missing matched reference")
            references[case] = summary
        else:
            row = json.loads(path.read_text())
            src = selected(row)
            cases[case, arm] = dict(
                origin=src["point"],
                call=src["call"],
                candidate=digest(src["point"]),
                source=hashes[name],
                initial_s=row["initial_s"],
                fixed=summary,
                fixed_correction_s=row["correction"]["wall_s"],
            )
    now = early_manifest()
    for path in (
        "adaptive/run.py",
        "adaptive/geometry.py",
        "correction/report.py",
        "early/report.py",
        "hybrid/report.py",
    ):
        now["sources"][path] = fingerprint(ROOT / path)
    setup = dict(
        source=SOURCE.name,
        hashes=hashes,
        execution={
            k: now[k]
            for k in (
                "revision",
                "sources",
                "model_sha256",
                "inputs",
                "threads",
                "machine",
                "python",
                "cvxpy",
                "numpy",
                "clarabel",
            )
        },
        solver=method.SOLVER,
        limit=method.LIMIT,
        radii=list(RADII),
        screen_eps=EPS,
        order=list(map(list, order())),
    )
    return setup, cases, references


def initial_radius(policy, bound):
    if policy == "wide":
        return RADII[-1]
    if policy == "expand":
        return RADII[0]
    if policy != "screened" or not np.isfinite(bound) or bound < 0:
        raise ValueError("Invalid policy or bound")
    return next((r for r in RADII if r + EPS >= bound), RADII[-1])


def infeasible(record):
    return (
        record["outcome"] == "solver_failure"
        and "exception" not in record
        and record.get("status") == "infeasible"
        and record.get("native", {}).get("status") == "PrimalInfeasible"
    )


def trial(radius, build, kw, center, origin):
    # The archived model reads this scalar when building the constraints.
    # Confine the override to one call in the single-threaded experiment.
    previous = method.TRUST
    try:
        method.TRUST = radius
        result = step(build, kw, center, origin)
    finally:
        method.TRUST = previous
    for key, value in result.get("native", {}).items():
        if isinstance(value, float) and not np.isfinite(value):
            result["native"][key] = str(value)
    return result


def correct(policy, build, kw, origin, bound):
    radius = initial_radius(policy, bound)
    attempts = []
    center = origin
    updates = 0
    while updates < method.LIMIT:
        result = trial(radius, build, kw, center, origin)
        attempts.append(dict(radius=radius, center=updates, **result))
        if infeasible(result) and policy != "wide" and radius < RADII[-1]:
            radius *= 2
            continue
        if result["outcome"] != "miss":
            break
        updates += 1
        center = result["candidate"]
    return attempts


def evaluate(case, budget, policy, src):
    timestamp = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = fixture(case)
    build = build_opf_multistep(**kw)
    origin = src["origin"]
    initial = method.audit(build, kw, origin)
    ready = perf_counter()
    screen = lower_bound(kw, origin) if policy == "screened" else None
    screen_s = perf_counter() - ready
    attempts = correct(
        policy, build, kw, origin, screen["lower_pu"] if screen else None
    )
    return json_value(
        dict(
            case=case,
            budget=budget,
            policy=policy,
            source=src["source"],
            call=src["call"],
            candidate=src["candidate"],
            initial=initial,
            screen=screen,
            screen_s=screen_s,
            attempts=attempts,
            started=timestamp,
            setup_s=ready - start,
            wall_s=perf_counter() - start,
        )
    )


def validate(row, key, src):
    if (row["case"], row["budget"], row["policy"]) != key or any(
        row[k] != src[k] for k in ("source", "call", "candidate")
    ):
        raise ValueError("Wrong starting point or trial")
    if not 1 <= len(row["attempts"]) <= method.LIMIT + len(RADII) - 1:
        raise ValueError("Wrong trial length")
    last = row["attempts"][-1]
    if last["outcome"] == "miss" and last["center"] + 1 != method.LIMIT:
        raise ValueError("Unfinished correction")
    if last["outcome"] == "passed" and not last["audit"]["passed"]:
        raise ValueError("Missing AC pass")
    if infeasible(last) and last["radius"] < RADII[-1]:
        raise ValueError("Unfinished expansion")


def execute(path, resume=False):
    setup, cases, _ = prepare()
    if set(setup["execution"]["threads"].values()) != {"1"} or method.TRUST != RADII[0]:
        raise ValueError("Expected serial numerical environment and original trust box")
    path.mkdir(exist_ok=resume)
    manifest = path / "setup.json"
    if resume:
        if json.loads(manifest.read_text()) != setup or any(path.glob("*.started")):
            raise ValueError(
                "Changed setup or interrupted trial; inspect before resuming"
            )
    else:
        publish(manifest, setup)
    for i, key in enumerate(order(), 1):
        case, budget, policy = key
        src = cases[case, budget]
        dest = path / f"{case}_{budget}_{policy}.json"
        if dest.exists():
            validate(json.loads(dest.read_text()), key, src)
            continue
        marker = dest.with_suffix(".started")
        marker.touch(exist_ok=False)
        row = evaluate(*key, src)
        validate(row, key, src)
        marker.write_text(json.dumps(row, allow_nan=False, indent=2) + "\n")
        marker.rename(dest)
        steps = row["attempts"]
        if i % 3 == 0 or len(steps) > 1 or steps[-1]["outcome"] != "passed":
            print(
                f"{i}/{len(setup['order'])}",
                *key,
                len(steps),
                steps[-1]["radius"],
                steps[-1]["outcome"],
                round(row["wall_s"], 4),
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not args.run_id.isidentifier():
        parser.error("Choose a simple run ID")
    execute(ROOT / "results" / args.run_id, args.resume)
