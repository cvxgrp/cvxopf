"""Numerical incompatibility witnesses for the initial AC tangent, not nonlinear AC."""

import numpy as np
from ..correction.method import voltage


def jacobians(y, base, v):
    # First-order complex power for d = v ⊙ (a + j theta).
    s = base * v * (y @ v).conj()
    m = base * v[:, None] * (y * v[None, :]).conj()
    r = np.diag(s) + m
    t = 1j * (np.diag(s) - m)
    return (
        np.r_[s.real, s.imag],
        np.vstack((r.real, r.imag)),
        np.vstack((t.real, t.imag)),
    )


def boxes(kw):
    case = kw["case"]
    n = len(case["bus"])
    ids = {int(r[0]): i for i, r in enumerate(case["bus"])}
    lower, upper = np.zeros((2, kw["T"], 2 * n))
    for u in kw["loads"]:
        j = ids[u.bus]
        lower[:, j] -= kw["df_load_p"][u.device_id].to_numpy()
        lower[:, n + j] -= kw["df_load_q"][u.device_id].to_numpy()
    upper[:] = lower
    for u in kw["generators"]:
        if u.status:
            i = ids[u.bus]
            lower[:, i] += u.p_min_mw
            lower[:, i + n] += u.q_min_mvar
            upper[:, i] += u.p_max_mw
            upper[:, i + n] += u.q_max_mvar
    for u in kw["storage"]:
        i = ids[u.bus]
        lower[:, [i, i + n]] -= u.apparent_power_rating
        upper[:, [i, i + n]] += u.apparent_power_rating
    for u in kw["nondispatchable"]:
        i = ids[u.bus]
        upper[:, i] += kw["df_nd"][u.device_id].to_numpy()
        lower[:, i + n] -= u.apparent_power_rating
        upper[:, i + n] += u.apparent_power_rating
    return lower, upper


def interval(x, d, e):
    return np.array([np.minimum(x * d, x * e).sum(), np.maximum(x * d, x * e).sum()])


def project(b, ref, post=None):
    n = len(b) // 2
    active = np.arange(n) != ref
    t = b[:, active]
    if np.linalg.matrix_rank(t) != n - 1:
        raise ValueError("Angle basis")
    q, _ = np.linalg.qr(t)
    unit = np.ones(n)
    vectors = {"active": np.r_[unit, unit * 0], "reactive": np.r_[unit * 0, unit]}
    if post is not None:
        vectors["elastic"] = post
    for name, x in vectors.items():
        yield name, x - q @ (q.T @ x)
    a = np.linalg.lstsq(t[:n].T, -t[n:].T @ unit, rcond=None)[0]
    yield "weighted_q", np.r_[a, unit]


def witness(kw, build, point, post=None):
    data = build.data
    lo, hi = boxes(kw)
    rows = []
    for k, v in enumerate(voltage(point)):
        s, a, b = jacobians(data["Ybus"], data["baseMVA"], v)
        lower = 0.5 * ((data["vmin_arr"] / abs(v)) ** 2 - 1)
        upper = 0.5 * ((data["vmax_arr"] / abs(v)) ** 2 - 1)
        for name, x in project(
            b, data["ref"], None if post is None else post[:, k, :].ravel()
        ):
            x = x / np.max(abs(x))
            residual = np.max(abs(x @ b))
            net = interval(x @ a, lower, upper) + x @ s
            device = interval(x, lo[k], hi[k])
            gap = max(net[0] - device[1], device[0] - net[1])
            if residual > 1e-7 or not np.isfinite(gap):
                raise ValueError("Numerical drift")
            rows.append(
                dict(kind=name, k=k, net=net, device=device, gap=gap, error=residual)
            )
    return rows
