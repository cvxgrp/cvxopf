"""Two exact zero-service substitutions in the same angle/DPP experiment."""

from dataclasses import replace
from datetime import datetime, timezone
from time import perf_counter

import cvxpy as cp
import numpy as np
from cvxopf import build_opf_multistep, extract_results

from ..correction import method
from . import batch, cold, economics as econ, reuse

MODES = ("no_cost", "no_var")


def graph_for(kw, build, mode, radius=econ.RADIUS):
    if mode not in MODES or len(kw["loads"]) != build.data["nsheddable"]:
        raise ValueError("Requires the original full-shedding fixture")
    if mode == "no_cost":
        graph = reuse.Tangent(build, kw, radius)
        constraints = graph.model.prob.constraints
        solver_build = build
    else:
        fixed = [replace(u, shedding_cost_per_mwh=None) for u in kw["loads"]]
        solver_build = build_opf_multistep(**dict(kw, loads=fixed))
        if (
            solver_build.data["nsheddable"]
            or "load_shed_fraction" in solver_build.variables
        ):
            raise ValueError("Expected full substitution")
        # Supply the zero substitution to the tangent constructor, then
        # omit exactly that constant tautology from the solved graph.
        zero = cp.Constant(np.zeros(build.variables["load_shed_fraction"].shape))
        tmp = replace(
            solver_build,
            variables=dict(solver_build.variables, load_shed_fraction=zero),
        )
        graph = reuse.Tangent(tmp, kw, radius)
        constraints = list(graph.model.prob.constraints)
        removed = constraints.pop(-5)
        if removed.variables() or not removed.value() or removed.shape != zero.shape:
            raise ValueError("Substitution contract drift")
    obj = (
        solver_build.expressions["generator_cost"]
        + solver_build.expressions["storage_cost"]
    )
    graph.model = replace(
        solver_build, prob=cp.Problem(cp.Minimize(obj + graph.loss), constraints)
    )
    return graph


def finish(graph, build, kw, center, row):
    start = perf_counter()
    result = extract_results(graph.model)
    if graph.model.data["nsheddable"] == 0:
        result["load_shed_fraction"] = np.zeros_like(kw["df_load_p"].to_numpy())
    if any(
        x is None or not np.isfinite(x).all()
        for x in [graph.dx.value, graph.dy.value, *(result[k] for k in method.DEVICE)]
    ):
        return dict(row, outcome="unusable_primal", audit_s=perf_counter() - start)
    delta = (graph.dx.value + 1j * graph.dy.value).T
    v = method.voltage(center) + delta
    point = dict(
        Vm=abs(v), Va_deg=np.angle(v, deg=True), **{k: result[k] for k in method.DEVICE}
    )
    audit = method.audit(build, kw, point)
    row.update(
        audit=audit,
        candidate=point,
        outcome="passed" if audit["passed"] else "miss",
        objective=float(graph.model.prob.value),
        omitted_mw=econ.losses(build, delta),
        max_step=max(abs(delta.real).max(), abs(delta.imag).max()),
    )
    row["audit_s"] = perf_counter() - start
    return row


def solve(graph, kw, build, center, price, radius=econ.RADIUS, mode="reuse"):
    steps = []
    for j in range(econ.CAP):
        t = perf_counter()
        if j:
            price = econ.prices(kw, center)
        graph.bind(center, price)
        elapsed = perf_counter() - t
        row = dict(
            reuse.dispatch(graph.model, mode),
            center=j,
            price=price,
            radius=radius,
            bind_s=elapsed,
        )
        if "outcome" not in row:
            row = finish(graph, build, kw, center, row)
        steps.append(row)
        if row["outcome"] != "miss":
            break
        center = row["candidate"]
    return steps


def evaluate(key):
    case, _, mode = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = reuse.fixture(case, "reuse")
    build = build_opf_multistep(**kw)
    center, price = cold.initialize(kw, build, "angle")
    ready = perf_counter()
    graph = graph_for(kw, build, mode)
    prepared = perf_counter()
    steps = solve(graph, kw, build, center, price)
    return batch.json_value(
        dict(
            key=list(key),
            started=started,
            initial=center,
            setup_s=ready - start,
            graph_s=prepared - ready,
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
        econ.paired(cases, MODES),
        dict(radius=econ.RADIUS, cap=econ.CAP, warm_start=False, solver=method.SOLVER),
        [__file__, cold.__file__, econ.__file__, reuse.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "service_001":
        raise ValueError("Wrong batch")
    reuse.collect(path, resume, settings(), evaluate)
