"""Replay the trust-box policies, AC physics, economic costs and clocks without solves."""

import argparse
import csv
import json
import sys

import numpy as np
from cvxopf import build_opf_multistep

from ..correction import method
from ..correction.report import direct
from . import run


def match(actual, recorded, tol=1e-9):
    if isinstance(actual, dict):
        if actual.keys() != recorded.keys():
            raise ValueError("Different recorded fields")
        for key, value in actual.items():
            match(value, recorded[key], tol)
    elif actual is None or isinstance(actual, (bool, str, int)):
        if actual != recorded:
            raise ValueError("Unexpected recorded value")
    else:
        np.testing.assert_allclose(actual, recorded, atol=tol, rtol=0, equal_nan=False)


def checked(build, kw, point, stored):
    result = method.audit(build, kw, point)
    match(result, stored)
    direct(kw, point, result["residuals"])
    return result


def check_step(build, kw, step, center, origin, radius):
    point = step["candidate"]
    delta = method.voltage(point) - method.voltage(center)
    inf = max(abs(delta.real).max(), abs(delta.imag).max())
    if inf > radius + 1e-7 or abs(delta[:, build.data["ref"]].imag).max() > 1e-7:
        raise ValueError("Wrong step radius or reference")
    result = checked(build, kw, point, step["audit"])
    match(method.movement(origin, point), step["movement"])
    distance = (
        np.linalg.norm(
            build.data["baseMVA"] * (method.voltage(point) - method.voltage(origin))
        )
        ** 2
    )
    distance += sum(
        np.linalg.norm(np.asarray(point[k]) - origin[k]) ** 2
        for k in (*method.POWER, "soc")
    )
    np.testing.assert_allclose(
        distance, step["distance_squared"], atol=1e-12, rtol=1e-6
    )
    if step["outcome"] != ("passed" if result["passed"] else "miss"):
        raise ValueError("Misclassified physical audit")
    return result, inf


def verify(build, kw, key, src, row, bound, reference):
    case, budget, policy = key
    if policy == "fixed":
        # Prior fixed-box runs were independently validated in early.report.
        steps = row["steps"]
        index = 0
    else:
        run.validate(row, key, src)
        steps = row["attempts"]
        match(bound if policy == "screened" else None, row["screen"], 1e-11)
        index = {"wide": len(run.RADII) - 1, "expand": 0, "screened": 0}[policy]
        if policy == "screened":
            while (
                index + 1 < len(run.RADII)
                and run.RADII[index] + run.EPS < bound["lower_pu"]
            ):
                index += 1

    center = origin = src["origin"]
    initial = checked(build, kw, origin, row["initial"])
    updates = 0
    evidence = None
    returned = []
    statuses = []
    radii = []
    charged = [row.get("screen_s", 0), row.get("setup_s", 0)]
    for i, step in enumerate(steps, 1):
        radius = run.RADII[index]
        if policy != "fixed" and (step["radius"], step["center"]) != (radius, updates):
            raise ValueError("Incorrect radius or changed center")
        status = step.get("native", {}).get("status")
        statuses.append(status)
        radii.append(radius)
        charged.extend([step["build_s"], step["solve_s"]])
        if "exception" in step:
            raise ValueError("Unexpected exception: inspect archive")
        if (step["status"], status) == ("infeasible", "PrimalInfeasible"):
            if step["outcome"] != "solver_failure" or "candidate" in step:
                raise ValueError("Contradictory infeasible step")
            evidence = None
            again = policy in ("expand", "screened") and index < len(run.RADII) - 1
            index += 1
        elif (step["status"], status) in (
            ("optimal", "Solved"),
            ("optimal_inaccurate", "AlmostSolved"),
        ):
            evidence, inf = check_step(build, kw, step, center, origin, radius)
            if updates == 0 and inf + 1e-7 < bound["lower_pu"]:
                raise ValueError("Step contradicts analytical bound")
            updates += 1
            returned.append(inf)
            center = step["candidate"]
            charged.append(step["audit_s"])
            again = not evidence["passed"] and updates < method.LIMIT
        else:
            raise ValueError("Unexpected native result: inspect archive")
        if again != (i < len(steps)):
            raise ValueError("Wrong termination")
    wall = row["wall_s"]
    if min(charged) < 0 or not 0 < sum(charged) <= wall or not np.isfinite(wall):
        raise ValueError("Omitted attempt time")
    total = src["fixed"]["total_s"] if policy == "fixed" else src["initial_s"] + wall
    passed = evidence is not None and evidence["passed"]
    out = dict(
        case=case,
        budget=budget,
        policy=policy,
        selected=src["call"],
        outcome=steps[-1]["outcome"],
        pass_within_three=passed and len(steps) <= 3,
        attempts=len(steps),
        updates=updates,
        statuses="|".join(statuses),
        radii_pu="|".join(map(str, radii)),
        lower_pu=bound["lower_pu"],
        max_step_pu=max(returned, default=None),
        correction_s=wall,
        screen_s=row.get("screen_s"),
        total_s=total,
        ipopt_s=reference["total_s"],
        time_ratio=total / reference["total_s"],
        initial_cost=initial["cost"],
        ipopt_cost=reference["cost"],
    )
    if passed:
        res = evidence["residuals"]
        diff = evidence["cost"] - reference["cost"]
        out.update(
            p_mw=res["p_balance"]["maximum"],
            q_mvar=res["q_balance"]["maximum"],
            thermal_mva=max(res[k]["maximum"] for k in ("branch_from", "branch_to")),
            terminal_mwh=res["storage_terminal"]["maximum"],
            ens_mwh=evidence["ens_mwh"],
            cost=evidence["cost"],
            **evidence["components"],
            repair_delta=evidence["cost"] - initial["cost"],
            delta_pct=100 * diff / abs(reference["cost"]),
        )
    return out


def report(path):
    setup = json.loads((path / "setup.json").read_text())
    expected, sources, refs = run.prepare()
    for key in expected.keys() - {"execution"}:
        if setup[key] != expected[key]:
            raise ValueError(f"Changed {key}")
    for key in ("model_sha256", "inputs", "sources"):
        if setup["execution"][key] != expected["execution"][key]:
            raise ValueError(f"Changed {key}")
    if set(setup["execution"]["threads"].values()) != {"1"}:
        raise ValueError("Not a serial experiment")
    names = {f"{case}_{n}_{p}.json" for case, n, p in run.order()}
    if {f.name for f in path.glob("*.json")} != names | {"setup.json"} or any(
        path.glob("*.started")
    ):
        raise ValueError("Unexpected or incomplete trials")
    rows = []
    for case in run.CASES:
        kw = run.fixture(case)
        build = build_opf_multistep(**kw)
        for budget in run.BUDGETS:
            src = sources[case, budget]
            bound = run.lower_bound(kw, src["origin"])
            for policy in ("fixed", *run.POLICIES):
                if policy == "fixed":
                    row = json.loads(
                        (run.SOURCE / f"{case}_{budget}.json").read_text()
                    )["correction"]
                else:
                    row = json.loads(
                        (path / f"{case}_{budget}_{policy}.json").read_text()
                    )
                rows.append(
                    verify(
                        build, kw, (case, budget, policy), src, row, bound, refs[case]
                    )
                )
    return rows


def write(rows, file):
    writer = csv.DictWriter(
        file,
        fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    write(report(run.ROOT / "results" / args.run_id), sys.stdout)
