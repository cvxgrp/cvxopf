"""Fresh serial comparison with one durable result per short arm."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from time import perf_counter
import traceback

import clarabel
import cvxpy
import numpy as np

from tests.socp_matched import digest
from ..oracle import GAP, OPTIONS, SCALE, Oracle, fixture
from .method import ARMS, run

ROOT = Path(__file__).resolve().parents[1]
CASES = ("base", "stress")
THREADS = (
    "OPENBLAS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "OMP_NUM_THREADS",
    "RAYON_NUM_THREADS",
)


def setup():
    sources = [
        "hybrid/method.py",
        "hybrid/run.py",
        "oracle.py",
        "controls.py",
        "broyden/method.py",
    ]
    return dict(
        sources={
            name: sha256((ROOT / name).read_bytes()).hexdigest() for name in sources
        },
        inputs={case: digest(fixture(case)) for case in CASES},
        arms={name: list(values) for name, values in ARMS.items()},
        python=platform.python_version(),
        machine=platform.machine(),
        numpy=np.__version__,
        clarabel=clarabel.__version__,
        cvxpy=cvxpy.__version__,
        threads={key: os.getenv(key) for key in THREADS},
        limit=1000,
        gap=GAP,
        options=OPTIONS,
        cost_scale=SCALE,
    )


def evaluate(case, arm):
    started = perf_counter()
    oracle = None
    row = dict(case=case, method=arm)
    try:
        oracle = Oracle(case)
        row.update(seed=oracle.seed, initialization_seconds=perf_counter() - started)
        row["handoff"] = run(oracle, arm)
        if len(oracle.trace) != oracle.calls or not (
            oracle.passed or oracle.calls == oracle.limit
        ):
            raise RuntimeError("Missing calls or premature exit")
        row["outcome"] = "passed" if oracle.passed else "budget"
    except (Exception, KeyboardInterrupt):
        row.update(outcome="error", exception=traceback.format_exc())
    row["wall_seconds"] = perf_counter() - started
    if oracle is not None:
        row.update(
            calls=oracle.calls,
            best=oracle.best,
            trace=oracle.trace,
            inaccurate=sum(t["status"] == "optimal_inaccurate" for t in oracle.trace),
            native_prox_seconds=sum(t["native_seconds"] for t in oracle.trace),
        )
    return row


def execute(path, resume=False):
    config = setup()
    path.mkdir(parents=True, exist_ok=resume)
    manifest = path / "setup.json"
    if resume:
        if json.loads(manifest.read_text()) != config:
            raise ValueError("Different setup; use a new run name")
    else:
        manifest.write_text(json.dumps(config, indent=2) + "\n")
    for case in CASES:
        seed = None
        for arm in ARMS:
            dest = path / f"{case}_{arm}.json"
            if resume and dest.exists():
                row = json.loads(dest.read_text())
            else:
                print("Starting", case, arm, flush=True)
                pending = dest.with_suffix(".started")
                # Exclusive sentinel prevents accidentally retrying an interrupted arm.
                pending.touch(exist_ok=False)
                row = evaluate(case, arm)
                pending.write_text(json.dumps(row, allow_nan=False) + "\n")
                pending.rename(dest)
            if row["outcome"] == "error":
                raise RuntimeError(row["exception"])
            if (row["case"], row["method"]) != (case, arm) or row["seed"][
                "input_sha256"
            ] != config["inputs"][case]:
                raise ValueError(f"Unexpected arm or input: {dest}")
            start = row["seed"]["start_sha256"]
            if seed is not None and seed != start:
                raise ValueError("Unequal SOCP starts")
            seed = start
            print(
                case,
                arm,
                row["outcome"],
                row["calls"],
                "best",
                row["best"]["call"],
                f"gap={row['best']['gap']:.5g}",
                f"wall={row['wall_seconds']:.2f}s",
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not args.run_id.isidentifier():
        parser.error("Use a simple run name")
    execute(ROOT / "results" / args.run_id, args.resume)
