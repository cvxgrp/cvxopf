"""Check archived tangent bounds and nonlinear corrections without solving.

Ladder wall estimates charge the 0.016 setup once, then each attempted
correction's wall less its repeated setup. They exclude the separate radius
diagnostic and cannot capture cross-attempt cache or scheduling effects.
"""

import json
import sys

import numpy as np
from cvxopf import build_opf_multistep

from ..adaptive import report as audit, run as history
from ..correction import method
from . import batch, fixed, radius

RUNS = {
    "wide": "adaptive_001",
    "wide32": "trust_001",
    "wide64": "trust_002",
    "minimum": "radius_001",
}
STATUSES = {
    "Solved": "optimal",
    "AlmostSolved": "optimal_inaccurate",
    "PrimalInfeasible": "infeasible",
}


def archives():
    base, cases, refs = batch.archived()
    adaptive = dict(
        base,
        order=list(map(list, history.order())),
        limit=method.LIMIT,
        radii=list(history.RADII),
        screen_eps=history.EPS,
    )
    if set(adaptive.pop("threads").values()) != {"1"}:
        raise ValueError("Expected serial environment")
    for policy, run in RUNS.items():
        expected = adaptive
        if policy == "minimum":
            expected = radius.settings(base, cases)
        elif policy != "wide":
            expected = fixed.settings(policy, cases, base)
        path = batch.RESULTS / run
        if json.loads((path / "setup.json").read_text()) != expected:
            raise ValueError(f"Changed setup: {run}")
        # Only the historical wide arm is a donor for the reconstructed ladder.
        names = {
            batch.record(path, key) for key in expected["order"] if key[-1] == policy
        }
        pattern = "*_wide.json" if policy == "wide" else "*.json"
        found = set(path.glob(pattern)) - {path / "setup.json"}
        if any(path.glob("*.started")) or found != names:
            raise ValueError(f"Incomplete batch: {run}")
    return cases, refs


def load(key, src, build, kw):
    path = batch.RESULTS / RUNS[key[-1]]
    row = json.loads(batch.record(path, key).read_text())
    if key[-1] == "wide":
        history.validate(row, key, src)
        row.update(steps=row["attempts"], key=list(key))
    batch.validate(row, key, src)
    audit.checked(build, kw, src["origin"], row["initial"])
    clocks = [row["setup_s"], row.get("screen_s", 0)]
    for s in row["steps"]:
        status = s["native"]["status"]
        if "exception" in s or s["status"] != STATUSES[status]:
            raise ValueError("Unexpected solver status")
        clocks.extend([s["build_s"], s["solve_s"]])
        if status == "PrimalInfeasible":
            if "candidate" in s or s["outcome"] != "solver_failure":
                raise ValueError("Unexpected infeasible return")
        else:
            clocks.append(s["audit_s"])
    if min(clocks) < 0 or not 0 < sum(clocks) <= row["wall_s"] < np.inf:
        raise ValueError("Unaccounted attempt time")
    return row


def minimum(build, origin, row):
    (s,) = row["steps"]
    if s["outcome"] != "tangent_checked" or s["native"]["status"] not in (
        "Solved",
        "AlmostSolved",
    ):
        raise ValueError("Missing checked tangent")
    delta = np.array(s["real"]) + 1j * np.array(s["imag"])
    tangent = radius.residuals(build, origin, delta, s["devices"])
    audit.match(tangent, s["tangent"])
    audit.match(s["radius"], s["native"]["obj_val"])
    upper = tangent["actual"]
    if not tangent["passed"] or not 0 <= upper <= s["radius"] + 1e-8:
        raise ValueError("Unusable tangent step")
    model, *_ = radius.minimum_model(build, origin)
    data = radius.canonical(model)
    z = np.asarray(s["z"])
    raw = radius.dual_lower(data, z)
    audit.match(raw, s["bracket"])
    # Normalize the radius stationarity equation before the dual-cone repair.
    denom = -(data["A"].T @ z)[np.argmax(data["c"])]
    if not 0 < denom < np.inf:
        raise ValueError("Invalid dual normalization")
    scaled = radius.dual_lower(data, z * (1.0 / denom))
    if max(raw["lower"], scaled["lower"]) > upper + 1e-8:
        raise ValueError("Crossed numerical radius estimates")
    return dict(
        raw_lower_pu=raw["lower"],
        dual_scale=1.0 / denom,
        scaled_lower_pu=scaled["lower"],
        tangent_upper_pu=upper,
        radius_pu=s["radius"],
        radius_status=s["native"]["status"],
        radius_s=row["wall_s"],
    )


def control(build, kw, origin, row, width, lower):
    center = origin
    steps = row["steps"]
    for i, s in enumerate(steps):
        if (s["radius"], s["center"]) != (width, i):
            raise ValueError("Unexpected box or center")
        if not history.infeasible(s):
            _, actual = audit.check_step(build, kw, s, center, origin, width)
            if i == 0 and actual + 1e-7 < lower:
                raise ValueError("Returned first step contradicts the dual bound")
            center = s["candidate"]
        again = s["outcome"] == "miss" and i + 1 < method.LIMIT
        if again != (i + 1 < len(steps)):
            raise ValueError("Unexpected termination")


def metrics(steps, wall, reference):
    last = steps[-1]
    cost = last["audit"]["cost"] if last["outcome"] == "passed" else None
    return dict(
        outcome=last["outcome"],
        calls=len(steps),
        statuses="|".join(s["native"]["status"] for s in steps),
        cost=cost,
        premium_pct=None if cost is None else 100 * (cost - reference) / abs(reference),
        correction_s=wall,
    )


def ladder(records, reference):
    """Replay expansion only on a failed first call, never after recentering."""
    charged = []
    wall = records[0]["setup_s"]
    for row in records:
        steps = row["steps"]
        charged.extend(steps)
        wall += row["wall_s"] - row["setup_s"]
        if not (len(steps) == 1 and history.infeasible(steps[0])):
            break
    return metrics(charged, wall, reference)


def report():
    cases, refs = archives()
    rows = []
    for case in history.CASES:
        kw = history.fixture(case)
        build = build_opf_multistep(**kw)
        reference = refs[case]["cost"]
        for n in history.BUDGETS:
            src = cases[case, n]
            records = {p: load((case, n, p), src, build, kw) for p in RUNS}
            bounds = minimum(build, src["origin"], records.pop("minimum"))
            result = dict(
                case=case,
                budget=n,
                selected=src["call"],
                **bounds,
                initial_s=src["initial_s"],
                ipopt_cost=reference,
            )
            for name, row in records.items():
                width = history.RADII[-1] if name == "wide" else fixed.RADII[name]
                control(build, kw, src["origin"], row, width, bounds["scaled_lower_pu"])
                stats = metrics(row["steps"], row["wall_s"], reference)
                prefix = f"wide{round(1000 * width)}"
                result.update({f"{prefix}_{k}": v for k, v in stats.items()})
            estimate = ladder(list(records.values()), reference)
            result.update({f"ladder_{k}": v for k, v in estimate.items()})
            result["ladder_est_total_s"] = src["initial_s"] + estimate["correction_s"]
            rows.append(result)
    return rows


if __name__ == "__main__":
    audit.write(report(), sys.stdout)
