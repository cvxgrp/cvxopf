"""Reopen only failed first linearizations; no rerunning completed controls."""

from dataclasses import replace
from datetime import datetime, timezone
from time import perf_counter

import cvxpy as cp
import numpy as np
from cvxopf import build_opf_multistep, audit_socp_relaxation

from ..adaptive.run import infeasible
from ..correction import method
from . import batch, box, cold, economics as econ, radius, reuse, stress
from .audit_economic import read

MODES = ("blend", "elastic")
PREVIOUS = batch.RESULTS / "stress_001"


def voltage_anchor(u):
    return dict(Vm=abs(u), Va_deg=np.angle(u, deg=True))


def blend(center, origin):
    return voltage_anchor((method.voltage(center) + method.voltage(origin)) / 2)


def elastic_model(build, v):
    center = cold.shape_only(build, v)
    m, x, y = method.local_model(build, center, center)
    constraints = m.prob.constraints[:-4]
    score = cp.sum_squares(x) + cp.sum_squares(y)
    mismatches = []
    for target in ("p_net", "q_net"):
        (balance,) = (
            c
            for c in constraints
            if isinstance(c, cp.constraints.Equality)
            and c.args[0] is build.expressions[target]
        )
        mismatches.append(balance.expr)
        score += cp.sum_squares(balance.expr)
        constraints = [c for c in constraints if c is not balance]
    return (
        replace(m, prob=cp.Problem(cp.Minimize(score), constraints)),
        x,
        y,
        mismatches,
    )


def elastic(build, kw, v, idx):
    start = perf_counter()
    model, x, y, balances = elastic_model(build, v)
    built = perf_counter() - start
    s = dict(
        econ.solve(model),
        phase="elastic",
        build_s=built,
        center=idx,
        radius=None,
        price=None,
    )
    if "outcome" not in s:
        s = econ.finish(model, build, kw, v, x, y, s)
        if "candidate" in s:
            t = perf_counter()
            d = method.voltage(s["candidate"]) - method.voltage(v)
            r = radius.residuals(build, v, d, s["candidate"])
            test = audit_socp_relaxation(
                build, radius.tangent_data(build, v, d, s["candidate"])
            )
            physical = (
                test["complete"]
                and r["ref"] <= 1e-8
                and r["shed"] <= 1e-7
                and all(
                    q["passed"]
                    for k, q in test["residuals"].items()
                    if k not in ("edge_cones", "p_balance", "q_balance")
                )
            )
            s.update(
                tangent=r,
                optimized_residual_pu=[a.value.T for a in balances],
                outcome="restored_center" if physical else "elastic_invalid",
            )
            s["audit_s"] += perf_counter() - t
    return s


def solve(kw, build, initial, anchor, price, mode):
    # The retained failed first call consumes slot 1. A successful
    # restoration is never itself eligible to be the final point.
    v = initial
    needs_repair = True
    steps = []
    hard_center = 0
    for j in range(2, econ.CAP + 1):
        if needs_repair:
            if mode == "elastic":
                s = elastic(build, kw, v, j - 1)
                steps.append(s)
                if s["outcome"] != "restored_center":
                    break
                v = s["candidate"]
                needs_repair = False
                continue
            v = blend(v, anchor)
        x = cold.shape_only(build, v) if hard_center == 0 else v
        s = dict(stress.step(build, kw, x, price, None, hard_center), phase="hard")
        steps.append(s)
        needs_repair = infeasible(s)
        if s["outcome"] == "miss":
            hard_center, v = j, s["candidate"]
        elif not (needs_repair and not hard_center):
            break
    return steps


def previous(case, initial):
    path = batch.record(PREVIOUS, (case, initial, "open"))
    data = read(path)
    if len(data["steps"]) != 1 or not infeasible(data["steps"][0]):
        raise ValueError("Not an infeasible unboxed first tangent")
    return data, batch.fingerprint(path)


def evaluate(key):
    case, initial, mode = key
    prior, sha = previous(case, initial)
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = build_opf_multistep(**kw)
    anchor, p = cold.initialize(kw, build, "angle")
    ready = perf_counter()
    steps = solve(kw, build, prior["initial"], anchor, p, mode)
    return batch.json_value(
        dict(
            key=list(key),
            started=started,
            initial=prior["initial"],
            source=sha,
            setup_s=ready - start,
            steps=steps,
            wall_s=perf_counter() - start,
            prior_s=prior["wall_s"],
        )
    )


def settings():
    base, _, _ = batch.archived()
    setup = stress.settings()
    if read(PREVIOUS / "setup.json") != setup:
        raise ValueError("Stress setup")
    cases = {}
    for key in setup["order"]:
        if (
            key[-1] == "open"
            and read(batch.record(PREVIOUS, key))["steps"][-1]["outcome"] != "passed"
        ):
            cases[tuple(key[:2])] = previous(*key[:2])[1]
    if len(cases) != 6:
        raise ValueError("Unexpected donors")
    return batch.setup_for(
        base,
        {},
        econ.paired(cases, MODES),
        dict(donors={"_".join(k): v for k, v in cases.items()}, cap=econ.CAP),
        [
            __file__,
            cold.__file__,
            econ.__file__,
            reuse.__file__,
            box.__file__,
            stress.__file__,
            radius.__file__,
        ],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "restore_001":
        raise ValueError("Wrong batch")
    reuse.collect(path, resume, settings(), evaluate)
