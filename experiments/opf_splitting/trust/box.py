"""Cold point trust-box controls, with physical bounds always present."""

from dataclasses import replace
from datetime import datetime, timezone
from time import perf_counter

import cvxpy as cp
from cvxopf import build_opf_multistep

from . import batch, cold, economics as econ, reuse

MODES = {"small": 0.032, "large": 0.128, "open": None}


def model_for(build, kw, center, price, radius):
    model, dx, dy = econ.model_for(build, kw, center, price, radius or econ.RADIUS)
    if radius is None:
        constraints = model.prob.constraints
        if [c.variables()[0].id for c in constraints[-4:]] != [
            dx.id,
            dx.id,
            dy.id,
            dy.id,
        ]:
            raise ValueError("Trust faces changed")
        model = replace(model, prob=cp.Problem(model.prob.objective, constraints[:-4]))
    return model, dx, dy


def solve(build, kw, origin, price, radius):
    center = cold.shape_only(build, origin)
    steps = []
    for j in range(econ.CAP):
        start = perf_counter()
        if j:
            price = econ.prices(kw, center)
        model, dx, dy = model_for(build, kw, center, price, radius)
        elapsed = perf_counter() - start
        step = dict(
            econ.solve(model), build_s=elapsed, center=j, price=price, radius=radius
        )
        if "outcome" not in step:
            step = econ.finish(model, build, kw, center, dx, dy, step)
        steps.append(step)
        if step["outcome"] != "miss":
            break
        center = step["candidate"]
    return steps


def evaluate(key):
    case, _, mode = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = build_opf_multistep(**kw)
    center, price = cold.initialize(kw, build, "angle")
    ready = perf_counter()
    steps = solve(build, kw, center, price, MODES[mode])
    return batch.json_value(
        dict(
            key=list(key),
            started=started,
            initial=center,
            setup_s=ready - start,
            steps=steps,
            wall_s=perf_counter() - start,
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
        [__file__, cold.__file__, econ.__file__, reuse.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "box_001":
        raise ValueError("Wrong batch")
    reuse.collect(path, resume, settings(), evaluate)
