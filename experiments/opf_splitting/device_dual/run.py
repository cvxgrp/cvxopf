"""Small serial comparison; replay uses saved witnesses, never a solver."""

import argparse
from dataclasses import asdict
from fractions import Fraction as F
import importlib.metadata as md
import os
from pathlib import Path
import subprocess
from time import perf_counter
import warnings

import cvxpy as cp

from ..az_certificate import run as lab
from . import cases, cones

OPTIONS = dict(
    solver="CLARABEL",
    max_threads=1,
    max_iter=200,
    tol_gap_abs=1e-10,
    tol_gap_rel=1e-10,
    tol_feas=1e-10,
)
NUM_TOL = 1e-5
PROOF_TOL = F(1, 10000)
HERE = Path(__file__).resolve().parent


def identity():
    paths = [
        *HERE.glob("*.py"),
        lab.LAB / "az_certificate" / "support.py",
        lab.LAB / "az_certificate" / "run.py",
        *(lab.ROOT / "src" / "cvxopf").rglob("*.py"),
    ]

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=lab.ROOT, text=True).strip()

    thread_keys = "OPENBLAS_NUM_THREADS VECLIB_MAXIMUM_THREADS OMP_NUM_THREADS RAYON_NUM_THREADS".split()
    return dict(
        options=OPTIONS,
        margin=cones.MARGIN,
        base=cases.BASE,
        numerical=NUM_TOL,
        proof=str(PROOF_TOL),
        start=lab.utc(),
        revision=git("rev-parse", "HEAD"),
        versions={
            k: md.version(k) for k in ("cvxpy", "numpy", "scipy", "clarabel", "scs")
        },
        python=lab.sys.version,
        machine=lab.platform.platform(),
        threads={k: os.environ.get(k) for k in thread_keys},
        local=git(
            "status",
            "--short",
            "--",
            "src/cvxopf",
            str(HERE),
            str(lab.LAB / "az_certificate"),
        ),
        sources={str(p.relative_to(lab.ROOT)): lab.digest(p) for p in paths},
        probes=[
            dict(
                asdict(p), units={k: list(map(asdict, v)) for k, v in p.units().items()}
            )
            for p in cases.PROBES
        ],
    )


def solve(problem, sign):
    # Standalone convex device/dual programs, not OPFBuild network solves.
    start = perf_counter()
    with warnings.catch_warnings(record=True) as notes:
        try:
            problem.solve(**OPTIONS)
            stats = problem.solver_stats
            record = dict(
                status=problem.status,
                value=sign * problem.value
                if problem.status in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)
                else None,
                seconds_solver=stats.solve_time if stats else None,
                iterations=stats.num_iters if stats else None,
            )
        except cp.error.SolverError as e:
            record = dict(status="solver_error", value=None, error=str(e))
        return dict(
            record,
            seconds=perf_counter() - start,
            warnings=[str(w.message) for w in notes],
        )


def execute(probe):
    direct, h, w = cones.native(probe)
    lift = cones.lift(h, w)
    public = cones.support_problem(h, w)
    interior, eta = cones.witness_problem(h, w, lift)
    row = dict(
        lift=lift,
        direct=solve(direct, 1),
        support=solve(public, -1),
        margin=solve(interior, -1),
    )
    if eta.value is not None:
        row["eta"] = eta.value.tolist()
    return row


def analyze(probe, row):
    ref, manual = cases.reference(probe)
    _, h, w = cones.native(probe)
    cone = cones.lift(h, w)
    if cone != row["lift"]:
        raise ValueError("cone graph differs from receipt")
    errors = {
        k: None if row[k]["value"] is None else row[k]["value"] - float(ref)
        for k in ("direct", "support", "margin")
    }
    numeric = all(
        row[k]["status"] == "optimal"
        and errors[k] is not None
        and abs(errors[k]) <= NUM_TOL
        for k in ("direct", "support")
    )
    out = dict(
        name=probe.name,
        reference=str(ref),
        manual=str(manual),
        errors=errors,
        numeric=numeric,
        verified=False,
        qualified=False,
    )
    if "eta" not in row:
        return out
    raw = list(map(F, row["eta"]))
    try:
        cones.check(cone, raw)
        out["raw_check"] = "valid"
    except ValueError as e:
        out["raw_check"] = str(e)
    try:
        restored = cones.repair(cone, raw)
        lower = cones.check(cone, restored)
    except ValueError as e:
        out["failure"] = str(e)
        return out
    gap = ref - lower
    return dict(
        out,
        verified=True,
        lower=str(lower),
        gap=float(gap),
        max_correction=float(
            max(map(abs, (x - y for x, y in zip(restored, raw, strict=True))))
        ),
        qualified=numeric and 0 <= gap <= PROOF_TOL,
    )


def process(root, mode):
    if not __debug__:
        raise RuntimeError("assertions required")
    header = identity()
    if mode == "run":
        root.mkdir()
        lab.publish(root / "setup.json", header)
    else:
        before = lab.read(root / "setup.json")
        for k in ("start", "revision", "local"):
            header[k] = before[k]
        if lab.raw(header) != lab.raw(before):
            raise ValueError("settings, inputs or execution sources changed")
    summary = []
    for probe in cases.PROBES:
        dest = root / (probe.name + ".json.gz")
        if not dest.exists() and mode != "verify":
            lab.publish(dest, execute(probe))
        row = lab.read(dest)
        info = analyze(probe, row)
        summary.append(dict(info, sha256=lab.digest(dest)))
        print(
            probe.name,
            [row[k]["status"] for k in ("direct", "support", "margin")],
            info["errors"],
            info.get("gap", info.get("failure")),
            info["qualified"],
            flush=True,
        )
    final = root / "summary.json"
    payload = dict(setup=lab.digest(root / "setup.json"), rows=summary)
    if not final.exists() and mode != "verify":
        lab.publish(final, payload)
    if lab.read(final) != payload:
        raise ValueError("summary mismatch")
    return all(r["qualified"] for r in summary)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=["run", "resume", "verify"])
    cli.add_argument("batch", type=int)
    args = cli.parse_args()
    if args.batch < 1:
        cli.error("positive batch number required")
    folder = lab.LAB / "results" / f"device_dual_{args.batch:03d}"
    raise SystemExit(0 if process(folder, args.mode) else 1)
