"""Minimum first-tangent radius diagnostic. These dispatches are not AC results."""

from dataclasses import replace
from time import perf_counter

import cvxpy as cp
import numpy as np
from cvxopf import audit_socp_relaxation, extract_results

from . import batch
from ..correction import method

MAXVAR = 1000.0


def minimum_model(build, point):
    model, dx, dy = method.local_model(build, point, point)
    faces = model.prob.constraints[-4:]
    if [c.variables()[0].id for c in faces] != [dx.id, dx.id, dy.id, dy.id]:
        raise ValueError("Changed local box structure")
    radius = cp.Variable(nonneg=True, name="radius")
    constraints = model.prob.constraints[:-4] + [
        dx >= -radius,
        dx <= radius,
        dy >= -radius,
        dy <= radius,
    ]
    return (
        replace(model, prob=cp.Problem(cp.Minimize(radius), constraints)),
        dx,
        dy,
        radius,
    )


def tangent_data(build, origin, delta, devices):
    v = method.voltage(origin)
    i, j = build.data["voltage_product_pairs"].T
    z = (
        v[:, i] * v[:, j].conj()
        + delta[:, i] * v[:, j].conj()
        + v[:, i] * delta[:, j].conj()
    )
    return dict(
        devices, w=abs(v) ** 2 + 2 * (v.conj() * delta).real, W_re=z.real, W_im=z.imag
    )


def residuals(build, origin, delta, devices):
    result = tangent_data(build, origin, delta, devices)
    audit = audit_socp_relaxation(build, result)
    if not audit["available"] or not audit["complete"]:
        raise ValueError("Missing tangent audit")
    r = audit["residuals"]
    # The historical model replaces the voltage-product cone by tangency.
    required = {k: v for k, v in r.items() if k != "edge_cones"}
    dy = abs(delta[:, build.data["ref"]].imag).max()
    shed = np.max(abs(np.asarray(devices["load_shed_fraction"])))
    return dict(
        passed=bool(
            all(v["passed"] for v in required.values()) and dy <= 1e-8 and shed <= 1e-7
        ),
        maxima={k: v["maximum"] for k, v in required.items()},
        ref=dy,
        shed=shed,
        omitted_cone=r["edge_cones"]["maximum"],
        actual=max(abs(delta.real).max(), abs(delta.imag).max()),
    )


def canonical(model):
    data, _, _ = model.prob.get_problem_data(
        cp.CLARABEL, ignore_dpp=True, canon_backend=model.canonicalization_backend
    )
    dims = data["dims"]
    c = data["c"]
    if (
        len(c) != sum(v.size for v in model.prob.variables())
        or np.count_nonzero(c) != 1
        or c.sum() != 1
        or ("P" in data and data["P"].nnz)
        or (dims.zero + dims.nonneg + sum(dims.soc) != len(data["b"]))
    ):
        raise ValueError("Expected explicit linear conic model")
    return data


def restored_dual(model):
    e = model.preparation_evidence
    z = np.zeros(e.coordinates.row_count)
    z[e.coordinates.kept] = e.row_scale * e.native["z"]
    z[e.coordinates.dropped] = e.checks["reconstructed_equality_duals"]
    return z


def dual_lower(data, raw):
    """Enforce cone signs, and charge residual stationarity at a box bound."""
    z = np.asarray(raw, dtype=float).copy()
    dims = data["dims"]
    offset = dims.zero + dims.nonneg
    z[dims.zero : offset] = np.maximum(z[dims.zero : offset], 0.0)
    for k in dims.soc:
        block = z[offset : offset + k]
        block[0] = max(block[0], np.linalg.norm(block[1:]) * (1 + 1e-13) + 1e-15)
        offset += k
    if z.shape != data["b"].shape or offset != len(z) or not np.isfinite(z).all():
        raise ValueError("Bad multiplier")
    err = data["c"] + data["A"].T @ z
    reduced = -data["b"] @ z
    penalty = MAXVAR * np.linalg.norm(err, 1)
    return dict(
        lower=max(0.0, min(1.0, reduced - penalty - 1e-9)),
        dual=reduced,
        penalty=penalty,
        shift=np.max(abs(z - raw)),
    )


def experiment(policy, build, kw, origin):
    start = perf_counter()
    model, dx, dy, r = minimum_model(build, origin)
    ready = perf_counter()
    row = dict(build_s=ready - start)
    try:
        model.solve(**method.SOLVER)
    except cp.error.SolverError as exc:
        row["exception"] = str(exc)
    end = perf_counter()
    row.update(solve_s=end - ready, status=model.prob.status)
    ev = model.preparation_evidence
    if ev:
        row["native"] = {
            k: v if not isinstance(v, float) or np.isfinite(v) else str(v)
            for k, v in ev.native.items()
            if k not in ("x", "z", "s")
        }
    if "exception" in row or model.prob.status not in ("optimal", "optimal_inaccurate"):
        return [dict(row, outcome="solver_failure")]
    result = extract_results(model)
    if any(
        x is None or not np.isfinite(x).all()
        for x in [dx.value, dy.value, r.value, *(result[k] for k in method.DEVICE)]
    ):
        return [dict(row, outcome="unusable_primal")]
    delta = (dx.value + 1j * dy.value).T
    devices = {k: result[k] for k in method.DEVICE}
    audit = residuals(build, origin, delta, devices)
    z = restored_dual(model)
    data = canonical(model)
    check = dual_lower(data, z)
    row.update(
        devices=devices,
        real=delta.real,
        imag=delta.imag,
        radius=float(r.value),
        z=z,
        bracket=check,
        tangent=audit,
        audit_s=perf_counter() - end,
    )
    valid = (
        audit["passed"]
        and audit["actual"] <= r.value + 1e-8
        and check["lower"] <= audit["actual"] + 1e-8
    )
    return [dict(row, outcome="tangent_checked" if valid else "rejected")]


def settings(base, cases):
    return batch.setup_for(
        base, cases, [(*k, "minimum") for k in cases], dict(maxvar=MAXVAR), [__file__]
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "radius_001":
        raise ValueError("Wrong run")
    base, cases, _ = batch.archived()
    batch.execute(path, settings(base, cases), cases, experiment, resume)
