"""One serial, bounded correction per archived hybrid40 candidate."""

import argparse
from hashlib import sha256
import json
from time import perf_counter

import cvxpy as cp
import numpy as np
from cvxopf import build_opf_multistep, extract_results
from tests.socp_matched import digest, json_value

from ..networks.cases import CASES, fixture
from ..networks.report import check
from ..networks.run import ROOT, setup
from .method import DEVICE, LIMIT, SOLVER, TRUST, audit, local_model, movement, voltage

SOURCE = ROOT / "results/networks_001"


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def inputs():
    """Verify archived calls and model without invoking the splitting algorithm."""
    current = setup()
    saved = json.loads((SOURCE / "setup.json").read_text())
    for key in ("sources", "inputs", "model_sha256"):
        if current[key] != saved[key]:
            raise ValueError(f"Archived {key} mismatch")
    cases = {}
    for name in CASES:
        path = SOURCE / f"{name}_hybrid40.json"
        row = json.loads(path.read_text())
        kw = fixture(name)
        if (row["case"], row["method"], row["seed"]["input_sha256"]) != (
            name,
            "hybrid40",
            digest(kw),
        ):
            raise ValueError(f"Unexpected source: {name}")
        check(row, kw, build_opf_multistep(**kw))
        best = row["best"]
        origin = best["audit"]["candidate"]
        cases[name] = dict(
            archive=fingerprint(path),
            call=best["call"],
            outcome=row["outcome"],
            gap=best["gap"],
            candidate=digest(origin),
            point=origin,
        )
    return cases, current


def config(cases, current):
    return dict(
        source=SOURCE.name,
        setup_sha256=fingerprint(SOURCE / "setup.json"),
        arms={
            k: {field: v for field, v in c.items() if field != "point"}
            for k, c in cases.items()
        },
        execution={
            key: current[key]
            for key in (
                "revision",
                "model_sha256",
                "python",
                "machine",
                "numpy",
                "clarabel",
                "cvxpy",
                "threads",
                "inputs",
            )
        },
        sources={
            f: fingerprint(ROOT / f)
            for f in (
                "correction/method.py",
                "correction/run.py",
                "networks/cases.py",
                "networks/report.py",
                "networks/run.py",
                "oracle.py",
            )
        },
        max_steps=LIMIT,
        trust=TRUST,
        solver=SOLVER,
    )


def step(build, kw, center, origin):
    start = perf_counter()
    model, dx, dy = local_model(build, center, origin)
    solve_start = perf_counter()
    row = dict(build_s=solve_start - start)
    try:
        model.solve(**SOLVER)
    except cp.error.SolverError as exc:
        row["exception"] = str(exc)
    returned = perf_counter()
    row.update(solve_s=returned - solve_start, status=model.prob.status)
    if model.preparation_evidence is not None:
        native = model.preparation_evidence.native
        row["native"] = {
            k: native[k]
            for k in (
                "status",
                "iterations",
                "solve_time",
                "r_prim",
                "r_dual",
                "absolute_gap",
            )
        }
    if "exception" in row or row["status"] not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE):
        return dict(row, outcome="solver_failure")
    result = extract_results(model)
    if any(
        x is None or not np.isfinite(x).all()
        for x in [dx.value, dy.value, *(result[k] for k in DEVICE)]
    ):
        return dict(row, outcome="unusable_primal")
    v = voltage(center) + (dx.value + 1j * dy.value).T
    point = dict(
        Vm=abs(v), Va_deg=np.angle(v, deg=True), **{k: result[k] for k in DEVICE}
    )
    evidence = audit(build, kw, point)
    row.update(
        candidate=point,
        audit=evidence,
        movement=movement(origin, point),
        distance_squared=model.prob.value,
        audit_s=perf_counter() - returned,
        outcome="passed" if evidence["passed"] else "miss",
    )
    return row


def evaluate(name, source):
    start = perf_counter()
    kw = fixture(name)
    build = build_opf_multistep(**kw)
    origin = center = source["point"]
    initial = audit(build, kw, origin)
    steps = []
    for _ in range(LIMIT):
        result = step(build, kw, center, origin)
        steps.append(result)
        if result["outcome"] != "miss":
            break
        center = result["candidate"]
    return json_value(
        dict(
            case=name,
            source=source["archive"],
            initial=initial,
            steps=steps,
            wall_s=perf_counter() - start,
        )
    )


def publish(path, data):
    temp = path.with_suffix(".started")
    with temp.open("x") as f:
        json.dump(data, f, allow_nan=False, indent=2)
        f.write("\n")
    temp.rename(path)


def execute(path, resume=False):
    cases, current = inputs()
    manifest = config(cases, current)
    if set(current["threads"].values()) != {"1"}:
        raise ValueError("Expected one thread per backend")
    path.mkdir(exist_ok=resume)
    setup_path = path / "setup.json"
    if resume:
        if json.loads(setup_path.read_text()) != manifest or any(
            path.glob("*.started")
        ):
            raise ValueError(
                "Changed setup or interrupted attempt; inspect before proceeding"
            )
    else:
        publish(setup_path, manifest)
    for name, source in cases.items():
        dest = path / f"{name}.json"
        if dest.exists():
            row = json.loads(dest.read_text())
            if (row["case"], row["source"]) != (name, source["archive"]) or not row[
                "steps"
            ]:
                raise ValueError("Unexpected case on resume")
        else:
            marker = dest.with_suffix(".started")
            marker.touch(exist_ok=False)
            print("Correcting", name, "call", source["call"], flush=True)
            row = evaluate(name, source)
            marker.write_text(json.dumps(row, allow_nan=False, indent=2) + "\n")
            marker.rename(dest)
        print(name, len(row["steps"]), row["steps"][-1]["outcome"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not args.run_id.isidentifier():
        parser.error("Choose a simple run ID")
    execute(ROOT / "results" / args.run_id, args.resume)
