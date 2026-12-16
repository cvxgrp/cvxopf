"""Redundant-looking trust boxes and row order at previous failed centers."""

from datetime import datetime, timezone
from time import perf_counter

from . import batch, economics as econ, physical, retry, reuse, sparse_loss

RADII = {"quarter": 0.256, "unit": 1.0, "reverse": None}


def evaluate(key):
    case, k, mode = key
    prior, sha = retry.source(case, k)
    paid = sum(s["outcome"] != "screened" for s in prior["steps"])
    original = prior["steps"][-2]["candidate"]
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = batch.build_opf_multistep(**kw)
    factor = physical.rectangular(physical.incidence(kw["case"]))
    if mode == "reverse":
        factor = factor[::-1, :].tocsc()
    center = original
    ready = perf_counter()
    steps = []
    for j in range(econ.CAP - paid):
        t = perf_counter()
        p = econ.prices(kw, center)
        model, dx, dy = sparse_loss.tangent(build, kw, center, p, RADII[mode], factor)
        elapsed = perf_counter() - t
        s = dict(
            econ.solve(model), build_s=elapsed, price=p, radius=RADII[mode], center=j
        )
        if "outcome" not in s:
            s = econ.finish(model, build, kw, center, dx, dy, s)
        steps.append(s)
        if s["outcome"] != "miss":
            break
        center = s["candidate"]
    return batch.json_value(
        dict(
            key=list(key),
            started=started,
            prior_s=prior["wall_s"],
            paid=paid,
            source=sha,
            initial=original,
            setup_s=ready - start,
            steps=steps,
            wall_s=perf_counter() - start,
        )
    )


def settings():
    ref = retry.settings()
    cases = {tuple(k[:2]) for k in ref["order"]}
    return batch.setup_for(
        ref["base"],
        {},
        econ.paired(cases, tuple(RADII)),
        dict(ref["policy"], radii=RADII),
        [
            __file__,
            retry.__file__,
            econ.__file__,
            physical.__file__,
            reuse.__file__,
            sparse_loss.__file__,
        ],
    )


if __name__ == "__main__":
    directory, resume = batch.cli()
    if directory.name != "loose_001":
        raise ValueError("Wrong batch")
    reuse.collect(directory, resume, settings(), evaluate)
