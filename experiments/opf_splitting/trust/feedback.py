"""Feasibility-based trust-box feedback with and without step rejection."""

import numpy as np

from . import batch, economics as econ, radius as diagnostic, seed
from ..correction import method
from ..adaptive.run import infeasible

ARMS = ("resize-economic", "reject-loss", "reject-economic", "resize-loss")
FLOOR = 1e-6


def violation(kw, point, maximum, tolerances):
    fraction = np.array(point["load_shed_fraction"])
    ens = kw["delta"] * abs(np.sum(kw["df_load_p"].to_numpy() * fraction))
    return max(
        abs(fraction).max() / 1e-7,
        ens / 1e-5,
        max(v / tolerances[k] for k, v in maximum.items()),
    )


def actual(kw, point, evidence):
    residuals = evidence["residuals"]
    return violation(
        kw,
        point,
        {k: v["maximum"] for k, v in residuals.items()},
        {k: v["tolerance"] for k, v in residuals.items()},
    )


def agreement(kw, build, center, base, row):
    point = row["candidate"]
    delta = method.voltage(point) - method.voltage(center)
    device = {k: point[k] for k in method.DEVICE}
    linear = diagnostic.residuals(build, center, delta, device)
    residuals = row["audit"]["residuals"]
    predicted = violation(
        kw, point, linear["maxima"], {k: v["tolerance"] for k, v in residuals.items()}
    )
    measured = actual(kw, point, row["audit"])
    return dict(
        before=base,
        predicted=predicted,
        measured=measured,
        tangent_pass=linear["passed"],
        ratio=(base - measured) / (base - predicted) if base > predicted else None,
    )


def decision(mode, row, radius, lo, hi):
    if row["outcome"] == "passed":
        return "pass", radius
    if infeasible(row):
        if hi is None:
            if radius >= econ.RADIUS:
                return "stop", radius
            return "expand", min(2 * radius, econ.RADIUS)
        if hi - radius <= FLOOR:
            return "stop", radius
        return "bisect", (hi + radius) / 2
    if row["outcome"] != "miss":
        return "stop", radius
    rho = row["agreement"]["ratio"]
    step = row["max_step"]
    if rho is None or rho < 0.25:
        smaller = max(FLOOR, 0.5 * min(radius, step))
        if mode == "resize":
            return "shrink", smaller
        if smaller <= lo:
            smaller = (lo + radius) / 2
        if lo >= radius - FLOOR or smaller >= radius:
            return "stop", radius
        return "reject", smaller
    if rho > 0.75 and step >= 0.8 * radius:
        return "grow", min(econ.RADIUS, 2 * radius)
    return "keep", radius


def experiment(policy, build, kw, origin):
    mode, objective = policy.split("-")
    center = origin
    base = actual(kw, origin, method.audit(build, kw, origin))
    radius = econ.RADIUS
    lo, hi = 0.0, None
    steps = []
    center_id = 0
    for j in range(1, econ.CAP + 1):
        row = econ.step(build, kw, center, objective, radius)
        if "candidate" in row:
            row["agreement"] = agreement(kw, build, center, base, row)
        action, new = decision(mode, row, radius, lo, hi)
        steps.append(dict(row, action=action, next_radius=new, center=center_id))
        if action in ("pass", "stop"):
            break
        if action in ("expand", "bisect"):
            lo = radius
        elif action == "reject":
            hi = radius
        else:
            center = row["candidate"]
            base = row["agreement"]["measured"]
            center_id = j
            lo, hi = 0.0, None
        radius = new
    return steps


def settings(base, cases):
    return batch.setup_for(
        base,
        cases,
        econ.paired(cases, ARMS),
        dict(limit=econ.CAP, radius=econ.RADIUS, floor=FLOOR),
        [__file__, diagnostic.__file__, econ.__file__, seed.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "feedback_001":
        raise ValueError("Wrong output")
    base, cases, _ = seed.all_starts()
    batch.execute(path, settings(base, cases), cases, experiment, resume)
