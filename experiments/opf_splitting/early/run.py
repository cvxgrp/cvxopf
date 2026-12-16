"""Fresh fixed-budget hybrid40 with unchanged local correction versus direct AC."""

import argparse
from datetime import datetime, timezone
import json
from time import perf_counter

import cvxpy as cp
import cyipopt
import numpy as np
from cvxopf import build_opf_multistep, extract_results
from tests.socp_matched import digest, json_value

from ..correction.method import DEVICE, LIMIT, SOLVER, TRUST, audit
from ..correction.run import evaluate as correct, fingerprint, publish
from ..hybrid.method import run as split
from ..networks.run import CASES, ROOT, NetworkOracle, fixture, setup
from ..oracle import USABLE

BUDGETS = (10, 20, 50, 100)


class FixedBudget(NetworkOracle):
    """Observe joint passes without stopping or losing the minimum-gap incumbent."""

    first_pass = None

    def record(self, w, r, **diagnostics):
        previous = self.best
        if super().record(w, r, **diagnostics):
            self.first_pass = self.first_pass or self.calls
            if previous is not None and previous["gap"] <= self.best["gap"]:
                self.best = previous
        self.passed = False
        return False


def order():
    arms = ("ipopt", *BUDGETS)
    for i, name in enumerate(CASES):
        k = i % len(arms)
        for arm in arms[k:] + arms[:k]:
            yield name, arm


def manifest():
    base = setup()
    del base["limit"]
    base["arms"] = {"hybrid40": base["arms"]["hybrid40"], "ipopt": "build.solve()"}
    for file in ("early/run.py", "correction/method.py", "correction/run.py"):
        base["sources"][file] = fingerprint(ROOT / file)
    return dict(
        base,
        order=[list(pair) for pair in order()],
        cyipopt=cyipopt.__version__,
        ipopt=list(cyipopt.IPOPT_VERSION),
        correction=dict(limit=LIMIT, trust=TRUST, options=SOLVER),
    )


def direct(kw, row):
    ac = build_opf_multistep(**dict(kw, formulation="ac"))
    start = perf_counter()
    try:
        ac.solve()
    except cp.error.SolverError as exc:
        row.update(
            solve_s=perf_counter() - start, exception=str(exc), outcome="solver_failure"
        )
        return
    row.update(
        solve_s=perf_counter() - start,
        status=ac.prob.status,
        solver=ac.prob.solver_stats.solver_name,
    )
    if row["solver"] != "IPOPT":
        raise ValueError("Wrong direct solver")
    if ac.prob.status not in USABLE:
        row["outcome"] = "solver_failure"
        return
    result = extract_results(ac)
    point = {k: result[k] for k in (*DEVICE, "Vm", "Va_deg")}
    if any(x is None or not np.isfinite(x).all() for x in point.values()):
        row["outcome"] = "unusable_primal"
        return
    row.update(candidate=point, solver_cost=result["objective"])
    row["initial_s"] = perf_counter() - row["begin"]
    check = audit(build_opf_multistep(**kw), kw, point)
    row.update(audit=check, outcome="passed" if check["passed"] else "miss")


def fixed(kw, row):
    oracle = None
    try:
        oracle = FixedBudget(kw, row["arm"])
        row["seed_s"] = perf_counter() - row["begin"]
        row["handoff"] = split(oracle, "hybrid40")
    except (cp.error.SolverError, RuntimeError, ValueError) as exc:
        if not (
            isinstance(exc, cp.error.SolverError)
            or str(exc).startswith("proximal solve ")
            or str(exc) == "Invalid penalty or non-Hermitian target"
        ):
            raise
        row.update(exception=str(exc), outcome="split_failure")
        return
    finally:
        if oracle is not None:
            row.update(
                seed=oracle.seed,
                trace=oracle.trace,
                calls=oracle.calls,
                first_pass=oracle.first_pass,
                best=oracle.best,
            )
    row["initial_s"] = perf_counter() - row["begin"]
    if oracle.calls != len(oracle.trace) or oracle.calls != row["arm"]:
        raise ValueError("Unexpected stopping point")
    point = oracle.best["audit"]["candidate"]
    result = correct(row["case"], dict(archive=digest(point), point=point))
    row.update(correction=result, outcome=result["steps"][-1]["outcome"])


def evaluate(name, arm):
    row = dict(case=name, arm=arm, started=datetime.now(timezone.utc).isoformat())
    row["begin"] = perf_counter()
    kw = fixture(name)
    (direct if arm == "ipopt" else fixed)(kw, row)
    row["total_s"] = perf_counter() - row.pop("begin")
    row["input"] = digest(kw)
    # A failed convex subproblem may have no finite native gap; preserve
    # the reported diagnostic without putting NaN/Infinity in JSON.
    for step in row.get("correction", {}).get("steps", []):
        native = step.get("native", {})
        for key, value in native.items():
            if isinstance(value, float) and not np.isfinite(value):
                native[key] = str(value)
    return json_value(row)


def execute(path, resume=False):
    config = manifest()
    if set(config["threads"].values()) != {"1"}:
        raise ValueError("Expected one thread per backend")
    path.mkdir(exist_ok=resume)
    setup_path = path / "setup.json"
    if resume:
        if json.loads(setup_path.read_text()) != config or any(path.glob("*.started")):
            raise ValueError("Changed setup or interrupted attempt; inspect run")
    else:
        publish(setup_path, config)
    for i, (name, arm) in enumerate(order(), 1):
        dest = path / f"{name}_{arm}.json"
        if dest.exists():
            row = json.loads(dest.read_text())
        else:
            marker = dest.with_suffix(".started")
            marker.touch(exist_ok=False)
            row = evaluate(name, arm)
            marker.write_text(json.dumps(row, allow_nan=False) + "\n")
            marker.rename(dest)
        if (row["case"], row["arm"], row["input"]) != (
            name,
            arm,
            config["inputs"][name],
        ):
            raise ValueError("Mismatched arm")
        print(
            i,
            name,
            arm,
            row["outcome"],
            len(row.get("correction", {}).get("steps", [])),
            round(row["total_s"], 4),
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
