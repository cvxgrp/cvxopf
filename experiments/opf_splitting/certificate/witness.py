"""AC Lagrangian witnesses for the eight fixed three-hour examples only."""

import numpy as np
from scipy.optimize import lsq_linear
from ..trust import stationarity as st


def fit(kw, point, rows, width=1e-4, *, clip=False):
    """Fit on the no-shed face. Evaluate the bound on the full device domain."""
    values, jac, m, labels = rows
    g = jac[0]
    slack = -values[1 + m :]
    active = slack <= width
    normals = np.vstack([jac[1 : 1 + m], jac[m + 1 :][active]])
    lengths = np.linalg.norm(normals, axis=1)
    A = (normals / lengths[:, None]).T
    if clip:
        x = np.linalg.lstsq(A, -g, rcond=1e-11)[0]
    else:
        # Match stationarity in the archived coordinates and price x slack
        # in objective units. Equalities unrestricted; all other signs fixed.
        penalty = np.diag(slack[active] / lengths[m:])
        design = np.vstack([A, np.pad(penalty, ((0, 0), (m, 0)))])
        target = np.r_[-g, np.zeros(active.sum())]
        fit = lsq_linear(
            design,
            target,
            bounds=(np.r_[np.full(m, -np.inf), np.zeros(active.sum())], np.inf),
            method="bvls",
            tol=1e-13,
        )
        if not fit.success:
            raise ValueError(fit.message)
        x = fit.x
    mu = np.zeros(len(labels))
    mu[active] = np.maximum(0, x[m:] / lengths[m:])
    eq = x[:m] / lengths[:m]
    z = st.voltage(point)
    T, n = z.shape
    p, q = eq[: 2 * T * n].reshape(2, T, n)

    def part(label):
        return mu[labels == label].reshape(T, -1)

    M = kw["case"]["baseMVA"]
    d = (part("V_upper") - part("V_lower")) * M / (2 * abs(z))
    case, _ = st.reindex_case_to_consecutive(kw["case"])
    a = st.make_branch_admittance(case)
    fr, to = a.from_bus, a.to_bus

    def thermal(name, i, j, own, other):
        flow = z[:, i] * (own * z[:, i] + other * z[:, j]).conj()
        return part(name) * np.exp(1j * np.angle(flow))

    w = dict(
        p=p,
        q=q,
        d=d,
        gamma=eq[2 * T * n + T],
        fr=thermal("from", fr, to, a.yff, a.yft),
        to=thermal("to", to, fr, a.ytt, a.ytf),
    )
    grad = g + jac[1:].T @ np.r_[eq, mu]
    ratio = np.linalg.norm(grad) / np.linalg.norm(g)
    if clip:
        np.testing.assert_allclose(
            ratio, st.diagnose(kw, rows, width)["relative"], atol=1e-9
        )
    # Ignore reference-row price; the unanchored physical voltage is free.
    eq[2 * T * n : 2 * T * n + T] = 0
    grad = (g + jac[1:].T @ np.r_[eq, mu]).reshape(2, T, -1)
    Hv = (matrices(kw, w) @ z[..., None])[..., 0]
    np.testing.assert_allclose(
        (grad[0] + 1j * grad[1])[:, :n] * M, 2 * Hv, atol=1e-8, rtol=0
    )
    return w, dict(
        relative=ratio,
        complementarity=max(abs(mu * slack)),
        width=width,
        active=int(active.sum()),
        negative_before_clip=int((x[m:] < 0).sum()),
        mu=mu,
        coefficients=x / lengths,
    )


def matrices(kw, w):
    case, _ = st.reindex_case_to_consecutive(kw["case"])
    M = case["baseMVA"]
    a = st.make_branch_admittance(case)
    y = st.make_ybus_matpower(case)
    H = M * (w["p"] + 1j * w["q"])[:, :, None] * y
    for f, i, j, u, v in [
        (w["fr"], a.from_bus, a.to_bus, a.yff, a.yft),
        (w["to"], a.to_bus, a.from_bus, a.ytt, a.ytf),
    ]:
        for A, t in zip(H, f, strict=True):
            np.add.at(A, (i, i), M * t * u)
            np.add.at(A, (i, j), M * t * v)
    H = (H + H.conj().transpose(0, 2, 1)) * 0.5
    pos = np.arange(H.shape[1])
    H[:, pos, pos] += w["d"]
    return H


def pack(w):
    return {
        k: (np.stack([v.real, v.imag]) if np.iscomplexobj(v) else v)
        for k, v in w.items()
    }


def unpack(payload):
    w = {k: np.asarray(v) for k, v in payload.items()}
    for k in ("fr", "to"):
        w[k] = w[k][0] + 1j * w[k][1]
    return w


