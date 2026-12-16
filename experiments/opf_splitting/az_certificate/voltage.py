"""Exact voltage support via sparse Gram witnesses; no OPF or dual solve."""

from fractions import Fraction
import math

import numpy as np
import scipy.sparse as sp

from ..certificate import arizona, az_gram

# Retain small factor entries: the near-semidefinite day blocks are more
# sensitive to column quantization than the earlier illustrative prices.
GRID = 1 << 84


def inputs(data, p, q, d):
    """Validate the data shared by the floating proposals and integer verifier."""
    bus = data.case["bus"]
    n = len(bus)
    arrays = [np.asarray(a) for a in (p, q, d)]
    if (
        data.M != 100
        or data.Y.shape != (n, n)
        or not np.isfinite(data.Y).all()
        or np.any(bus[:, 12] <= 0)
        or np.any(bus[:, 11] < bus[:, 12])
        or not np.isfinite(bus[:, 11:13]).all()
        or any(a.shape != (n,) or np.iscomplexobj(a) for a in arrays)
        or not np.isfinite(arrays).all()
    ):
        raise ValueError("Invalid binary64 network, voltage bounds or price vectors")
    return sp.csc_matrix(data.Y), *(a.astype(float) for a in arrays)


def exact(data, y, p, q, d):
    """H = M Herm(diag(p + j q) Y) + diag(d), in signed integer units."""
    n = len(p)
    entries, ys = az_gram.network(y)
    weights, ps = az_gram.dyadics(np.r_[p, q])
    prices, ds = az_gram.dyadics(d)
    scale = max(2 * ys * ps, ds, GRID**2)
    gain = int(data.M) * (scale // (2 * ys * ps))
    diag = [x * (scale // ds) for x in prices]
    h = {(i, i): (x, 0) for i, x in enumerate(diag)}
    for i, j, g, b in entries:
        u, v = weights[i], weights[n + i]
        x, z = gain * (u * g - v * b), gain * (u * b + v * g)
        for key, imag in (((i, j), z), ((j, i), -z)):
            a, c = h.get(key, (0, 0))
            h[key] = a + x, c + imag
    bus = data.case["bus"]
    bounds, vs = az_gram.dyadics(np.r_[bus[:, 12], bus[:, 11]])
    return h, diag, scale, [x * x for x in bounds], vs**2


def price(block, columns):
    """An exact bound for any integer B, even a poor factorization."""
    h, diag, scale, squared, denom = block
    n = len(diag)
    r = h.copy()
    unit = scale // GRID**2
    for col in columns:
        for i, a, b in col:
            if not (0 <= i < n and all(type(x) is int for x in (i, a, b))):
                raise ValueError("Invalid dyadic factor entry")
        for i, a, b in col:
            for j, c, e in col:
                x, z = r.get((i, j), (0, 0))
                r[i, j] = x - unit * (a * c + b * e), z - unit * (b * c - a * e)
    # R = H - BBᴴ. Make R + diag(repair) diagonally dominant with
    # nonnegative diagonal. R is Hermitian by construction.
    repair = [-r[i, i][0] for i in range(n)]
    for (i, j), (a, b) in r.items():
        if i != j and (a or b):
            # Round complex magnitude up, on the exact integer grid.
            repair[i] += math.isqrt(a * a + b * b - 1) + 1
    repair = [max(0, x) for x in repair]

    def support(v):
        return sum(x * squared[i + n if x >= 0 else i] for i, x in enumerate(v))

    initial = Fraction(-support(diag), scale * denom)
    lower = Fraction(-support([x + r for x, r in zip(diag, repair)]), scale * denom)
    top = max(repair)
    uniform = Fraction(-support([x + top for x in diag]), scale * denom)
    return dict(
        lower=str(lower),
        uniform=str(uniform),
        input_constant=str(initial),
        repair_cost=float(initial - lower),
        max_repair=float(Fraction(top, scale)),
        minimum_lower=str(Fraction(-top, scale)),
        repaired=sum(x > 0 for x in repair),
    )


def verify(data, p, q, d, columns):
    """Replay a returned dyadic witness using only its unpermuted columns."""
    return price(exact(data, *inputs(data, p, q, d)), columns)


def entry(i, z):
    return [int(i), round(float(z.real) * GRID), round(float(z.imag) * GRID)]


def shifted_factor(h):
    """Propose a sparse factor near the smallest nonnegative uniform shift."""
    sums = arizona.row_sums(h)
    tol = max(1.0, sums.max()) * 1e-13
    lo = 0.0
    hi = max(0.0, (sums - 2 * h.diagonal().real).max()) + tol
    while hi - lo > tol:
        mid = (lo + hi) / 2
        try:
            _, pivots = arizona.shifted(h, mid)
            positive = pivots.min() > 0
        except RuntimeError:
            positive = False
        if positive:
            hi = mid
        else:
            lo = mid
    shift = float(hi + tol)
    lu, pivots = arizona.shifted(h, shift)
    if pivots.min() <= 0:
        raise ValueError("No positive shift proposal")
    order = np.argsort(lu.perm_c)
    factor = lu.L.multiply(np.sqrt(pivots)[None, :]).tocsc()
    cols = [
        [entry(order[i], x) for i, x in zip(factor.indices[s:e], factor.data[s:e])]
        for s, e in zip(factor.indptr[:-1], factor.indptr[1:])
    ]
    return shift, order, cols


def modified_factor(h, order, fraction):
    """Sparse Schur elimination with a pivot floor set by column coupling."""
    a = sp.tril(h[order][:, order], format="csc")
    work = [
        dict(zip(a.indices[s:e], a.data[s:e]))
        for s, e in zip(a.indptr[:-1], a.indptr[1:])
    ]
    columns = []
    for j, col in enumerate(work):
        pivot = col.pop(j, 0j).real
        # For coupling c, the trace added by the local column scales as
        # t + ||c||²/t. Use its minimizing pivot or a less intrusive floor.
        norm = math.sqrt(sum(abs(z) ** 2 for z in col.values()))
        pivot = max(pivot, fraction * norm)
        if pivot <= 0:
            continue
        root = math.sqrt(pivot)
        below = [(i, z / root) for i, z in col.items()]
        columns.append([entry(order[j], root), *(entry(order[i], z) for i, z in below)])
        for i, x in below:
            for k, z in below:
                if k >= i:
                    work[i][k] = work[i].get(k, 0j) - z * x.conjugate()
    return columns


def check(data, p, q, d):
    """Score both proposals exactly. Include the entire voltage contribution."""
    y, p, q, d = inputs(data, p, q, d)
    block = exact(data, y, p, q, d)
    a = y.multiply((data.M * (p + 1j * q))[:, None]).tocsc()
    h = ((a + a.getH()) * 0.5).tocsc()
    h.setdiag(h.diagonal() + d)
    shift, order, columns = shifted_factor(h)
    proposals = {
        "shifted": columns,
        "modified": modified_factor(h, order, 1.0),
        "half": modified_factor(h, order, 0.5),
    }
    scores = {k: price(block, cols) for k, cols in proposals.items()}
    winner = max(scores, key=lambda k: Fraction(scores[k]["lower"]))
    return dict(
        **scores[winner],
        method=winner,
        shift=shift,
        minimum_estimate=-shift,
        uniform_lower=scores["shifted"]["uniform"],
        localized_lower=max(
            (scores[k]["lower"] for k in ("modified", "half")), key=Fraction
        ),
        columns=proposals[winner],
    )
