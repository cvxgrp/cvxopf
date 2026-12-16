"""Voltage start stress controls, unchanged power network and economics."""

from datetime import datetime, timezone
from time import perf_counter

import numpy as np
from cvxopf import build_opf_multistep

from ..adaptive.run import infeasible
from . import batch, box, cold, economics as econ, reuse

STARTS = ("flat", "mild", "strong")
POLICIES = ("open", "expand")
LOW = 0.128
HIGH = 0.512


def origin(case, kw, build, kind):
    if kind == "flat":
        return cold.initialize(kw, build, "flat")
    v, p = cold.initialize(kw, build, "angle")
    # Same deviations within topology across profiles and scales.
    seed = 3000 + ("case9", "tree9", "case14", "case30").index(case.split("_")[0])
    rng = np.random.default_rng(seed)
    scale = {"mild": 0.04, "strong": 0.10}[kind]
    dv, da = rng.uniform(-scale, scale, (2, *v["Vm"].shape))
    da[:, build.data["ref"]] = 0
    return dict(Vm=v["Vm"] + dv, Va_deg=v["Va_deg"] + np.rad2deg(2 * da)), p


def step(build, kw, center, price, radius, j):
    start = perf_counter()
    if j:
        price = econ.prices(kw, center)
    model, dx, dy = box.model_for(build, kw, center, price, radius)
    elapsed = perf_counter() - start
    trial = dict(
        econ.solve(model), build_s=elapsed, center=j, price=price, radius=radius
    )
    if "outcome" not in trial:
        trial = econ.finish(model, build, kw, center, dx, dy, trial)
    return trial


def solve(build, kw, v, p, policy):
    radius = None if policy == "open" else LOW
    center = cold.shape_only(build, v)
    j = 0
    steps = []
    for i in range(1, econ.CAP + 1):
        trial = step(build, kw, center, p, radius, j)
        steps.append(trial)
        if trial["outcome"] == "miss":
            j, center = i, trial["candidate"]
            if radius is not None:
                radius = LOW
        elif infeasible(trial) and radius is not None and radius < HIGH:
            radius *= 2
        else:
            break
    return steps


def evaluate(key):
    case, initial, mode = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = build_opf_multistep(**kw)
    v, p = origin(case, kw, build, initial)
    ready = perf_counter()
    steps = solve(build, kw, v, p, mode)
    return batch.json_value(
        dict(
            key=list(key),
            started=started,
            initial=v,
            setup_s=ready - start,
            steps=steps,
            wall_s=perf_counter() - start,
        )
    )


def settings():
    base, _, ref = batch.archived()
    cases = {(name, k): None for name in ref for k in STARTS}
    return batch.setup_for(
        base,
        {},
        econ.paired(cases, POLICIES),
        dict(radius=LOW, max_radius=HIGH, cap=econ.CAP),
        [__file__, cold.__file__, econ.__file__, reuse.__file__, box.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "stress_001":
        raise ValueError("Wrong batch")
    reuse.collect(path, resume, settings(), evaluate)
