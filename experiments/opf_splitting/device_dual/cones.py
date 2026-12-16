"""Device-blind dual proposal and exact replay on CVXPY's support lift."""

from dataclasses import replace
from fractions import Fraction as F

import cvxpy as cp
import numpy as np
from cvxpy.reductions.dcp2cone.canonicalizers.suppfunc_canon import suppfunc_canon
from cvxpy.reductions.eval_params import EvalParams

from cvxopf._component_adapter import (
    ACNetworkState,
    PreparationContext,
    VectorizedContext,
)
from cvxopf._component_adapters import component_requests
from cvxopf._component_assembly import (
    aggregate_vectorized_contributions,
    assemble_component_vectorized,
    integrate_vectorized_stage_cost_rate,
    prepare_components,
)

from .cases import BASE

MARGIN = 1e-7


def native(probe, base=BASE):
    """Same AC adapters as the production builder, without power-flow equations."""
    T, delta = len(probe.p), probe.delta
    prep = PreparationContext(base, 1, {7: 0}, frozenset([7]), T, delta, True)
    context = VectorizedContext(
        "ac",
        T,
        delta,
        base,
        prep.ext_to_int,
        ACNetworkState(cp.Variable((1, T)), (), False),
    )
    def assemble(**units):
        parts = prepare_components(component_requests("ac", **units), "ac", prep)
        return assemble_component_vectorized(parts, context)

    units = probe.units()
    batteries = units.pop("storage_units", ())
    terms = dict(assemble(**units))
    # Published dual witnesses address rows and columns in the original per-device order.
    for i, unit in enumerate(batteries):
        term = assemble(generators=[], storage_units=[unit])["storage"]
        model = term.model
        if unit.has_losses:
            disk, lower, upper, charge, discharge = model.operating_constraints
            model = replace(model, operating_constraints=(charge, discharge, lower, upper, disk))
        # This experiment consumes the graph only. Public result names are fleet-wide.
        terms[f"storage_{i}"] = replace(term, variables={}, variable_specs={}, model=model)
    model = aggregate_vectorized_contributions(terms).model
    assert not model.network_constraints and model.horizon.terminal_cost is None
    assert not model.exact_boxes
    cost = integrate_vectorized_stage_cost_rate(model.stage_cost_rate, delta)
    exports = base * cp.hstack(
        [cp.vec(x, order="F") for x in (model.injection.p_pu, model.injection.q_pu)]
    )
    constraints = [*model.operating_constraints, *model.horizon.constraints]
    prices = delta * np.array(probe.p + probe.q)
    assert (
        all(c.is_dcp() for c in constraints)
        and cost.is_convex()
        and exports.is_affine()
    )
    direct = cp.Problem(cp.Minimize(cost - prices @ exports), constraints)
    point = cp.Variable(2 * T + 1)
    graph = cp.Problem(
        cp.Minimize(0), [*constraints, point[:-1] == exports, cost <= point[-1]]
    )
    # SuppFunc forbids Parameters in its set. Specialize the bound inverse base
    # at this exact build, without copying its formula or altering the primal.
    frozen, _ = EvalParams().apply(graph)
    assert not frozen.parameters()
    h = cp.suppfunc(point, frozen.constraints)
    return direct, h, np.r_[prices, -1.0]


def support_problem(h, w):
    # A variable direction forces canonicalization. Never read atom.value:
    # CVXPY 1.9.3 would solve the original support problem at rounded prices.
    y = cp.Variable(w.size)
    level = cp.Variable()
    return cp.Problem(cp.Minimize(level), [y == w, h(y) <= level])


def lift(h, w):
    A, b, k = h.conic_repr_of_set()
    if len(k["exp"]) or len(k["psd"]):
        raise ValueError("Only zero/nonnegative/Lorentz supported")
    head = list(map(int, k["nonneg"]))
    soc = [list(map(int, idx)) for idx in k["soc"]]
    return dict(
        matrix=A.toarray().tolist(),
        b=b.tolist(),
        direction=np.pad(w, (0, A.shape[1] - w.size)).tolist(),
        nonneg=head,
        soc=soc,
    )


def witness_problem(h, w, cone):
    """Expose the very same CVXPY canonicalizer's eta; add only safety margins."""
    y = cp.Constant(w)
    atom = h(y)
    cost, constraints = suppfunc_canon(atom, [y])
    eta = atom._eta
    pos = cone["nonneg"]
    if pos:
        constraints.append(eta[pos] >= MARGIN)
    for head, *tail in cone["soc"]:
        constraints.append(cp.SOC(eta[head] - MARGIN, eta[tail]))
    return cp.Problem(cp.Minimize(cost), constraints), eta


def stationarity(cone):
    return np.array(
        [[F(v) for v in col] for col in zip(*cone["matrix"], strict=True)], dtype=object
    )


def repair(cone, proposal):
    """Solve A.T delta = -w-A.T eta exactly. Free corrections are zero."""
    A = stationarity(cone)
    eta = np.array(list(map(F, proposal)), dtype=object)
    rhs = -np.array(list(map(F, cone["direction"])), dtype=object) - A @ eta
    pivots = []
    for j in range(A.shape[1]):
        i = len(pivots)
        if i == A.shape[0]:
            break
        k = max(range(i, len(rhs)), key=lambda t: abs(A[t, j]))
        if not A[k, j]:
            continue
        A[[i, k]] = A[[k, i]]
        rhs[[i, k]] = rhs[[k, i]]
        rhs[i] /= A[i, j]
        A[i] = A[i] / A[i, j]
        for t in range(len(rhs)):
            if t != i and A[t, j]:
                rhs[t] -= A[t, j] * rhs[i]
                A[t] -= A[t, j] * A[i]
        pivots.append(j)
    if any(rhs[len(pivots) :]):
        raise ValueError("inconsistent stationarity equations")
    eta[pivots] += rhs[: len(pivots)]
    return list(eta)


def check(cone, eta):
    """A[z;aux]+b in K. A.T eta = -[direction;0], eta in K*."""
    if len(eta) != len(cone["b"]) or any(not isinstance(x, F) for x in eta):
        raise ValueError("expected exact lift multipliers")
    if any(
        stationarity(cone) @ eta
        + np.array(list(map(F, cone["direction"])), dtype=object)
    ):
        raise ValueError("stationarity")
    if any(eta[i] < 0 for i in cone["nonneg"]):
        raise ValueError("orthant")
    for i, *js in cone["soc"]:
        if eta[i] < 0 or eta[i] ** 2 < sum(eta[j] ** 2 for j in js):
            raise ValueError("Lorentz cone")
    return -sum(F(b) * y for b, y in zip(cone["b"], eta, strict=True))
