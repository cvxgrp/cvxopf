"""Exact generator, demand and intertemporal storage support calculations."""

from fractions import Fraction as F
import warnings
import numpy as np
from scipy import sparse as sp
from scipy.optimize import linprog


def f(x):
    return F(float(x))


def quadratic(a, b, c, lo, hi):
    if not (lo <= hi and a >= 0):
        raise ValueError("invalid scalar domain or cost")
    x = min(hi, max(lo, -b / (2 * a))) if a else (lo if b >= 0 else hi)
    return (a * x + b) * x + c


def conventional(data, t, p, q):
    """Engineering-unit demand and pu generation; all Q boxes included."""
    cost = sum(
        f(v) * f(w)
        for vec, load in ((p, data.pd[t]), (q, data.qd[t]))
        for v, w in zip(vec, load, strict=True)
        if w
    )
    for i, k in enumerate(data.buses):
        cost -= data.M * max(f(q[k]) * f(r) for r in (data.qmin[t, i], data.qmax[t, i]))
        if i not in data.bat:
            a, b, c = map(f, data.cost[i])
            cost += quadratic(
                a, b - data.M * f(p[k]), c, f(data.pmin[t, i]), f(data.pmax[t, i])
            )
    return cost


def factors(data):
    if data.study.lossy:
        if not data.study.throughput:
            raise ValueError("losses require the throughput model")
        # Match the binary64 coefficients of the assembled storage recurrence.
        return f((np.array([0.98]) ** (1 / 730))[0]), f(0.95), f(1 / 0.95)
    return F(1), F(1), F(1)


def schedule(data):
    """Realize the saved inventory path, contracting about half-full for margin."""
    rho, ch, dis = factors(data)
    cost = F(0)
    powers = [[] for _ in range(data.T)]
    max_shift = 0.0
    for j, i in enumerate(data.bat):
        cap = f(data.caps[j])
        half = cap / 2
        e = [
            half + (min(cap, max(F(0), f(v))) - half) * F(999999999, 10**9)
            for v in data.energy[:, j]
        ]
        if not data.study.cyclic:
            e[0] = half
        e[-1] = e[0]
        a, b, c = map(f, data.cost[i])
        if not (a >= 0 and b >= 0 and c == 0 and min(e) >= 0 and max(e) <= cap):
            raise ValueError("invalid battery")
        for t in range(data.T):
            delta = rho * e[t] - e[t + 1]
            x = delta / (dis if delta > 0 else ch) / data.M
            if not f(data.pmin[t, i]) <= x <= f(data.pmax[t, i]):
                raise ValueError(f"battery {i} outside rating at {t}")
            powers[t].append(x)
            max_shift = max(max_shift, data.M * abs(float(x) - data.p[t, i]))
            cost += (
                f(0.01) * data.M * abs(x)
                if data.study.throughput
                else a * max(0, x) ** 2 + b * max(0, x)
            )
    return powers, cost, max_shift


def inventory_prices(data, i, cap, p):
    """Suggest prices via the dual LP of a tangent at the archived dispatch.

    This does not solve a network problem. Conditioning/status and the LP
    objective play no part in the proof; supports below use original bids.
    """
    T = data.T
    rho, ch, dis = map(float, factors(data))
    pm = data.pmax[:, i]
    m = pm * data.M
    a, b, _ = data.cost[i]
    throughput = data.study.throughput
    discharge = (
        0.01 if throughput else (2 * a * np.maximum(0, data.p[:, i]) + b) / data.M
    )
    charge = 0.01 if throughput else 0.0
    # v <= adjusted cost at {-rating,0,+rating}; drop constant tangent offset.
    eye = sp.eye(T, format="csr")
    de = sp.diags(m)
    diff = sp.diags([rho * np.ones(T), -np.ones(T - 1)], [0, -1], format="lil")
    if data.study.cyclic:
        diff[0, T - 1] = -1
    else:
        diff[0, 0] = 0
    mat = sp.bmat(
        [[ch * de, eye, None], [-dis * de, eye, None], [cap * diff, None, eye]],
        format="csc",
    )
    rhs = np.r_[m * (charge + p), m * (discharge - p), np.zeros(T)]
    obj = np.r_[np.zeros(T), -np.ones(2 * T)]
    if not data.study.cyclic:
        obj[0] = rho * cap / 2
        obj[T - 1] -= cap / 2
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="Unrecognized options detected.*threads.*"
        )
        result = linprog(
            obj,
            A_ub=mat,
            b_ub=rhs,
            bounds=[(0, None)] * T + [(None, 0)] * (2 * T),
            method="highs",
            options={"threads": 1},
        )
    if not result.success:
        raise ValueError(result.message)
    return result.x[:T]


def storage(data, prices, gamma=None):
    """Exact minimum of the Lagrangian over split powers and energy boxes."""
    rho, ch, dis = factors(data)
    total = F(0)
    saved = []
    for j, i in enumerate(data.bat):
        p = prices[:, data.buses[i]]
        cap = f(data.caps[j])
        u = inventory_prices(data, i, float(cap), p) if gamma is None else gamma[j]
        g = list(map(f, u))
        if len(g) != data.T or min(g) < 0:
            raise ValueError("invalid energy prices")
        saved.append(list(map(float, g)))
        term = g[-1] - rho * g[0]
        total += cap * (min(F(0), term) if data.study.cyclic else term / 2)
        total += cap * sum(
            min(F(0), left - rho * right) for left, right in zip(g, g[1:])
        )
        a, b, c = map(f, data.cost[i])
        if data.study.throughput:
            a, b = F(0), data.M * f(0.01)
        if a < 0 or b < 0 or c != 0:
            raise ValueError("battery bid must be increasing from zero")
        for t, v in enumerate(g):
            rating = f(data.pmax[t, i])
            if rating < 0 or -rating != f(data.pmin[t, i]):
                raise ValueError("asymmetric battery")
            # At fixed net P an equal increase of both gross powers is
            # non-improving: (dis-ch)*v>=0 and both costs are nondecreasing.
            charge = data.M * (f(p[t]) - ch * v) + (b if data.study.throughput else 0)
            export = b + data.M * (dis * v - f(p[t]))
            total += min(charge * rating, quadratic(a, export, F(0), F(0), rating))
    return total, saved
