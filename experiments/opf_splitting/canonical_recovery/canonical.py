"""Small support lifts: derive stationary dual proposals from (A,b,K,w) only."""

from fractions import Fraction as F
from itertools import combinations
from math import isqrt

import numpy as np

STEP = F(1, 2**72)


class Unsupported(ValueError):
    pass


def affine(matrix, rhs):
    """Particular point and null basis of M x = rhs via rational elimination."""
    m, n = matrix.shape
    a = np.column_stack((matrix, rhs))
    pivots = []
    for j in range(n):
        r = len(pivots)
        i = next((i for i in range(r, m) if a[i, j]), None)
        if i is None:
            continue
        a[[r, i]] = a[[i, r]]
        a[r] = a[r] / F(a[r, j])
        for i in range(m):
            if i != r and a[i, j]:
                a[i] -= a[r] * a[i, j]
        pivots.append(j)
    if any(a[len(pivots) :, -1]):
        return None
    free = [j for j in range(n) if j not in pivots]
    x = np.full(n, F(0), dtype=object)
    N = np.full((n, len(free)), F(0), dtype=object)
    for i, j in enumerate(pivots):
        x[j] = a[i, -1]
        N[j] = -a[i, free]
    for i, j in enumerate(free):
        N[j, i] = F(1)
    return x, N


def restrict(x, N, active):
    """Intersect an affine space with the zero face indexed by active."""
    if not active:
        return x, N
    ids = list(active)
    sub = affine(N[ids], -x[ids])
    if sub is None:
        return None
    z, Z = sub
    return x + N @ z, N @ Z


def decode(K):
    m, n = K["shape"]
    ptr, cols, data = K["ptr"], K["cols"], K["data"]
    indices = [*K["nonneg"], *(i for g in K["soc"] for i in g)]
    if (
        m > 32
        or n > 32
        or len(K["nonneg"]) > 8
        or len(K["b"]) != m
        or len(K["direction"]) != n
        or len(ptr) != m + 1
        or ptr[0] != 0
        or ptr[-1] != len(cols)
        or len(cols) != len(data)
        or any(a > b for a, b in zip(ptr, ptr[1:]))
        or len(indices) != len(set(indices))
        or not set(indices) <= set(range(m))
        or any(j < 0 or j >= n for j in cols)
    ):
        raise Unsupported("expected a small valid support lift")
    A = np.full((m, n), F(0), dtype=object)
    for i in range(m):
        for k in range(ptr[i], ptr[i + 1]):
            A[i, cols[k]] += F(data[k])
    b = np.array(list(map(F, K["b"])), dtype=object)
    w = np.array(list(map(F, K["direction"])), dtype=object)
    return A, b, w


def reduce_squares(A, b, w, cones):
    """Replace equal affine rows by their summed multiplier u; leave d free."""
    M = A.T.copy()
    c = b.copy()
    lifts = []
    for group in cones:
        if len(group) != 3:
            raise Unsupported("not a scalar square cone")
        i, *rest = group
        pairs = [
            j for j in rest if b[i] > 0 and b[j] == -b[i] and np.array_equal(A[i], A[j])
        ]
        if len(pairs) != 1:
            raise Unsupported("no unique square lift")
        j = pairs[0]
        rest.remove(j)
        lifts.append((i, j, rest[0], b[i]))
        M[:, j] = F(0)
        c[i] = c[j] = F(0)
    # Set the eliminated columns to zero in the affine parametrization.
    idx = [j for _, j, _, _ in lifts]
    equations = np.vstack((M, np.eye(len(b), dtype=object)[idx]))
    eq = affine(equations, np.r_[-w, [F(0)] * len(idx)])
    if eq is None:
        raise Unsupported("inconsistent stationarity")
    return eq, c, lifts


def slices(x, N, c, h, dynamic):
    """Minimize c'x + x'Hx/t on x=p+t*q+N*z, H=diag(h)."""
    p, q = x, np.full_like(x, F(0))
    if dynamic is not None:
        # Use the shared denominator as an affine coordinate t.
        j = next(j for j, v in enumerate(N[dynamic]) if v)
        q = N[:, j] / N[dynamic, j]
        p = x - x[dynamic] * q
        N = np.delete(N - np.outer(q, N[dynamic]), j, axis=1)
    if N.shape[1]:
        # Stationarity in free z for every t>0. An inconsistent system
        # means no interior stationary point here; smaller faces still run.
        G = 2 * N.T * h
        M = G @ N
        z0 = affine(M, -(G @ p))
        z1 = affine(M, -(G @ q + N.T @ c))
        if z0 is None or z1 is None:
            return
        p = p + N @ z0[0]
        q = q + N @ z1[0]
    if dynamic is None:  # constant denominators folded into H; t = 1
        yield p + q
        return
    # Remaining objective = constant + alpha*t + beta/t.
    alpha = c @ q + (q * h) @ q
    beta = (p * h) @ p
    if alpha <= 0:
        return
    if not beta:
        yield p
        return
    ratio = F(beta, alpha) / STEP**2
    floor = isqrt(ratio.numerator // ratio.denominator)
    for t in (floor * STEP, (floor + 1) * STEP):
        if t > 0:
            yield p + t * q


def candidates(x, N, c, lifts):
    h = np.full_like(x, F(0))
    moving = [i for i, _, _, _ in lifts if any(N[i])]
    if moving:
        lead = moving[0]
        if any(
            x[i] != x[lead] or not np.array_equal(N[i], N[lead]) for i, _, _, _ in lifts
        ):
            raise Unsupported("multiple independent denominators")
        for _, _, d, k in lifts:
            h[d] = k
        yield from slices(x, N, c, h, lead)
        # The apex may be optimal even without a differentiable minimum.
        zero = restrict(x, N, [lead] + [d for _, _, d, _ in lifts])
        if zero is not None:
            yield zero[0]
    else:
        zero = []
        for i, _, d, k in lifts:
            if x[i] < 0:
                return
            if x[i]:
                h[d] = k / x[i]
            else:
                zero.append(d)
        sub = restrict(x, N, zero)
        if sub is not None:
            yield from slices(*sub, c, h, None)


def recover(graph):
    """Return the least-cost exactly feasible dual found, never a reference value."""
    A, b, w = decode(graph)
    (x, N), c, lifts = reduce_squares(A, b, w, graph["soc"])
    orthant = sorted(graph["nonneg"])
    best = None
    faces = feasible = 0
    for count in range(min(N.shape[1], len(orthant)) + 1):
        for face in combinations(orthant, count):
            faces += 1
            space = restrict(x, N, face)
            if space is None:
                continue
            for r in candidates(*space, c, lifts):
                if any(r[i] < 0 for i in orthant):
                    continue
                y = r.copy()
                for i, j, d, _ in lifts:
                    u = r[i]
                    if u < 0 or (not u and r[d]):
                        break
                    v = r[d] ** 2 / u if u else F(0)
                    y[i], y[j] = (u + v) / 2, (u - v) / 2
                else:
                    if any(A.T @ y + w) or any(
                        y[i] < 0 or y[i] ** 2 < y[j] ** 2 + y[k] ** 2
                        for i, j, k, _ in lifts
                    ):
                        raise ArithmeticError("invalid dual reconstruction")
                    feasible += 1
                    score = b @ y
                    if best is None or score < best[0]:
                        best = score, list(map(F, y))
    if best is None:
        raise Unsupported("no stationary dual found")
    return best[1], dict(faces=faces, feasible=feasible, nullity=N.shape[1])
