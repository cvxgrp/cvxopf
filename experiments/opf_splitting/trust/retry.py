"""Continuation from the same saved post-step numerical breakdowns."""

from datetime import datetime, timezone
from time import perf_counter

import numpy as np

from . import batch, box, economics as econ, physical, reuse, screen, sparse_loss
from .audit_economic import read

PREV = batch.RESULTS / "tangent_screen_001"
POLICIES = ("sparse_open", "dense_open", "sparse_box", "dense_box")


def source(case, k):
    path = batch.record(PREV, (case, k, "screen"))
    r = read(path)
    s = r["steps"][-1]
    if s.get("native", {}).get("status") not in (
        "NumericalError",
        "InsufficientProgress",
    ):
        raise ValueError("Wrong failed attempt")
    if r["steps"][-2]["outcome"] != "miss":
        raise ValueError("Missing prior center")
    return r, batch.fingerprint(path)


def evaluate(key):
    case, k, mode = key
    prior, sha = source(case, k)
    original = prior["steps"][-2]["candidate"]
    paid = sum(s["outcome"] != "screened" for s in prior["steps"])
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = batch.build_opf_multistep(**kw)
    factor = (
        physical.rectangular(physical.incidence(kw["case"]))
        if mode.startswith("sparse")
        else None
    )
    radius = econ.RADIUS if mode.endswith("box") else None
    center = original
    ready = perf_counter()
    steps = []
    for j in range(econ.CAP - paid):
        t = perf_counter()
        p = econ.prices(kw, center)
        if j == 0:
            np.testing.assert_array_equal(p, prior["steps"][-1]["price"])
        if factor is None:
            model, dx, dy = box.model_for(build, kw, center, p, radius)
        else:
            model, dx, dy = sparse_loss.tangent(build, kw, center, p, radius, factor)
        elapsed = perf_counter() - t
        s = dict(econ.solve(model), build_s=elapsed, price=p, radius=radius, center=j)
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
    base, _, _ = batch.archived()
    setup = screen.settings()
    if read(PREV / "setup.json") != setup:
        raise ValueError("Donor mismatch")
    cases = {
        tuple(k[:2]): source(*k[:2])[1]
        for k in setup["order"]
        if k[-1] == "screen"
        and read(batch.record(PREV, k))["steps"][-1]["outcome"] == "solver_failure"
    }
    if len(cases) != 16:
        raise ValueError("Wrong cohort")
    return batch.setup_for(
        base,
        {},
        econ.paired(cases, POLICIES),
        dict(cap=econ.CAP, donors={f"{c}_{k}": v for (c, k), v in cases.items()}),
        [
            __file__,
            box.__file__,
            screen.__file__,
            econ.__file__,
            physical.__file__,
            reuse.__file__,
            sparse_loss.__file__,
        ],
    )


if __name__ == "__main__":
    directory, resume = batch.cli()
    if directory.name != "retry_001":
        raise ValueError("Wrong batch")
    reuse.collect(directory, resume, settings(), evaluate)
