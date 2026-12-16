"""Maximize a voltage-subspace dual; check every proposal on the full space."""

from dataclasses import replace
from time import perf_counter
import cvxpy as cp
import numpy as np
from scipy.linalg import null_space
from ..trust import guard, reuse, batch
from . import refine, run, witness as wit


def prices(kw, prior):
    """Restricted search: free bus prices, diagonal on near-active voltage faces,
    keep only material line prices. Check all supports in original units later.
    """
    case, idx = wit.st.reindex_case_to_consecutive(kw["case"])
    n = len(idx)
    T = kw["T"]
    lo, hi = case["bus"][:, 12] ** 2, case["bus"][:, 11] ** 2
    a = wit.st.make_branch_admittance(case)
    p = cp.Variable((T, n))
    q = cp.Variable((T, n))
    d = cp.Variable((T, n))
    gamma = cp.Variable()
    cs = [d[abs(prior["d"]) < 1e-4] == 0]
    value = -cp.sum(cp.maximum(cp.multiply(d, lo), cp.multiply(d, hi)))
    (B,) = kw["storage"]
    k = idx[B.bus]
    u = cp.Variable(T, nonneg=True)
    cs.append(u >= cp.abs(p[:, k] - gamma) - B.aging_weight)
    value += gamma * (
        B.terminal_soc - B.initial_soc
    ) - B.apparent_power_rating * cp.sum(cp.norm(cp.vstack([u, q[:, k]]), axis=0))
    for load in kw["loads"]:
        j = idx[load.bus]
        P = kw["df_load_p"][load.device_id].values
        Q = kw["df_load_q"][load.device_id].values
        # No shedding is assumed by this search only. Full box when scoring.
        value += P @ p[:, j] + Q @ q[:, j]
    for g, (c2, c1, c0) in zip(kw["generators"], case["gencost"][:, 4:7], strict=True):
        j = idx[g.bus]
        # Generator box dual. Minimize remaining quadratic over all R.
        low = cp.Variable(T, nonneg=True)
        h = cp.Variable(T, nonneg=True)
        value += (
            T * c0
            + g.p_min_mw * cp.sum(low)
            - g.p_max_mw * cp.sum(h)
            - cp.sum_squares(p[:, j] + low - h - c1) / (4 * c2)
        )
        value -= cp.sum(cp.maximum(q[:, j] * g.q_min_mvar, q[:, j] * g.q_max_mvar))
    for g in kw["nondispatchable"]:
        j = idx[g.bus]
        cap = kw["df_nd"][g.device_id].values
        # Min over disk after pricing the availability upper bound.
        # Lower price eliminated using positive part of remaining price.
        h = cp.Variable(T, nonneg=True)
        a_pos = cp.Variable(T, nonneg=True)
        cs.append(a_pos >= p[:, j] - h)
        value -= cap @ h + g.apparent_power_rating * cp.sum(
            cp.norm(cp.vstack([a_pos, q[:, j]]), axis=0)
        )
    device = dict(p=p, q=q, d=d, gamma=gamma)
    # Stabilize unobserved price directions until enough cuts accumulate.
    value -= sum(cp.sum_squares(device[k] - prior[k]) for k in ("p", "q"))
    value -= 1e-6 * cp.sum_squares(d - prior["d"])
    active = []
    for side in ["fr", "to"]:
        mask = np.flatnonzero(np.max(abs(prior[side]), axis=0) > 1e-5)
        active.append(mask)
        if len(mask):
            x, y = cp.Variable((T, len(mask))), cp.Variable((T, len(mask)))
            value -= cp.sum(
                cp.multiply(
                    cp.norm(
                        cp.vstack([cp.vec(x, order="C"), cp.vec(y, order="C")]), axis=0
                    ),
                    np.tile(a.rate_a_mva[mask], T),
                )
            )
            device[side] = (x, y)
    return value, cs, device, active


def coefficients(kw, active):
    """Map each hourly price vector into the Hermitian matrix linearly."""
    case, idx = wit.st.reindex_case_to_consecutive(kw["case"])
    n = len(idx)
    nl = len(case["branch"])
    k = 3 * n + 2 * sum(map(len, active))
    mat = np.eye(k)
    p, q, d = np.split(mat[:, : 3 * n], 3, axis=1)
    w = dict(p=p, q=q, d=d)
    offset = 3 * n
    for side, cols in zip(("fr", "to"), active):
        c = len(cols)
        z = np.zeros((k, nl), complex)
        z[:, cols] = (
            mat[:, offset : offset + c] + 1j * mat[:, offset + c : offset + 2 * c]
        )
        w[side] = z
        offset += 2 * c
    return wit.matrices(kw, w)


