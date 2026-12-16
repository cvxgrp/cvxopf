"""Canonicalization experiment: angle initialization + priced loss tangent."""

from dataclasses import replace
from datetime import datetime, timezone
import json
from time import perf_counter

import cvxpy as cp
import numpy as np
from cvxopf import NumericalPreparation, build_opf_multistep

from ..correction import method
from . import batch, cold, economics as econ

POLICIES = ("prepared", "fresh", "reuse")


class Tangent:
    """Products at the center are computed before assignment for DPP."""

    def __init__(self, build, kw, radius=econ.RADIUS):
        data = build.data
        self.pairs = data["voltage_product_pairs"]
        t = data["T"]
        self.nodes = data["nb"], t
        self.scale = data["baseMVA"] * kw["delta"]
        x, y, w = self.x, self.y, self.w = [cp.Parameter(self.nodes) for _ in range(3)]
        a, b = self.a, self.b = [cp.Parameter((len(self.pairs), t)) for _ in range(2)]
        self.root_price = cp.Parameter(t, nonneg=True)
        dx, dy = self.dx, self.dy = cp.Variable(self.nodes), cp.Variable(self.nodes)
        i, j = self.pairs.T
        m = cp.multiply
        expressions = self.expressions = [
            w + 2 * (m(x, dx) + m(y, dy)),
            a + m(x[i], dx[j]) + m(x[j], dx[i]) + m(y[i], dy[j]) + m(y[j], dy[i]),
            b + m(y[i], dx[j]) + m(x[j], dy[i]) - m(x[i], dy[j]) - m(y[j], dx[i]),
        ]
        products = [build.variables[k] for k in ("w", "W_re", "W_im")]
        (edge,) = (
            c
            for c in build.prob.constraints
            if isinstance(c, cp.SOC)
            and c.cone_sizes() == [4] * (len(i) * t)
            and {u.id for u in c.variables()} == {u.id for u in products}
        )
        constraints = [c for c in build.prob.constraints if c is not edge]
        constraints += [v == q for v, q in zip(products, expressions, strict=True)]
        constraints += [
            dy[data["ref"]] == 0,
            build.variables["load_shed_fraction"] == 0,
            dx >= -radius,
            dx <= radius,
            dy >= -radius,
            dy <= radius,
        ]
        change = econ.conductance(data["Ybus"]) @ cp.vstack([dx, dy])
        self.loss = cp.sum_squares(m(self.root_price[None, :], change))
        self.model = replace(
            build,
            prob=cp.Problem(
                cp.Minimize(build.prob.objective.expr + self.loss), constraints
            ),
        )
        if not self.model.prob.is_dpp():
            raise ValueError("Not DPP")

    def bind(self, center, price):
        v = method.voltage(center).T
        i, j = self.pairs.T
        z = v[i] * v[j].conj()
        self.x.value, self.y.value, self.w.value = v.real, v.imag, abs(v) ** 2
        self.a.value, self.b.value = z.real, z.imag
        self.root_price.value = np.sqrt(self.scale * price)


def fixture(case, mode):
    kw = batch.history.fixture(case)
    if mode != "prepared":
        kw["options"] = replace(
            kw["options"], numerical_preparation=NumericalPreparation()
        )
    return kw


def dispatch(model, mode):
    if mode == "prepared":
        return econ.solve(model)
    start = perf_counter()
    params = {"ignore_dpp": True} if mode == "fresh" else {"enforce_dpp": True}
    try:
        model.solve(**method.SOLVER, **params, warm_start=False)
    except cp.error.SolverError as exc:
        return dict(
            solve_s=perf_counter() - start,
            exception=str(exc),
            outcome="solver_failure",
            status=None,
        )
    stats = model.prob.solver_stats
    row = dict(
        solve_s=perf_counter() - start,
        status=model.prob.status,
        compilation_s=model.prob.compilation_time,
        solver_s=stats.solve_time,
        iterations=stats.num_iters,
    )
    if row["status"] not in ("optimal", "optimal_inaccurate"):
        row["outcome"] = "solver_failure"
    return row


def evaluate(key):
    case, _, mode = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = fixture(case, mode)
    build = build_opf_multistep(**kw)
    center, price = cold.initialize(kw, build, "angle")
    origin = center
    ready = perf_counter()
    graph = Tangent(build, kw)
    prepared = perf_counter()
    steps = []
    for j in range(econ.CAP):
        clock = perf_counter()
        if j:
            price = econ.prices(kw, center)
        graph.bind(center, price)
        elapsed = perf_counter() - clock
        row = dict(
            dispatch(graph.model, mode),
            center=j,
            price=price,
            radius=econ.RADIUS,
            bind_s=elapsed,
        )
        if "outcome" not in row:
            row = econ.finish(graph.model, build, kw, center, graph.dx, graph.dy, row)
        steps.append(row)
        if row["outcome"] != "miss":
            break
        center = row["candidate"]
    return batch.json_value(
        dict(
            key=list(key),
            started=started,
            initial=origin,
            setup_s=ready - start,
            graph_s=prepared - ready,
            steps=steps,
            wall_s=perf_counter() - start,
        )
    )


def collect(path, resume, setup, fn):
    if set(setup["base"]["threads"].values()) != {"1"}:
        raise ValueError("Thread controls")
    path.mkdir(exist_ok=resume)
    manifest = path / "setup.json"
    if resume:
        if json.loads(manifest.read_text()) != setup or any(path.glob("*.started")):
            raise ValueError("Setup or interruption")
    else:
        batch.publish(manifest, setup)
    for key in setup["order"]:
        dest = batch.record(path, key)
        if dest.exists():
            row = json.loads(dest.read_text())
            if row["key"] != key or not row["steps"]:
                raise ValueError("Wrong work unit")
            continue
        marker = dest.with_suffix(".started")
        marker.touch(exist_ok=False)
        row = fn(key)
        marker.write_text(json.dumps(row, allow_nan=False) + "\n")
        marker.rename(dest)
        print(
            *key,
            len(row["steps"]),
            row["steps"][-1]["outcome"],
            round(row["wall_s"], 4),
            flush=True,
        )


def settings():
    base, _, ref = batch.archived()
    cases = {(name, 0): None for name in ref}
    return batch.setup_for(
        base,
        {},
        econ.paired(cases, POLICIES),
        dict(radius=econ.RADIUS, cap=econ.CAP, warm_start=False, solver=method.SOLVER),
        [__file__, cold.__file__, econ.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "reuse_001":
        raise ValueError("Wrong batch")
    collect(path, resume, settings(), evaluate)
