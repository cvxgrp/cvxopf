"""Paired trust metric sensitivity; retain econ_001 as the 0/1 reference."""

from dataclasses import replace
from time import perf_counter

import cvxpy as cp
import numpy as np

from . import batch, economics as econ, seed

POLICIES = ("isotropic", "diagonal", "half", "double")


def factor(y, policy):
    L = econ.conductance(y)
    if policy in ("half", "double"):
        return np.sqrt(0.5 if policy == "half" else 2) * L
    norm_squared = np.sum(L**2, axis=0)
    if policy == "isotropic":
        return np.sqrt(norm_squared.mean()) * np.eye(len(L))
    if policy == "diagonal":
        return np.diag(np.sqrt(norm_squared))
    raise ValueError("Unknown metric")


def experiment(policy, build, kw, origin):
    steps = []
    center = origin
    for j in range(econ.CAP):
        start = perf_counter()
        price = econ.prices(kw, center)
        model, dx, dy = econ.model_for(build, kw, center, None, econ.RADIUS)
        L = factor(build.data["Ybus"], policy)
        weights = np.sqrt(price * kw["delta"] * build.data["baseMVA"])
        penalty = cp.sum_squares(cp.multiply(L @ cp.vstack([dx, dy]), weights[None, :]))
        prob = cp.Problem(
            cp.Minimize(build.prob.objective.expr + penalty), model.prob.constraints
        )
        model = replace(model, prob=prob)
        prep = perf_counter() - start
        row = dict(
            econ.solve(model), build_s=prep, radius=econ.RADIUS, center=j, price=price
        )
        if "outcome" not in row:
            row = econ.finish(model, build, kw, center, dx, dy, row)
        steps.append(row)
        if row["outcome"] != "miss":
            break
        center = row["candidate"]
    return steps


def settings(base, cases):
    return batch.setup_for(
        base,
        cases,
        econ.paired(cases, POLICIES),
        dict(limit=econ.CAP, radius=econ.RADIUS),
        [__file__, econ.__file__, seed.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "metric_001":
        raise ValueError("Wrong batch")
    base, cases, _ = seed.all_starts()
    batch.execute(path, settings(base, cases), cases, experiment, resume)
