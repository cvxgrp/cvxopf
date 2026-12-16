"""Recover a one-dimensional dual separator using only sparse conic data."""

from fractions import Fraction as F

import numpy as np

from ..block_recovery import split
from ..canonical_recovery import canonical

DEPTH = 136
MAX_POWER = 16
Unsupported = canonical.Unsupported


def partition(K):
    """Try a face with zero multipliers on singleton bounds of private columns.

    Retain all rows in the final check. This is not a test for redundancy.
    """
    rows, inc, cones = split.unpack(K)
    orthant = set(K["nonneg"])
    eq = sorted(set(range(len(rows))) - orthant - set(cones))
    private = []
    inactive = set()
    for j, neighbors in enumerate(inc):
        extra = neighbors.difference(eq)
        if (
            neighbors.intersection(eq)
            and extra <= orthant
            and all(len(rows[i]) == 1 for i in extra)
        ):
            private.append(j)
            inactive.update(extra)
    if not private:
        raise Unsupported("no private columns")
    matrix = np.array(
        [[rows[i].get(j, F(0)) for i in eq] for j in private], dtype=object
    )
    w = list(map(F, K["direction"]))
    solution = canonical.affine(matrix, [-w[j] for j in private])
    if solution is None or solution[1].shape[1] != 1:
        raise Unsupported("not a one-dimensional separator")
    origin, N = solution
    slope = N[:, 0]
    delta = [F(0)] * len(w)
    active = set(range(len(rows))) - set(eq) - inactive
    for i, a, v in zip(eq, origin, slope, strict=True):
        for j, c in rows[i].items():
            w[j] += c * a
            delta[j] += c * v
    for j, neighbors in enumerate(inc):
        neighbors.intersection_update(active)
        if not neighbors and (w[j] or delta[j]):
            raise Unsupported("unbalanced separator")
    pieces = []
    for ids, cols in split.components(rows, inc, cones, active):
        sub = split.restrict(K, rows, cones, w, orthant, ids, cols)
        pieces.append((ids, sub, [delta[j] for j in cols]))
    if len(pieces) < 2:
        raise Unsupported("no independent subproblems")
    return eq, origin, slope, inactive, pieces


def search(evaluate):
    """Dyadic expansion and rational Fibonacci search; retain best verified sample."""
    best = None
    samples = {}

    def value(t):
        nonlocal best
        if t not in samples:
            score, y = evaluate(t)
            samples[t] = score
            rank = (score, abs(t), t)
            if best is None or rank < best[0]:
                best = rank, y
        return samples[t]

    zero = value(F(0))
    for k in range(MAX_POWER + 1):
        radius = F(2**k)
        if zero < min(value(-radius), value(radius)):
            break
    else:
        raise Unsupported("no interior sample bracket")
    fib = [0, 1]
    for _ in range(2, DEPTH + 1):
        fib.append(fib[-1] + fib[-2])
    lo, hi = -radius, radius
    for k in range(DEPTH, 3, -1):
        dx = (hi - lo) * F(fib[k - 2], fib[k])
        if value(lo + dx) <= value(hi - dx):
            hi -= dx
        else:
            lo += dx
    return best[1], dict(radius=int(radius), evaluations=len(samples))


def coupled(K):
    eq, origin, slope, inactive, pieces = partition(K)

    def evaluate(t):
        y = [F(0)] * K["shape"][0]
        for i, a, v in zip(eq, origin, slope, strict=True):
            y[i] = a + t * v
        for ids, sub, delta in pieces:
            w = [a + t * v for a, v in zip(sub["direction"], delta, strict=True)]
            local, _ = canonical.recover(dict(sub, direction=w))
            for i, x in zip(ids, local, strict=True):
                y[i] = x
        return -split.check(K, y), y

    y, diag = search(evaluate)
    return y, dict(
        diag,
        eq=len(eq),
        inactive=len(inactive),
        subgraphs=sorted(s["shape"] for _, s, _ in pieces),
    )


def recover(K):
    """Same scalar propagation as before, then split remaining equality components."""
    rows, cones, w, values, blocks, stages = split.separate(K)
    orthant = set(K["nonneg"])
    joints = []
    for ids, cols in blocks:
        sub = split.restrict(K, rows, cones, w, orthant, ids, cols)
        if any(i not in cones and i not in orthant for i in ids):
            y, work = coupled(sub)
            joints.append(dict(work, shape=sub["shape"]))
        else:
            y, _ = canonical.recover(sub)
        values.update(zip(ids, y, strict=True))
    y = [values[i] for i in range(len(rows))]
    split.check(K, y)
    return y, dict(stages=stages, joints=joints)
