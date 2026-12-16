"""Exact sparse branch factors for the previously tested loss-priced correction."""

from dataclasses import replace
from datetime import datetime, timezone
from time import perf_counter

import cvxpy as cp
import numpy as np
from cvxopf import build_opf_multistep

from ..correction import method
from . import batch, cold, economics as econ, physical, reuse

MODES = {"base": econ.RADIUS, "large": 0.128, "open": None}


def tangent(build, kw, center, price, radius, factor):
    model, dx, dy = method.local_model(build, center, center)
    constraints = model.prob.constraints[:-4]
    if radius is not None:
        constraints += [dx >= -radius, dx <= radius, dy >= -radius, dy <= radius]
    change = factor @ cp.vstack([dx, dy])
    root = np.sqrt(price * build.data["baseMVA"] * kw["delta"])
    loss = cp.sum_squares(cp.multiply(root[None, :], change))
    prob = cp.Problem(cp.Minimize(build.prob.objective.expr + loss), constraints)
    return replace(model, prob=prob), dx, dy


def solve(build, kw, v, p, radius, factor):
    center = cold.shape_only(build, v)
    steps = []
    for j in range(econ.CAP):
        start = perf_counter()
        if j:
            p = econ.prices(kw, center)
        model, dx, dy = tangent(build, kw, center, p, radius, factor)
        elapsed = perf_counter() - start
        s = dict(econ.solve(model), price=p, radius=radius, center=j, build_s=elapsed)
        if "outcome" not in s:
            s = econ.finish(model, build, kw, center, dx, dy, s)
        steps.append(s)
        if s["outcome"] != "miss":
            break
        center = s["candidate"]
    return steps


def evaluate(key):
    case, _, mode = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = build_opf_multistep(**kw)
    v, p = cold.initialize(kw, build, "angle")
    f = physical.incidence(kw["case"])
    factor = physical.rectangular(f)
    ready = perf_counter()
    steps = solve(build, kw, v, p, MODES[mode], factor)
    return batch.json_value(
        dict(
            key=list(key),
            started=started,
            initial=v,
            setup_s=ready - start,
            steps=steps,
            wall_s=perf_counter() - start,
            factor_shape=factor.shape,
            nnz=factor.nnz,
        )
    )


def settings():
    base, _, ref = batch.archived()
    cases = {(name, 0): None for name in ref}
    return batch.setup_for(
        base,
        {},
        econ.paired(cases, tuple(MODES)),
        dict(radius=MODES, cap=econ.CAP),
        [__file__, cold.__file__, econ.__file__, reuse.__file__, physical.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "sparse_001":
        raise ValueError("Wrong batch")
    reuse.collect(path, resume, settings(), evaluate)
