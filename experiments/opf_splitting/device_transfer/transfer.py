"""Sparse CVXPY proposal graph and exact, bounded-residual verifier."""

from fractions import Fraction as F
from hashlib import sha256
from math import isqrt

import numpy as np

from ..az_certificate.run import raw
from ..device_dual import cones
from .physical import representatives


def native(a):
    """Build the same support graph as the original probes at the case base MVA."""
    _, support, direction = cones.native(a, base=a.base)
    return support, direction


def extract(h, w):
    A, b, k = h.conic_repr_of_set()
    if len(k["exp"]) or len(k["psd"]):
        raise ValueError("unsupported cone")
    csr = A.tocsr(copy=True)
    csr.sum_duplicates()
    csr.eliminate_zeros()
    return dict(
        shape=list(csr.shape),
        ptr=csr.indptr.tolist(),
        cols=csr.indices.tolist(),
        data=csr.data.tolist(),
        b=b.tolist(),
        direction=np.pad(w, (0, A.shape[1] - len(w))).tolist(),
        nonneg=k["nonneg"].tolist(),
        soc=[idx.tolist() for idx in k["soc"]],
    )


def fingerprint(K):
    return sha256(raw(K)).hexdigest()


def rows(K):
    return [
        {**{K["cols"][j]: F(K["data"][j]) for j in range(start, end)}, -1: F(b)}
        for start, end, b in zip(K["ptr"][:-1], K["ptr"][1:], K["b"], strict=True)
    ]


def signature(group):
    return tuple(
        tuple(sorted((j, x > 0) for j, x in row.items() if x)) for row in group
    )


def align(a, K):
    """Match blocks by sparsity and sign, not floating residuals or row order."""
    L = representatives(a)
    m, n = K["shape"]
    actual = rows(K)
    if n != len(L.bounds) or m != len(actual) or len(K["direction"]) != n:
        raise ValueError("lift dimensions")
    aligned = [None] * m
    start = len(L.eq)
    end = start + len(L.ge)
    if K["nonneg"] != list(range(start, end)) or K["soc"] != [
        list(range(i, i + 3)) for i in range(end, m, 3)
    ]:
        raise ValueError("cone layout")

    def match(blocks, expected):
        by_key = {signature(group): group for group in expected}
        if len(by_key) != len(expected):
            raise ValueError("ambiguous physical mapping")
        for block in blocks:
            group = by_key.pop(signature([actual[j] for j in block]), None)
            if group is None:
                raise ValueError(f"unrecognized lift block {block}")
            for j, row in zip(block, group, strict=True):
                aligned[j] = row
        if by_key:
            raise ValueError("incomplete lift")

    match([(j,) for j in range(start)], [(row,) for row in L.eq])
    match([(j,) for j in K["nonneg"]], [(row,) for row in L.ge])
    match(K["soc"], L.soc)
    diffs = []
    for row, true in zip(actual, aligned, strict=True):
        diffs.extend(row.get(j, 0) - F(x) for j, x in true.items() if x)
    diffs.extend(F(x) - y for x, y in zip(K["direction"], L.direction, strict=True))
    worst = max(map(abs, diffs))
    # A drift alarm only; even sub-threshold errors are charged exactly.
    if worst > F(1, 10**10):
        raise ValueError("physical coefficients disagree")
    return (
        actual,
        aligned,
        L,
        dict(changed=sum(d != 0 for d in diffs), worst=float(worst)),
    )


def make_feasible(K, values):
    """Clamp orthant, round deficient SOC heads upward on a dyadic grid."""
    y = list(map(F, values))
    if len(y) != K["shape"][0]:
        raise ValueError("witness length")
    for j in K["nonneg"]:
        y[j] = max(y[j], F(0))
    for i, *js in K["soc"]:
        d = sum(y[j] ** 2 for j in js)
        if y[i] < 0 or y[i] ** 2 < d:
            y[i] = F(1 + isqrt((d.numerator << 160) // d.denominator), 1 << 80)
    return y


def check_cone(K, y):
    if len(y) != K["shape"][0] or not all(isinstance(t, F) for t in y):
        raise ValueError("invalid witness")
    if any(y[j] < 0 for j in K["nonneg"]):
        raise ValueError("orthant")
    for i, *js in K["soc"]:
        if y[i] < 0 or y[i] ** 2 < sum(y[j] ** 2 for j in js):
            raise ValueError("Lorentz")


def residual(rows, w, y):
    r = list(map(F, w))
    b = F(0)
    for row, mult in zip(rows, y, strict=True):
        for j, a in row.items():
            if j == -1:
                b += a * mult
            else:
                r[j] += a * mult
    return b, r


def support(box, r):
    return sum(max(lo * x, hi * x) for (lo, hi), x in zip(box, r, strict=True))


def bound(K, mapping, y):
    """No device logic: two exact support charges on the representative box."""
    check_cone(K, y)
    emitted, physical, L, _ = mapping
    b, r = residual(emitted, K["direction"], y)
    bstar, rstar = residual(physical, L.direction, y)
    charge = max(F(0), support(L.bounds, r))
    dr = [v - u for u, v in zip(r, rstar, strict=True)]
    transfer = max(F(0), bstar - b + support(L.bounds, dr))
    lower = -b - charge - transfer
    return dict(
        lower=str(lower),
        nominal=str(-b),
        stationarity=str(charge),
        transfer=str(transfer),
        residual_inf=float(max(map(abs, r))),
    )


def repaired(h, w, K, mapping, values):
    """Full dense baseline on small graphs only; account for transfer too."""
    dense = cones.lift(h, w)
    y = cones.repair(dense, values)
    nominal = cones.check(dense, y)
    result = bound(K, mapping, y)
    assert F(result["nominal"]) == nominal and F(result["stationarity"]) == 0
    return result
