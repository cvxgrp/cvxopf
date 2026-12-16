"""Necessary rectangular step sizes for the first no-shedding AC correction."""

import numpy as np
from cvxopf.network import (
    BUS_I,
    BUS_TYPE,
    make_branch_admittance,
    make_ybus_matpower,
    reindex_case_to_consecutive,
)


def _power(v, dv, current, di, base):
    """Complex powers and their Jacobian in real rectangular coordinates."""
    return base * v * current.conj(), base * (
        dv * current.conj()[:, None] + v[:, None] * di.conj()
    )


def _bounds(excess, gradient):
    """Skip degenerate directions rather than infer infeasibility from zeros."""
    norm = abs(gradient).sum(axis=1)
    if not np.isfinite(excess).all() or not np.isfinite(norm).all():
        raise ValueError("Nonfinite support")
    return np.divide(
        np.maximum(excess, 0), norm, out=np.zeros_like(norm), where=norm > 1e-12
    )


def _profile(kw, key, units):
    frame = kw[key]
    values = frame[[u.device_id for u in units]].to_numpy(dtype=float)
    if values.shape != (kw["T"], len(units)) or not np.isfinite(values).all():
        raise ValueError(f"Invalid {key} profile")
    return values


def lower_bound(kw, point):
    """Lower bounds on the box half-width, not sufficient radii or AC certificates.

    For the early_001 fixtures only. Fixed nodal injections ignore all other
    restrictions on controllable devices; branches use one supporting direction
    per energized rated terminal. Hours are one-based and bus IDs external.
    """
    case, idx = reindex_case_to_consecutive(kw["case"])
    n, steps = len(case["bus"]), kw["T"]
    if idx is None:
        idx = {i: i for i in range(n)}
    vm, va = (np.asarray(point[key], dtype=float) for key in ("Vm", "Va_deg"))
    if steps < 1 or any(
        x.shape != (steps, n) or not np.isfinite(x).all() for x in (vm, va)
    ):
        raise ValueError("Invalid voltage trajectory")
    (ref,) = np.flatnonzero(case["bus"][:, BUS_TYPE] == 3)
    # Omit dy_ref entirely, matching the local model's fixed reference.
    dv = np.delete(np.hstack([np.eye(n), 1j * np.eye(n)]), n + ref, axis=1)
    base = case["baseMVA"]
    adm = make_branch_admittance(case)
    y = make_ybus_matpower(case, branch_admittance=adm)
    rated = adm.status & (adm.rate_a_mva > 0) & np.isfinite(adm.rate_a_mva)
    buses = kw["case"]["bus"][:, BUS_I]
    loads = kw["loads"]
    demand = _profile(kw, "df_load_p", loads) + 1j * _profile(kw, "df_load_q", loads)
    injection = np.zeros_like(vm, dtype=complex)
    for j, unit in enumerate(loads):
        injection[:, idx[unit.bus]] -= demand[:, j]
    free = {idx[u.bus] for u in kw["generators"] + kw["storage"]}
    nd = kw["nondispatchable"]
    available = _profile(kw, "df_nd", nd)
    # Zero availability fixes P, but the inverter may still supply Q.
    free_q = free | {idx[u.bus] for u in nd}
    nodal = thermal = 0.0
    nodal_hour = witness = None
    for t, v in enumerate(vm * np.exp(1j * np.deg2rad(va))):
        free_p = free | {idx[u.bus] for j, u in enumerate(nd) if available[t, j] > 0}
        fixed = [i not in group for group in (free_p, free_q) for i in range(n)]
        s, jac = _power(v, dv, y @ v, y @ dv, base)
        rhs = injection[t] - s
        a = np.vstack([jac.real, jac.imag])[fixed]
        b = np.r_[rhs.real, rhs.imag][fixed]
        # For every row h of H, |h b| <= ||h A||_1 ||d||_inf when A d = b.
        h = np.linalg.pinv(a)
        hb, ha = h @ b, h @ a
        bound = float(_bounds(abs(hb), ha).max())
        if bound > nodal:
            nodal, nodal_hour = bound, t + 1

        f, g = adm.from_bus, adm.to_bus
        for side, i, j, self_y, other_y in (
            ("from", f, g, adm.yff, adm.yft),
            ("to", g, f, adm.ytt, adm.ytf),
        ):
            current = self_y * v[i] + other_y * v[j]
            di = self_y[:, None] * dv[i] + other_y[:, None] * dv[j]
            s, jac = _power(v[i], dv[i], current, di, base)
            c = (np.exp(-1j * np.angle(s))[:, None] * jac).real
            # |S + Jd| >= |S| + c d. Also d = H b + (I - H A)d.
            excess = abs(s) - adm.rate_a_mva
            for conditioned, shift, grad in (
                (False, excess, c),
                (True, excess + c @ hb, c - c @ ha),
            ):
                values = _bounds(shift[rated], grad[rated])
                if values.max(initial=0) > thermal:
                    k = np.flatnonzero(rated)[values.argmax()]
                    thermal = float(values.max())
                    witness = dict(
                        hour=t + 1,
                        from_bus=int(buses[f[k]]),
                        to_bus=int(buses[g[k]]),
                        side=side,
                        conditioned=conditioned,
                    )
    return dict(
        nodal_pu=nodal,
        thermal_pu=thermal,
        lower_pu=max(nodal, thermal),
        nodal_hour=nodal_hour,
        thermal_witness=witness,
    )
