"""Prospective paired screen evaluation on new starts; no retrospective selection."""

from datetime import datetime, timezone
from time import perf_counter
import numpy as np
from cvxopf import build_opf_multistep

from ..adaptive.run import infeasible
from ..correction import method
from . import (
    batch,
    cold,
    edge,
    economics as econ,
    physical,
    restore,
    reuse,
    separation,
    sparse_loss,
)

CUTOFF = 0.01
HALVES = 4
VARIANTS = ("blind", "screen")


def origin(name, trial, anchor, ref):
    j = ("case9", "tree9", "case14", "case30").index(name.split("_")[0])
    rng = np.random.default_rng(14700 + 10 * (trial // 2) + j)
    scale = 0.04 if trial % 2 == 0 else 0.1
    dv, da = rng.uniform(-scale, scale, (2, *anchor["Vm"].shape))
    da[:, ref] = 0
    return dict(Vm=anchor["Vm"] + dv, Va_deg=anchor["Va_deg"] + np.rad2deg(2 * da))


def inspect(kw, build, v):
    start = perf_counter()
    bound = edge.critical(kw["case"], method.voltage(v))
    gaps = separation.witness(kw, build, v)
    maxgap = max(gaps, key=lambda q: q["gap"])
    return dict(
        line=bound,
        injection=maxgap,
        reject=bound["reject"] or maxgap["gap"] > CUTOFF,
        error=max(q["error"] for q in gaps),
        screen_s=perf_counter() - start,
    )


def path(kw, build, v, anchor, price, factor, screen):
    halvings = 0
    center = 0
    attempted = 0
    records = []
    while attempted < econ.CAP:
        s = dict(center=center, halves=halvings)
        if screen and not center:
            s["check"] = inspect(kw, build, v)
            if s["check"]["reject"]:
                records.append(dict(s, outcome="screened"))
                if halvings == HALVES:
                    break
                v = restore.blend(v, anchor)
                halvings += 1
                continue
        t = perf_counter()
        if center:
            price = econ.prices(kw, v)
        origin = v if center else cold.shape_only(build, v)
        m, dx, dy = sparse_loss.tangent(build, kw, origin, price, None, factor)
        s.update(build_s=perf_counter() - t, price=price, radius=None)
        s.update(econ.solve(m))
        attempted += 1
        if "outcome" not in s:
            s = econ.finish(m, build, kw, v, dx, dy, s)
        records.append(s)
        if s["outcome"] == "miss":
            center = attempted
            v = s["candidate"]
        elif not center and infeasible(s) and halvings < HALVES:
            v = restore.blend(v, anchor)
            halvings += 1
        else:
            break
    return records


def evaluate(key):
    case, trial, mode = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = build_opf_multistep(**kw)
    anchor, price = cold.initialize(kw, build, "angle")
    v = origin(case, trial, anchor, build.data["ref"])
    factor = physical.rectangular(physical.incidence(kw["case"]))
    ready = perf_counter()
    steps = path(kw, build, v, anchor, price, factor, mode == "screen")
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


def order(ref):
    for r in range(8):
        for j, name in enumerate(sorted(ref)):
            for mode in VARIANTS[:: 1 if (r + j) % 2 == 0 else -1]:
                yield name, r, mode


def settings():
    base, _, ref = batch.archived()
    return batch.setup_for(
        base,
        {},
        order(ref),
        dict(
            cap=econ.CAP,
            price="loss",
            cutoff=CUTOFF,
            halves=HALVES,
            solver=method.SOLVER,
        ),
        [
            __file__,
            cold.__file__,
            econ.__file__,
            physical.__file__,
            restore.__file__,
            reuse.__file__,
            separation.__file__,
            edge.__file__,
            sparse_loss.__file__,
        ],
    )


if __name__ == "__main__":
    directory, resume = batch.cli()
    if directory.name != "tangent_screen_001":
        raise ValueError("Wrong batch")
    reuse.collect(directory, resume, settings(), evaluate)
