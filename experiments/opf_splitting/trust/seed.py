"""Recover and retain the zero-proximal-call control under the early_001 options."""

from datetime import datetime, timezone
import json
from time import perf_counter

import cvxpy as cp
from cvxopf import (
    build_opf_multistep,
    extract_results,
    recover_socp_voltage,
    audit_socp_relaxation,
)
from tests.socp_matched import digest, json_value
from ..adaptive import report as replay
from ..correction import method
from ..correction.run import fingerprint, publish
from ..oracle import products, USABLE
from . import batch, fixed

SEED = batch.RESULTS / "seed_001"


def historical(case):
    return [
        json.loads((batch.history.SOURCE / f"{case}_{k}.json").read_text())["seed"]
        for k in batch.history.BUDGETS
    ]


def identity(kw, point, status, cost):
    w = products(method.voltage(point))
    return dict(
        input_sha256=digest(kw),
        start_sha256=digest([w.real, w.imag]),
        status=status,
        cost=float(cost),
    )


def match(case, info):
    return all(
        abs(prior["cost"] - info["cost"]) <= 1e-7
        and all(
            prior[k] == info[k]
            for k in (
                "input_sha256",
                "start_sha256",
                "status",
                "exact_products",
                "ac_feasible",
            )
        )
        for prior in historical(case)
    )


def reconstruct(build, kw, relaxed, status):
    audit = audit_socp_relaxation(build, relaxed)
    recovery = recover_socp_voltage(build, relaxed)
    if not recovery["available"]:
        return {"reason": recovery["reason"]}
    point = recovery["candidate"]
    checked = method.audit(build, kw, point)
    info = identity(kw, point, status, checked["cost"])
    return json_value(
        dict(
            info,
            point=point,
            exact_products=recovery["exact_product_recovery"],
            ac_feasible=recovery["ac_feasible"],
            relaxation_passed=audit["feasible"],
            audit=checked,
            cycle_rad=recovery["cycle_summary"]["maximum"],
            product_error=recovery["product_summary"]["maximum"],
        )
    )


def new(case):
    row = dict(case=case, started=datetime.now(timezone.utc).isoformat())
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = build_opf_multistep(**kw)
    ready = perf_counter()
    try:
        build.solve()
    except cp.error.SolverError as exc:
        row["exception"] = str(exc)
    solved = perf_counter()
    status = build.prob.status
    row.update(
        build_s=ready - start,
        solve_s=solved - ready,
        status=status,
        wall_s=solved - start,
    )
    if status not in USABLE or "exception" in row:
        return dict(row, outcome="solver_failure")
    result = extract_results(build)
    relaxed = {k: result[k] for k in (*method.DEVICE, "w", "W_re", "W_im")}
    recovered = recover_socp_voltage(build, relaxed)
    row["wall_s"] = perf_counter() - start
    info = reconstruct(build, kw, relaxed, status)
    native = build.preparation_evidence.native
    valid = (
        recovered["available"]
        and match(case, info)
        and abs(build.prob.value - info["cost"]) <= 1e-7
    )
    return json_value(
        dict(
            row,
            relaxed=relaxed,
            info=info,
            reported=build.prob.value,
            native={
                k: native[k]
                for k in (
                    "status",
                    "iterations",
                    "solve_time",
                    "absolute_gap",
                    "r_prim",
                    "r_dual",
                )
            },
            outcome="matched" if valid else "unmatched",
        )
    )


def settings(base):
    return batch.setup_for(
        base,
        {},
        [(c, 0, "seed") for c in batch.history.CASES],
        dict(formulation="socp", solver="default", history_abs=1e-7),
        [__file__],
    )


def source(path, case):
    record = path / f"{case}.json"
    row = json.loads(record.read_text())
    if (
        row["case"] != case
        or row["outcome"] != "matched"
        or not 0 < row["solve_s"] <= row["wall_s"]
    ):
        raise ValueError(f"Missing matching SOCP control: {case}")
    kw = batch.history.fixture(case)
    info = reconstruct(build_opf_multistep(**kw), kw, row["relaxed"], row["status"])
    replay.match(info, row["info"])
    if not match(case, info) or abs(info["cost"] - row["reported"]) > 1e-7:
        raise ValueError("Changed seed")
    return dict(
        call=0,
        source=fingerprint(record),
        candidate=digest(info["point"]),
        initial_s=row["wall_s"],
        origin=info["point"],
    )


def all_starts():
    base, cases, refs = batch.archived()
    prior = json.loads((SEED / "setup.json").read_text())
    now = settings(base)
    if prior["code"] != now["code"] or prior["base"]["hashes"] != now["base"]["hashes"]:
        raise ValueError("Changed SOCP inputs")
    base["seeds"] = fingerprint(SEED / "setup.json")
    for case in batch.history.CASES:
        cases[case, 0] = source(SEED, case)
    return base, cases, refs


def execute(path, resume):
    base, _, _ = batch.archived()
    if set(base["threads"].values()) != {"1"}:
        raise ValueError("Expected serial threads")
    if path.name == "trust_003":
        base, cases, _ = all_starts()
        seeds = {k: v for k, v in cases.items() if k[1] == 0}
        setup = batch.setup_for(
            base,
            seeds,
            [(*k, "wide64") for k in seeds],
            dict(r=0.064, limit=3),
            [__file__, fixed.__file__],
        )
        batch.execute(path, setup, seeds, fixed.experiment, resume)
        return
    if path != SEED:
        raise ValueError("Unexpected output")
    path.mkdir(exist_ok=resume)
    manifest = path / "setup.json"
    if resume:
        if json.loads(manifest.read_text()) != settings(base) or any(
            path.glob("*.started")
        ):
            raise ValueError("Changed source or interrupted control")
    else:
        publish(manifest, settings(base))
    for case in batch.history.CASES:
        dest = path / f"{case}.json"
        if not dest.exists():
            marker = dest.with_suffix(".started")
            marker.touch(exist_ok=False)
            row = new(case)
            marker.write_text(json.dumps(row, allow_nan=False) + "\n")
            marker.rename(dest)
            print(case, row["outcome"], round(row["wall_s"], 5), flush=True)
        source(path, case)


if __name__ == "__main__":
    execute(*batch.cli())