def to_witness(dev, prior, active):
    w = {key: x.value for key, x in dev.items() if key not in ("fr", "to")}
    for side, cols in zip(("fr", "to"), active):
        w[side] = np.zeros_like(prior[side])
        if len(cols):
            x, y = dev[side]
            w[side][:, cols] = x.value + 1j * y.value
    return w


def subspace(U, C, dev, t):
    A = U.conj().T @ C @ U
    parts = [dev[key][t] for key in ("p", "q", "d")]
    for side in ("fr", "to"):
        if side in dev:
            parts.extend(z[t] for z in dev[side])
    x = cp.hstack(parts)
    r = U.shape[1]

    def apply(K):
        return cp.reshape(K.reshape(len(K), -1).T @ x, (r, r), order="C")

    B = apply(A.real)
    D = apply(A.imag)
    return cp.bmat([[B, -D], [D, B]]) >> 0


def extend(U, H, scale):
    s, v = np.linalg.eigh(H)
    new = []
    for e, a in zip(s, v.T):
        if len(new) >= 2 or e >= -1e-10:
            break
        u = a - U @ (U.conj().T @ a)
        for b in new:
            u -= b * np.vdot(b, u)
        if np.linalg.norm(u) > 1e-8:
            new.append(u / np.linalg.norm(u))
    if not new:
        return U, scale
    V = np.column_stack([U, *new])
    V = np.linalg.qr(V)[0]
    lengths = np.maximum(1, np.abs(np.diag(V.conj().T @ H @ V)))
    return V, 1 / np.sqrt(lengths)


def optimize(name, kw, point, cost, prior, zero):
    b = batch.build_opf_multistep(**reuse.fixture(name, "fresh"))
    n = b.data["nb"]
    P = null_space(refine.current(kw)) if zero else np.eye(n)
    objective, constraints, dev, active = prices(kw, prior)
    C = coefficients(kw, active)
    old = wit.matrices(kw, prior)
    frames = []
    for H in old:
        s, v = np.linalg.eigh(P.conj().T @ H @ P)
        frames.append((v[:, :4], 1 / np.sqrt(np.maximum(1, abs(s[:4])))))
    out = []
    for j in range(5):
        cones = [
            subspace(P @ (u * scale), C, dev, t) for t, (u, scale) in enumerate(frames)
        ]
        model = replace(b, prob=cp.Problem(cp.Maximize(objective), constraints + cones))
        rec = guard.econ.solve(model)
        rec.update(order=[u.shape[1] for u, _ in frames])
        out.append(rec)
        if "outcome" in rec:
            break
        w = to_witness(dev, prior, active)
        rec.update(refine.evaluate(kw, w, point, cost, zero))
        rec.update(
            relaxed_objective=model.prob.value,
            iterations=model.prob.solver_stats.num_iters,
        )
        changed = [
            extend(u, P.conj().T @ h @ P, s)
            for (u, s), h in zip(frames, wit.matrices(kw, w))
        ]
        if all(a.shape == x.shape for (a, _), (x, _) in zip(changed, frames)):
            break
        frames = changed
    best = max(
        (i for i, r in enumerate(out) if "gap_pct" in r),
        key=lambda i: out[i]["numerical_lower"],
        default=None,
    )
    return dict(
        steps=out,
        best=best,
        **({} if best is None else {"gap_pct": out[best]["gap_pct"]}),
    )


def one(name):
    prev = run.read(batch.RESULTS / "certificate_003" / f"{name}.json")
    point = run.read(run.inputs(name))["steps"][-1]["candidate"]
    assert run.digest(point) == prev["endpoint"]
    kw = batch.history.fixture(name)
    prior = wit.unpack(prev["arms"]["tangent"]["witness"])
    arms = {}
    for zero in [False, True] if name.startswith("case14") else [False]:
        start = perf_counter()
        r = optimize(name, kw, point, prev["audit"]["cost"], prior, zero)
        arms["zero" if zero else "full"] = dict(r, elapsed_s=perf_counter() - start)
    return dict(
        arms=arms,
        audit=prev["audit"],
        returned=sum("gap_pct" in r for r in arms.values()),
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    settings = refine.config()
    settings["spectral"] = batch.fingerprint(run.Path(__file__))
    run.run(path, settings, resume, one)
