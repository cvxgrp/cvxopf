"""Cached span search. Refit after insertion, release a wrong sign before proceeding."""

from fractions import Fraction as F
from functools import lru_cache

from ..block_recovery import split
from ..inventory_recovery import separator
from . import chain


def trial_gains(pieces, start, end, cap, t, h):
    """All splits of one span using two offset local scores per hour."""
    n = len(pieces)
    if n == 1:
        return {}
    out = {}
    costs = [piece.cost(t) for piece in pieces]
    change = {
        s: [x - piece.cost(t + s * h) for piece, x in zip(pieces, costs, strict=True)]
        for s in (-1, 1)
    }
    for s in (-1, 1):
        target = cap if s == 1 else 0
        gain = s * h * (start + end - 2 * target) + sum(change[s])
        for j in range(1, n):
            gain += change[-s][j - 1] - change[s][j - 1]
            out[j, s] = gain
    return out


def discover(pieces, start, end, cap, h):
    T = len(pieces)
    work = dict(samples=0, spans=0, probes=0, scored=0, releases=0, insertions=0)

    @lru_cache(maxsize=None)
    def span(i, j, u, v):
        def score(t):
            return (u - v) * t + sum(part.cost(t) for part in pieces[i:j]), t

        t, diag = separator.search(score)
        work["samples"] += diag["evaluations"]
        work["spans"] += 1
        return t

    @lru_cache(maxsize=None)
    def probes(i, j, u, v):
        gains = trial_gains(pieces[i:j], u, v, cap, span(i, j, u, v), h)
        work["scored"] += len(gains)
        return [(gain, i + k, s) for (k, s), gain in gains.items()]

    active = {}
    seen = set()
    trace = []
    best = None
    for _ in range(4 * T):
        cuts = sorted(active)
        key = tuple(k * active[k] for k in cuts)
        if key in seen:
            return None, None, trace, work, "cycle"
        seen.add(key)
        edges = [0, *cuts, T]
        values = [start, *(cap if active[k] > 0 else F(0) for k in cuts), end]
        parts = list(zip(edges[:-1], edges[1:], values[:-1], values[1:], strict=True))
        prices = [span(*part) for part in parts]
        state = dict(
            cuts=list(key), prices=list(map(str, prices)), insert=None, release=None
        )
        trace.append(state)
        mult = [
            (active[k] * (prices[n + 1] - prices[n]), k) for n, k in enumerate(cuts)
        ]
        if mult and min(mult)[0] <= 0:
            # A signed refit is not necessarily dual feasible. Do not use its
            # objective as a bound. Remove the worst inconsistency and refit.
            _, k = min(mult)
            state["release"] = k * active.pop(k)
            work["releases"] += 1
            continue
        if any(
            x <= h
            for x, k in mult
            if any(j - i > 1 and k in (i, j) for i, j, _, _ in parts)
        ):
            return None, None, trace, work, "adjacent_step"
        g = [
            v
            for (i, j, _, _), v in zip(parts, prices, strict=True)
            for _ in range(i, j)
        ]
        value = (
            g[-1] * end
            - g[0] * start
            - cap * sum(max(y - x, 0) for x, y in zip(g, g[1:]))
        )
        value -= sum(p.cost(t) for p, t in zip(pieces, g, strict=True))
        if best is not None and value <= best:
            return None, None, trace, work, "no_progress"
        best = value
        scores = [p for part in parts for p in probes(*part)]
        work["probes"] += len(scores)
        gain, k, s = max(scores, key=lambda x: (x[0], -x[1], -x[2]), default=(0, 0, 0))
        if gain <= 0:
            return g, active, trace, work, "candidate"
        state["insert"] = s * k
        active[k] = s
        work["insertions"] += 1
    return None, None, trace, work, "budget"


def recover(K, h):
    pieces, start, end, cap, restore = chain.extract(K)
    g, active, trace, work, stop = discover(pieces, start, end, cap, h)
    if g is None:
        return None, trace, work, stop
    y = restore(g, active)
    intercept = (
        g[-1] * end - g[0] * start - cap * sum(max(v - u, 0) for u, v in zip(g, g[1:]))
    )
    assert split.check(K, y) == intercept - sum(
        p.cost(t) for p, t in zip(pieces, g, strict=True)
    )
    return y, trace, work, stop