def support(kw, w):
    """Exact separable minima; drop intermediate SoC boxes only in the bound."""
    case, idx = st.reindex_case_to_consecutive(kw["case"])
    p, q, d, gamma = w["p"], w["q"], w["d"], w["gamma"]
    lo, hi = case["bus"][:, 12] ** 2, case["bus"][:, 11] ** 2
    a = st.make_branch_admittance(case)
    (B,) = kw["storage"]
    assert (
        kw["delta"] == 1 and B.terminal_constraint == "equality" and B.aging_weight >= 0
    )
    j = idx[B.bus]
    disk = np.hypot(np.maximum(0, abs(p[:, j] - gamma) - B.aging_weight), q[:, j])
    pieces = dict(
        voltage=-np.maximum(d * lo, d * hi).sum(),
        thermal=-((abs(w["fr"]) + abs(w["to"])) * a.rate_a_mva).sum(),
        battery=gamma * (B.terminal_soc - B.initial_soc)
        - B.apparent_power_rating * disk.sum(),
        generation=0.0,
        renewable=0.0,
        load=0.0,
    )
    for load in kw["loads"]:
        j = idx[load.bus]
        P = kw["df_load_p"][load.device_id].values
        Q = kw["df_load_q"][load.device_id].values
        pieces["load"] += np.minimum(
            p[:, j] * P + q[:, j] * Q, P * load.shedding_cost_per_mwh
        ).sum()
    for gen, (c2, c1, c0) in zip(
        kw["generators"], case["gencost"][:, 4:7], strict=True
    ):
        assert gen.status and c2 > 0 and gen.cost_coeffs == (c0, c1, c2)
        j = idx[gen.bus]
        x = np.clip((p[:, j] - c1) / (2 * c2), gen.p_min_mw, gen.p_max_mw)
        pieces["generation"] += (
            (c2 * x + c1 - p[:, j]) * x
            + c0
            - np.maximum(q[:, j] * gen.q_min_mvar, q[:, j] * gen.q_max_mvar)
        ).sum()
    for gen in kw["nondispatchable"]:
        j = idx[gen.bus]
        R = gen.apparent_power_rating
        cap = np.minimum(R, kw["df_nd"][gen.device_id].values)
        h = np.hypot(p[:, j], q[:, j])
        x = np.clip(R * p[:, j] / np.where(h == 0, 1, h), 0, cap)
        pieces["renewable"] -= (
            p[:, j] * x + abs(q[:, j]) * np.sqrt(np.maximum(0, R**2 - x**2))
        ).sum()
    return pieces


def measure(kw, w, point, cost):
    H = matrices(kw, w)
    z = st.voltage(point)
    eigs = np.linalg.eigvalsh(H)
    floor = eigs[:, 0] - 100 * H.shape[1] * np.finfo(float).eps * np.maximum(
        1, np.linalg.norm(H, axis=(1, 2))
    )
    correction = np.minimum(floor, 0) * (kw["case"]["bus"][:, 11] ** 2).sum()
    pieces = support(kw, w)
    estimate = sum(pieces.values()) + correction.sum()
    return dict(
        witness=pack(w),
        terms=pieces,
        spectrum=eigs,
        correction=correction,
        Hv=np.linalg.norm((H @ z[..., None])[..., 0], axis=1),
        numerical_lower=estimate,
        gap_pct=100 * (cost - estimate) / cost,
    )


def capture(model):
    """CVXPY original-coordinate duals. For fixed rows see preparation inverse."""
    import cvxpy as cp

    cs = model.prob.constraints
    raw = [c.dual_value for c in cs]
    M = model.data["baseMVA"]
    T = model.data["T"]
    n = model.data["nb"]
    nl = model.data["nl"]
    assert cs[0].args[1] is cs[1].args[0] is model.variables["w"]
    assert cs[4].args[0] is model.expressions["p_net"]
    assert cs[5].args[0] is model.expressions["q_net"]
    assert len(model.data["constrained_branch_indices"]) == nl
    (terminal,) = (
        c
        for c in cs
        if isinstance(c, cp.constraints.Equality)
        and c.shape == ()
        and {a.id for a in c.variables()} == {model.variables["soc"].id}
    )
    assert terminal.args[1].is_constant()
    out = dict(
        p=raw[4].T / M,
        q=raw[5].T / M,
        d=(raw[1] - raw[0]).T,
        gamma=-float(terminal.dual_value),
    )
    assert out["p"].shape == (T, n)
    for side, c in zip(("fr", "to"), cs[2:4]):
        assert (
            isinstance(c, cp.SOC) and c.axis == 0 and c.cone_sizes() == [3] * (nl * T)
        )
        x, y = c.dual_value[1]
        out[side] = -(x + 1j * y).reshape(T, nl) / M
    # Use the norm of the vector multiplier for the support function.
    return out, raw
