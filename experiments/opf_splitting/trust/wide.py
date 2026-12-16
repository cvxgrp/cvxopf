"""Counterfactual call-count replay, sharing only identical leading solves."""

from time import perf_counter

from . import (
    batch,
    cold,
    economics as econ,
    feedback,
    guard,
    physical,
    reuse,
    screen,
    sparse_loss,
)
from .audit_economic import read
from ..adaptive.run import infeasible

BASE = batch.RESULTS / "guard_001"


def donor(key):
    case, k, _ = key
    f = batch.record(BASE, (case, k, "fixed"))
    return read(f), batch.fingerprint(f)


def evaluate(key):
    prior, sha = donor(key)
    case, k, _ = key
    t = perf_counter()
    kw = batch.history.fixture(case)
    build = batch.build_opf_multistep(**kw)
    factor = physical.rectangular(physical.incidence(kw["case"]))
    anchor, p = cold.initialize(kw, build, "angle")
    v = prior["initial"]
    active = False
    radius = guard.TOP
    center = paid = 0
    steps = []
    previous = None
    for i in range(econ.CAP + screen.HALVES):
        if radius != guard.TOP:
            active = True
        if not active:
            record = dict(prior["steps"][i], shared=True)
            if record["outcome"] == "screened" or infeasible(record):
                steps.append(record)
                paid += int(infeasible(record))
                v = guard.restore.blend(v, anchor)
                continue
        else:
            if not center:
                raise ValueError("Prefix must include first candidate")
            start = perf_counter()
            p = econ.prices(kw, v)
            m, dx, dy = sparse_loss.tangent(build, kw, v, p, radius, factor)
            elapsed = perf_counter() - start
            record = dict(
                econ.solve(m),
                price=p,
                build_s=elapsed,
                center=center,
                shared=False,
                radius=radius,
            )
            if "outcome" not in record:
                record = econ.finish(m, build, kw, v, dx, dy, record)
        paid += 1
        steps.append(record)
        if record["outcome"] == "miss":
            agreement = (
                feedback.agreement(kw, build, v, previous, record) if center else None
            )
            previous = feedback.actual(kw, record["candidate"], record["audit"])
            radius = guard.resize(radius, record["max_step"], agreement)
            record.update(agreement=agreement, next_radius=radius)
            center, v = paid, record["candidate"]
        elif infeasible(record) and radius < guard.TOP:
            radius = guard.TOP
        else:
            break
        if paid >= econ.CAP:
            break
    return batch.json_value(
        dict(
            key=list(key),
            source=sha,
            steps=steps,
            paid=paid,
            replay_only=True,
            wall_s=perf_counter() - t,
        )
    )


def settings():
    parent = guard.settings()
    if read(BASE / "setup.json") != parent:
        raise ValueError("Original study mismatch")
    keys = [(n, k, "wide") for n, k, m in parent["order"] if m == "fixed"]
    sources = {f"{n}_{k}": donor((n, k, m))[1] for n, k, m in keys}
    return batch.setup_for(
        parent["base"],
        {},
        keys,
        dict(ceiling=guard.TOP, cap=econ.CAP, sources=sources),
        [
            __file__,
            guard.__file__,
            screen.__file__,
            feedback.__file__,
            sparse_loss.__file__,
        ],
    )


if __name__ == "__main__":
    directory, resume = batch.cli()
    if directory.name != "wide_001":
        raise ValueError("Wrong batch")
    reuse.collect(directory, resume, settings(), evaluate)
