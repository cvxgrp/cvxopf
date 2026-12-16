"""Independent lower verification. Binary64 network coefficients are exact data.

Construct, restrict, and compare complex Hermitian matrices as pairs of
rational arrays. The floating Cholesky is merely a proposal for a Gram matrix.
"""

from fractions import Fraction as F
from math import isqrt
import numpy as np
from . import witness as wit, refine


def root(x):
    """Upper dyadic enclosure; equivalent to ceil(sqrt(x) * 2**72)."""
    assert x >= 0
    a = x.numerator << 144
    return F(isqrt((a - 1) // x.denominator) + 1, 1 << 72) if x else F(0)


def exact(x):
    return np.vectorize(lambda v: F(float(v)), otypes=[object])(x)


def gram(A, B):
    """λmin(A+iB) >= -max row sum of the absolute Gram residual.

    Positive diagonal repairs require no symmetry/eigenvalue tolerance.
    """
    assert np.array_equal(A, A.T) and np.array_equal(B, -B.T)
    H = A.astype(float) + 1j * B.astype(float)
    eig = np.linalg.eigvalsh(H)[0]
    # Raise barely enough to propose a factor; use a dyadic shift.
    shift = F(int(np.ceil(max(0.0, 1.0e-9 - eig) * (1 << 44))), 1 << 44)
    C = np.linalg.cholesky(H + np.eye(len(A)) * float(shift))
    grid = 1 << 42
    X = np.rint(C.real * grid).astype(np.int64).astype(object)
    Y = np.rint(C.imag * grid).astype(np.int64).astype(object)
    D = A + shift * np.eye(len(A), dtype=int) - (X @ X.T + Y @ Y.T) * F(1, grid**2)
    E = B - (Y @ X.T - X @ Y.T) * F(1, grid**2)
    err = max((abs(D) + abs(E)).sum(axis=1))
    assert isinstance(err, F)
    return shift + err, dict(
        eig=float(eig), shift=float(shift), factor_error=float(err)
    )


def block(case, a, Y, w, t):
    n = len(Y)
    M = F(case["baseMVA"])
    r = exact(Y.real)
    j = exact(Y.imag)
    p, q = (exact(w[k][t])[:, None] for k in ["p", "q"])
    A = M * (p * r - q * j)
    B = M * (p * j + q * r)
    rates = F(0)
    for side, ii, jj, u, v in [
        ("fr", a.from_bus, a.to_bus, a.yff, a.yft),
        ("to", a.to_bus, a.from_bus, a.ytt, a.ytf),
    ]:
        for f, i, k, own, other, rate in zip(
            w[side][t], ii, jj, u, v, a.rate_a_mva, strict=True
        ):
            if not f:
                continue
            x, y = F(f.real), F(f.imag)
            rates += F(rate) * root(x * x + y * y)
            for h, z in ((i, own), (k, other)):
                A[i, h] += M * (x * F(z.real) - y * F(z.imag))
                B[i, h] += M * (x * F(z.imag) + y * F(z.real))
    d = exact(w["d"][t])
    lo, hi = (exact(case["bus"][:, k]) ** 2 for k in (12, 11))
    A = (A + A.T) * F(1, 2) + np.diag(d)
    B = (B - B.T) * F(1, 2)
    assert A.shape == B.shape == (n, n)
    return A, B, -rates - sum(np.maximum(d * hi, d * lo))


def eliminate(kw):
    row = refine.current(kw)[0]
    assert np.all(row.real == 0) and row[6] != 0
    y = exact(row.imag)
    P = np.delete(np.eye(len(row), dtype=object), 6, axis=1)
    P[6, :] = -np.delete(y, 6) / y[6]
    assert not np.any(y @ P)
    case, idx = wit.st.reindex_case_to_consecutive(kw["case"])
    Y = wit.st.make_ybus_matpower(case)
    assert (
        idx[8] == 7
        and Y[7, 7] != 0
        and Y[7, 7] == -Y[7, 6]
        and np.count_nonzero(Y[7]) == 2
    )
    assert all(
        u.bus != 8 for k in ("loads", "nondispatchable", "storage") for u in kw[k]
    )
    assert sum(g.bus == 8 for g in kw["generators"]) == 1 and case["bus"][7, 12] > 0
    c = 1 / (
        (F(Y[7, 7].real) ** 2 + F(Y[7, 7].imag) ** 2)
        * (F(case["baseMVA"]) * F(case["bus"][7, 12])) ** 2
    )
    return P, c


def devices(kw, idx, w, t, leaf=F(0)):
    p, q = (exact(w[k][t]) for k in ("p", "q"))
    gamma = F(float(w["gamma"]))
    (B,) = kw["storage"]
    j = idx[B.bus]
    total = gamma * (F(B.terminal_soc) - F(B.initial_soc)) if t == 0 else F(0)
    total -= F(B.apparent_power_rating) * root(
        max(F(0), abs(p[j] - gamma) - F(B.aging_weight)) ** 2 + q[j] ** 2
    )
    for g in kw["generators"]:
        j = idx[g.bus]
        a, b, c = map(F, g.cost_coeffs)
        # The priced leaf inequality subtracts k*(P²+Q²).
        k = leaf if g.bus == 8 else F(0)
        assert c > k >= 0
        x = min(F(g.p_max_mw), max(F(g.p_min_mw), (p[j] - b) / (2 * (c - k))))
        total += a + (b - p[j]) * x + (c - k) * x**2
        total -= max(q[j] * u + k * u**2 for u in map(F, (g.q_min_mvar, g.q_max_mvar)))
    for g in kw["nondispatchable"]:
        j = idx[g.bus]
        R = F(g.apparent_power_rating)
        cap = min(R, F(kw["df_nd"][g.device_id].iloc[t]))
        u, v = max(p[j], F(0)), abs(q[j])
        h2 = u * u + v * v
        if (R * u) ** 2 <= cap**2 * h2:
            total -= R * root(h2)
        else:
            total -= u * cap + v * root(R * R - cap * cap)
    for load in kw["loads"]:
        j = idx[load.bus]
        P, Q = (F(kw["df_load_" + s][load.device_id].iloc[t]) for s in ("p", "q"))
        total += min(p[j] * P + q[j] * Q, F(load.shedding_cost_per_mwh) * P)
    assert isinstance(total, F)
    return total


def floor_cost(v):
    return (v * 10**10).__floor__()


def verify(kw, w, zero=False, leaf=False):
    assert not leaf or zero
    case, idx = wit.st.reindex_case_to_consecutive(kw["case"])
    a = wit.st.make_branch_admittance(case)
    Y = wit.st.make_ybus_matpower(case)
    hi = exact(case["bus"][:, 11]) ** 2
    trace = sum(hi)
    c = F(0)
    if zero:
        P, c = eliminate(kw)
        trace -= hi[6]
        line = P[7] - P[6]
    receipts = []
    for t in range(kw["T"]):
        A, B, const = block(case, a, Y, w, t)
        if zero:
            A, B = P.T @ A @ P, P.T @ B @ P
        trials = []
        for price in range(11) if leaf else [0]:
            shift, info = gram(A + price * np.outer(line, line) if price else A, B)
            cost = const + devices(kw, idx, w, t, price * c)
            lb = cost - trace * shift
            trials.append(
                dict(
                    **info,
                    price=price,
                    uncorrected=float(cost),
                    lower_1e10=floor_cost(lb),
                )
            )
        receipts.append(trials)
    # gamma is fixed across hours, so optimizing the leaf prices separately is valid.
    best = [max(r, key=lambda z: z["lower_1e10"]) for r in receipts]
    return dict(
        lower_1e10=sum(r["lower_1e10"] for r in best), best=best, checks=receipts
    )
