"""Prospective matched test of sparse priced tangent with adaptive or wide boxes."""

from datetime import datetime, timezone
from time import perf_counter

from ..adaptive.run import infeasible
from . import (
    batch,
    cold,
    economics as econ,
    feedback,
    physical,
    restore,
    reuse,
    screen,
    sparse_loss,
)

MODES = ("fixed", "adaptive")
JOBS = (-1, *range(8, 16))
TOP = 0.256
FLOOR = 0.016


def resize(radius, motion, agreement):
    if agreement is not None:
        rho = agreement["ratio"]
        if rho is None or rho < 0.25:
            return max(FLOOR, radius * 0.5)
    if motion < 0.25 * radius:
        return max(FLOOR, radius * 0.5)
    if motion >= 0.8 * radius and (agreement is None or agreement["ratio"] >= 0.75):
        return min(TOP, 2 * radius)
    return radius


def path(kw, build, v, anchor, price, factor, adaptive):
    first = 0.128 if adaptive else TOP
    radius = first
    halves = center = used = 0
    base = None
    steps = []
    while used < econ.CAP:
        row = dict(center=center, halves=halves, radius=radius)
        if not center:
            evidence = screen.inspect(kw, build, v)
            row["check"] = evidence
            if evidence["reject"]:
                steps.append(dict(row, outcome="screened"))
                if halves >= screen.HALVES:
                    break
                v = restore.blend(v, anchor)
                halves += 1
                radius = first
                continue
        start = perf_counter()
        if center:
            price = econ.prices(kw, v)
        origin = v if center else cold.shape_only(build, v)
        m, dx, dy = sparse_loss.tangent(build, kw, origin, price, radius, factor)
        row.update(build_s=perf_counter() - start, price=price)
        row.update(econ.solve(m))
        used += 1
        if "outcome" not in row:
            row = econ.finish(m, build, kw, v, dx, dy, row)
        steps.append(row)

        if row["outcome"] == "miss":
            if adaptive:
                t = perf_counter()
                agreement = (
                    feedback.agreement(kw, build, v, base, row) if center else None
                )
                base = feedback.actual(kw, row["candidate"], row["audit"])
                radius = resize(radius, row["max_step"], agreement)
                row.update(
                    agreement=agreement,
                    next_radius=radius,
                    decision_s=perf_counter() - t,
                )
            center, v = used, row["candidate"]
        elif infeasible(row) and radius < TOP:
            radius = TOP
        elif infeasible(row) and not center and halves < screen.HALVES:
            v = restore.blend(v, anchor)
            halves += 1
            radius = first
        else:
            break
    return steps


def evaluate(key):
    case, k, mode = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = batch.build_opf_multistep(**kw)
    anchor, p = cold.initialize(kw, build, "angle")
    v = anchor if k == -1 else screen.origin(case, k, anchor, build.data["ref"])
    factor = physical.rectangular(physical.incidence(kw["case"]))
    ready = perf_counter()
    steps = path(kw, build, v, anchor, p, factor, mode == "adaptive")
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
    keys = [
        (case, k, m)
        for i, k in enumerate(JOBS)
        for j, case in enumerate(sorted(ref))
        for m in MODES[:: 1 if (i + j) % 2 == 0 else -1]
    ]
    return batch.setup_for(
        base,
        {},
        keys,
        dict(top=TOP, floor=FLOOR, cap=econ.CAP, halves=screen.HALVES),
        [
            __file__,
            cold.__file__,
            econ.__file__,
            feedback.__file__,
            physical.__file__,
            reuse.__file__,
            screen.__file__,
            sparse_loss.__file__,
            screen.edge.__file__,
            screen.separation.__file__,
            restore.__file__,
            feedback.diagnostic.__file__,
        ],
    )


if __name__ == "__main__":
    directory, resume = batch.cli()
    if directory.name != "guard_001":
        raise ValueError("Wrong batch")
    reuse.collect(directory, resume, settings(), evaluate)
