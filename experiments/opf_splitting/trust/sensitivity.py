"""Reconstruct model-price and box feedback ablations; no solver calls."""

import sys

import numpy as np
from cvxopf import build_opf_multistep

from ..adaptive.report import checked, match, write
from ..correction import method
from . import audit_economic as audit, batch, economics, feedback, metric, seed


def oscillation(points):
    if len(points) < 3:
        return {}
    a, b, c = points[-3:]
    d, e = b - a, c - b
    u, v = np.linalg.norm(d), np.linalg.norm(e)
    if min(u, v) < 1e-12:
        return {}
    dot = np.vdot(e, d).real
    return dict(gain=dot / u**2, cosine=dot / (u * v), ratio=v / u)


def verify_metric(kw, build, center, row, policy):
    point = row["candidate"]
    v = method.voltage(point) - method.voltage(center)
    d = np.hstack([v.real, v.imag])
    distance = max(abs(d).max(), 0)
    match(row["max_step"], distance)
    if (
        distance > row["radius"] + 1e-7
        or abs(v[:, build.data["ref"]].imag).max() > 1e-7
    ):
        raise ValueError("Incorrect voltage bounds")
    info = checked(build, kw, point, row["audit"])
    if info["passed"] != (row["outcome"] == "passed"):
        raise ValueError("Incorrect reported acceptance")
    audit.direct(kw, point, info)
    _, _, loss = audit.network(kw["case"], v)
    match(loss, row["omitted_mw"])
    price = economics.prices(kw, center)
    match(price, row["price"])
    if policy in ("half", "double"):
        penalty = loss * (0.5 if policy == "half" else 2)
    else:
        weight = build.data["Ybus"].real.diagonal()
        if policy == "isotropic":
            weight = weight.mean()
        penalty = build.data["baseMVA"] * (weight * abs(v) ** 2).sum(axis=1)
    match(row["objective"], info["cost"] + kw["delta"] * price @ penalty, 1e-8)


def verify_steps(build, kw, source, steps, policy):
    center = source["origin"]
    center_id = 0
    value = feedback.actual(kw, center, method.audit(build, kw, center))
    lo, hi = 0.0, None
    r = economics.RADIUS
    pts = []
    for j, s in enumerate(steps, 1):
        if (s["center"], s["radius"]) != (center_id, r):
            raise ValueError("Mismatched trust region")
        action = "stop"
        if "-" in policy:
            mode, obj = policy.split("-")
            if s["outcome"] != "solver_failure":
                audit.economic_step(build, kw, s, center, obj)
                agree = feedback.agreement(kw, build, center, value, s)
                match(agree, s["agreement"])
            action, new = feedback.decision(mode, s, r, lo, hi)
            if (action, new) != (s["action"], s["next_radius"]):
                raise ValueError("Changed decision")
            if action in ("expand", "bisect"):
                lo = r
            elif action == "reject":
                hi = r
            elif action not in ("pass", "stop"):
                value = agree["measured"]
                lo, hi = 0.0, None
            r = new
        elif s["outcome"] != "solver_failure":
            if policy in metric.POLICIES:
                verify_metric(kw, build, center, s, policy)
            else:
                audit.economic_step(build, kw, s, center, policy)
            action = "pass" if s["outcome"] == "passed" else "keep"
        if action not in ("reject", "bisect", "expand", "stop"):
            center = s["candidate"]
            center_id = j
            pts.append(method.voltage(center))
        if (j < len(steps)) != (action not in ("pass", "stop") and j < economics.CAP):
            raise ValueError("Wrong stopping budget")
    return pts


def report():
    base, sources, refs = seed.all_starts()
    rows = []
    for job, module in (
        ("econ_001", economics),
        ("metric_001", metric),
        ("feedback_001", feedback),
    ):
        setup = audit.read(batch.RESULTS / job / "setup.json")
        expected = module.settings(base, sources)
        for config in (setup, expected):
            execution = config["base"]["execution"]
            config["base"]["execution"] = {
                k: execution[k] for k in ("sources", "inputs", "model_sha256")
            }
        if setup != expected:
            raise ValueError("Changed setup")
        for key in setup["order"]:
            case, k, policy = key
            source = sources[case, k]
            kw = batch.history.fixture(case)
            build = build_opf_multistep(**kw)
            steps, wall = audit.load(job, key, source, build, kw)
            pts = verify_steps(build, kw, source, steps, policy)
            last = steps[-1]
            passed = last["outcome"] == "passed"
            cost = last["audit"]["cost"] if passed else None
            total = source["initial_s"] + wall
            ref = refs[case]
            rows.append(
                dict(
                    case=case,
                    budget=k,
                    policy=policy,
                    outcome=last["outcome"],
                    calls=len(steps),
                    advances=len(pts),
                    rejections=sum(s.get("action") == "reject" for s in steps),
                    statuses="|".join(s["native"]["status"] for s in steps),
                    correction_s=wall,
                    total_s=total,
                    time_ratio=total / ref["total_s"],
                    ipopt_cost=ref["cost"],
                    cost=cost,
                    delta_pct=(100 * (cost / ref["cost"] - 1)) if passed else None,
                    **{"last_" + k: v for k, v in oscillation(pts).items()},
                    **{"third_" + k: v for k, v in oscillation(pts[:3]).items()},
                )
            )
    return rows


if __name__ == "__main__":
    write(report(), sys.stdout)
