"""Small serial screen. Run as a module from the CVXOPF root."""

import argparse
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import platform
from time import perf_counter
import traceback

import clarabel
import cvxpy
import numpy as np

from .broyden.method import run as broyden
from .controls import dr
from .oracle import GAP, OPTIONS, SCALE, Oracle
from .projected_alm.method import run as projected_alm
from .proximal_distance.method import run as proximal_distance

HERE = Path(__file__).resolve().parent
METHODS = dict(
    dr=dr,
    anderson=partial(dr, accelerate=True),
    broyden=broyden,
    proximal_distance=proximal_distance,
    projected_alm=projected_alm,
)


def compare(case, name):
    start = perf_counter()
    out = dict(case=case, method=name)
    oracle = None
    try:
        oracle = Oracle(case)
        out.update(seed=oracle.seed, initialization_seconds=perf_counter() - start)
        METHODS[name](oracle, oracle.start)
        if len(oracle.trace) != oracle.calls or not (
            oracle.passed or oracle.calls == oracle.limit
        ):
            raise RuntimeError("Incomplete trace or unexpected early exit")
        out["outcome"] = "passed" if oracle.passed else "budget"
    except Exception:
        out.update(outcome="error", exception=traceback.format_exc())
    out["wall_seconds"] = perf_counter() - start
    if oracle is not None:
        out.update(
            calls=oracle.calls,
            best=oracle.best,
            trace=oracle.trace,
            inaccurate=sum(r["status"] == "optimal_inaccurate" for r in oracle.trace),
            native_prox_seconds=sum(r["native_seconds"] for r in oracle.trace),
        )
    return out


def main(run_id):
    if not run_id.isidentifier():
        raise ValueError("Use a new simple run name")
    path = HERE / "results" / run_id
    path.mkdir(parents=True)
    sources = [HERE / f for f in ("compare.py", "oracle.py", "controls.py")]
    sources.extend(sorted(HERE.glob("*/method.py")))
    setup = dict(
        sources={
            str(f.relative_to(HERE)): sha256(f.read_bytes()).hexdigest()
            for f in sources
        },
        python=platform.python_version(),
        machine=platform.machine(),
        cvxpy=cvxpy.__version__,
        clarabel=clarabel.__version__,
        numpy=np.__version__,
        options=OPTIONS,
        cost_scale=SCALE,
        gap=GAP,
    )
    (path / "setup.json").write_text(json.dumps(setup, indent=2) + "\n")
    errors = []
    for case in ("base", "stress"):
        seed = None
        for name in METHODS:
            row = compare(case, name)
            (path / f"{case}_{name}.json").write_text(
                json.dumps(row, allow_nan=False) + "\n"
            )
            if row["outcome"] == "error":
                print(row["exception"], flush=True)
                errors.append((case, name))
                continue
            identity = tuple(row["seed"][k] for k in ("input_sha256", "start_sha256"))
            if seed is not None and identity != seed:
                raise ValueError("Seed or input drift across methods")
            seed = identity
            best = row["best"]
            print(
                case,
                name,
                row["outcome"],
                row["calls"],
                "best",
                best["call"],
                f"gap={best['gap']:.4g}",
                "AC",
                best["ac_feasible"],
                f"cost={best['cost']:.6f}",
                f"wall={row['wall_seconds']:.2f}s",
                flush=True,
            )
    if errors:
        raise SystemExit(f"Failed solves retained: {errors}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    main(parser.parse_args().run_id)
