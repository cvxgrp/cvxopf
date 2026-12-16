"""Experiment-only local voltage-product model and exact, unmodified AC audit."""

from dataclasses import replace

import cvxpy as cp
import numpy as np
from cvxopf import recover_socp_voltage
from tests.socp_matched import objective_components

from ..oracle import OPTIONS

LIMIT = 3
TRUST = 1e-3
SOLVER = {k: v for k, v in OPTIONS.items() if k != "enforce_dpp"}
POWER = ("Pg", "Qg", "b", "b_q", "p_nd", "q_nd")
DEVICE = (*POWER, "soc", "load_shed_fraction")


def voltage(point):
    return np.asarray(point["Vm"]) * np.exp(1j * np.deg2rad(point["Va_deg"]))


def tangent(v, dx, dy, pairs):
    """Time-last real CVXPY expressions for diag, real and imaginary upper edges."""
    x, y = v.real, v.imag
    i, j = pairs.T
    mul = cp.multiply
    diag = abs(v) ** 2 + 2 * (mul(x, dx) + mul(y, dy))
    edge = v[i] * v[j].conj()
    re = (
        edge.real
        + mul(x[i], dx[j])
        + mul(x[j], dx[i])
        + mul(y[i], dy[j])
        + mul(y[j], dy[i])
    )
    im = (
        edge.imag
        + mul(y[i], dx[j])
        + mul(x[j], dy[i])
        - mul(x[i], dy[j])
        - mul(y[j], dx[i])
    )
    return diag, re, im


def local_model(build, center, origin):
    """Keep original balance, thermal, device and intertemporal constraints."""
    if (
        build.formulation != "socp"
        or not build.is_convex
        or build.temporal_assembly != "vectorized"
    ):
        raise ValueError("Expected the archived vectorized SOCP fixture")
    d, var = build.data, build.variables
    pairs = d["voltage_product_pairs"]
    products = [var[k] for k in ("w", "W_re", "W_im")]
    # Branch-end cones share the same variables, but have dimension 3, not 4.
    (edge,) = (
        c
        for c in build.prob.constraints
        if isinstance(c, cp.SOC)
        and c.cone_sizes() == [4] * (len(pairs) * d["T"])
        and {u.id for u in c.variables()} == {u.id for u in products}
    )
    constraints = [c for c in build.prob.constraints if c is not edge]
    v = voltage(center).T
    dx, dy = cp.Variable(v.shape), cp.Variable(v.shape)
    constraints.extend(
        a == b for a, b in zip(products, tangent(v, dx, dy, pairs), strict=True)
    )
    constraints += [dy[d["ref"]] == 0, var["load_shed_fraction"] == 0]
    for step in (dx, dy):
        constraints += [step >= -TRUST, step <= TRUST]

    base = d["baseMVA"]
    offset = v - voltage(origin).T
    terms = [base * (offset.real + dx), base * (offset.imag + dy)]
    for k in POWER:
        power = var[k] * base if k in ("Pg", "Qg") else var[k]
        terms.append(power - np.asarray(origin[k]).T)
    # Public soc excludes the initial state; the internal variable includes it.
    terms.append(var["soc"][:, 1:] - np.asarray(origin["soc"]).T)
    objective = sum(cp.sum_squares(delta) for delta in terms)
    problem = cp.Problem(cp.Minimize(objective), constraints)
    if not problem.is_dcp():
        raise ValueError("Nonconvex correction model")
    return replace(build, prob=problem), dx, dy


def audit(build, kw, point):
    """Rebuild rank-one products from actual voltage, never tangent products."""
    v = voltage(point)
    i, j = build.data["voltage_product_pairs"].T
    z = v[:, i] * v[:, j].conj()
    result = dict(point, w=abs(v) ** 2, W_re=z.real, W_im=z.imag)
    check = recover_socp_voltage(build, result)
    if not check["available"] or not check["ac_audit"]["complete"]:
        raise ValueError("Missing physical evidence")
    costs = objective_components(dict(case=kw["case"], kwargs=kw), point)
    fraction = np.asarray(point["load_shed_fraction"])
    ens = kw["delta"] * np.sum(kw["df_load_p"].to_numpy() * fraction)
    ok = (
        check["exact_product_recovery"]
        and check["ac_feasible"]
        and np.max(abs(fraction)) <= 1e-7
        and abs(ens) <= 1e-5
    )
    return dict(
        passed=bool(ok),
        exact=check["exact_product_recovery"],
        feasible=check["ac_feasible"],
        residuals=check["ac_audit"]["residuals"],
        tolerances=check["tolerances"],
        cost=sum(costs.values()),
        components=costs,
        ens_mwh=ens,
    )


def movement(origin, point):
    changes = {k: float(np.max(abs(np.asarray(point[k]) - origin[k]))) for k in DEVICE}
    changes["voltage_pu"] = float(np.max(abs(voltage(point) - voltage(origin))))
    return changes
