"""Serial matched two-policy screen. Keep previous solver sources and records intact."""

import argparse
from hashlib import sha256
import json
import subprocess
from time import perf_counter
import traceback

import cvxpy as cp
import numpy as np

from cvxopf import build_opf_multistep, recover_socp_voltage
from tests.socp_matched import digest
from ..hybrid.method import ARMS, run
from ..hybrid.run import ROOT, setup as previous_setup
from ..oracle import Oracle, USABLE, products
from .cases import CASES, fixture

METHODS = ("broyden", "hybrid40")


class NetworkOracle(Oracle):
    """Initialize the original oracle with arbitrary grids rather than its two fixed fixtures."""

    def __init__(self, kw, limit):
        self.calls, self.limit = 0, limit
        self.trace, self.graphs = [], {}
        self.passed = False
        self.best = self.physical = None
        self.build = b = build_opf_multistep(**kw)
        b.solve()
        if b.prob.status not in USABLE:
            raise cp.error.SolverError(f"seed: {b.prob.status}")
        recovered = recover_socp_voltage(b)
        v = recovered["candidate"]
        if v is None:
            raise cp.error.SolverError(recovered["reason"])
        self.start = products(v["Vm"] * np.exp(1j * np.deg2rad(v["Va_deg"])))
        self.seed = dict(
            input_sha256=digest(kw),
            status=b.prob.status,
            cost=b.prob.value,
            native_seconds=b.prob.solver_stats.solve_time,
            ac_feasible=recovered["ac_feasible"],
            exact_products=recovered["exact_product_recovery"],
            start_sha256=digest([self.start.real, self.start.imag]),
        )
        self.i, self.j = b.data["voltage_product_pairs"].T
        self.h = np.arange(b.data["nb"])
        self.x = cp.vstack([b.variables[k] for k in ("w", "W_re", "W_im")])
        self.target = cp.Parameter(self.x.shape)
        weights = np.sqrt(np.r_[np.ones(len(self.h)), np.full(2 * len(self.i), 2.0)])
        self.economic = b.prob.objective.expr
        self.distance2 = cp.sum_squares(
            cp.multiply(weights[:, None], self.x - self.target)
        )

    def record(self, w, r, **diagnostics):
        done = super().record(w, r, **diagnostics)
        # Preserve a physical incumbent independently of the strict gap decision.
        point = self.best
        if (
            point["call"] == self.calls
            and point["ac_feasible"]
            and (self.physical is None or point["gap"] < self.physical["gap"])
        ):
            self.physical = point
        return done


def setup():
    settings = previous_setup()
    settings.update(
        inputs={name: digest(fixture(name)) for name in CASES},
        arms={m: list(ARMS[m]) for m in METHODS},
    )
    for file in ("networks/run.py", "networks/cases.py"):
        settings["sources"][file] = sha256((ROOT / file).read_bytes()).hexdigest()
    repo = ROOT.parents[1]
    sources = [
        *sorted((repo / "src/cvxopf").rglob("*.py")),
        repo / "tests/socp_matched.py",
        repo / "experiments/numerical_preparation/fixture.py",
    ]
    settings["model_sha256"] = digest(
        {str(f.relative_to(repo)): sha256(f.read_bytes()).hexdigest() for f in sources}
    )
    settings["revision"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo, text=True
    ).strip()
    return settings


def evaluate(case, method, limit):
    start = perf_counter()
    oracle = None
    row = dict(
        case=case,
        method=method,
        handoff=None,
        calls=0,
        trace=[],
        best=None,
        physical=None,
    )
    try:
        oracle = NetworkOracle(fixture(case), limit)
        row.update(seed=oracle.seed, initialization_seconds=perf_counter() - start)
        row["handoff"] = run(oracle, method)
        if len(oracle.trace) != oracle.calls or not (
            oracle.passed or oracle.calls == limit
        ):
            raise RuntimeError("Premature exit or missing calls")
        row["outcome"] = "passed" if oracle.passed else "budget"
    except (Exception, KeyboardInterrupt) as exc:
        numerical = isinstance(exc, cp.error.SolverError) or str(exc).startswith(
            "proximal solve "
        )
        row.update(
            outcome="solver_error" if numerical else "stopped",
            exception=traceback.format_exc(),
        )
    row["wall_seconds"] = perf_counter() - start
    if oracle is not None:
        row.update(
            calls=oracle.calls,
            trace=oracle.trace,
            best=oracle.best,
            physical=oracle.physical,
            inaccurate=sum(t["status"] == "optimal_inaccurate" for t in oracle.trace),
            native_prox_seconds=sum(t["native_seconds"] for t in oracle.trace),
        )
    return row


def execute(path, resume=False):
    settings = setup()
    path.mkdir(parents=True, exist_ok=resume)
    manifest = path / "setup.json"
    if resume:
        if json.loads(manifest.read_text()) != settings:
            raise ValueError("Different setup")
    else:
        manifest.write_text(json.dumps(settings, indent=2) + "\n")
    for idx, case in enumerate(CASES):
        seed = None
        for method in METHODS if idx % 2 == 0 else METHODS[::-1]:
            dest = path / f"{case}_{method}.json"
            if resume and dest.exists():
                row = json.loads(dest.read_text())
            else:
                pending = dest.with_suffix(".started")
                pending.touch(exist_ok=False)
                print("Starting", case, method, flush=True)
                row = evaluate(case, method, settings["limit"])
                pending.write_text(json.dumps(row, allow_nan=False) + "\n")
                pending.rename(dest)
            if (row["case"], row["method"]) != (case, method):
                raise ValueError("Wrong arm")
            if row["outcome"] == "stopped":
                raise RuntimeError(row["exception"])
            if "seed" in row:
                if row["seed"]["input_sha256"] != settings["inputs"][case]:
                    raise ValueError("Changed input")
                if seed and seed != row["seed"]["start_sha256"]:
                    raise ValueError("Mismatched SOCP starts")
                seed = row["seed"]["start_sha256"]
            print(
                case,
                method,
                row["outcome"],
                row["calls"],
                "gap",
                (row["best"] or {}).get("gap"),
                "any audited physical pass",
                row["physical"] is not None,
                "switch",
                (row["handoff"] or {}).get("after"),
                f"{row['wall_seconds']:.2f}s",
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
