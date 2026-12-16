"""Recognize unit inventory paths and compile the local two-square score."""

from dataclasses import dataclass
from fractions import Fraction as F
from math import isqrt

from ..block_recovery import split
from ..canonical_recovery import canonical
from ..inventory_recovery import separator


def require(test):
    if not test:
        raise canonical.Unsupported("unsupported inventory graph")


@dataclass(frozen=True)
class Piece:
    p: F
    q: F
    weight: F
    rating2: F

    def cost(self, t):
        # Minimize R²z + u/z on the same dyadic grid as canonical.slices.
        residual = max(abs(self.p - t) - self.weight, F(0))
        u = (residual**2 + self.q**2) / 4
        step = canonical.STEP
        n = isqrt(u // (self.rating2 * step**2))
        return min(self.rating2 * z + u / z for z in (n * step, (n + 1) * step) if z)


def compile_piece(graph, slope):
    """Match by signed incidence; no device metadata, period labels or supplied prices."""
    rows, _, _ = split.unpack(graph)
    w = graph["direction"]
    b = list(map(F, graph["b"]))
    require(graph["shape"] == [9, 5] and len(graph["soc"]) == 2)
    (j,) = [j for j, d in enumerate(slope) if d]
    require(slope[j] == -1)
    abs_rows = [k for k in graph["nonneg"] if j in rows[k]]
    require(len(abs_rows) == 2)
    (mag,) = set(rows[abs_rows[0]]) - {j}
    require(
        all(not b[k] for k in abs_rows)
        and {frozenset(rows[k].items()) for k in abs_rows}
        == {frozenset({mag: 1, j: v}.items()) for v in (-1, 1)}
    )
    (cap,) = set(graph["nonneg"]) - set(abs_rows)
    powers = {}
    for head, s, t in graph["soc"]:
        tail, last = (s, t) if rows[s] == rows[head] else (t, s)
        (u,) = rows[head]
        (x,) = rows[last]
        require(rows[head] == rows[tail] == {u: 1} and rows[last] == {x: 2})
        require((b[head], b[tail], b[last]) == (1, -1, 0) and not w[u])
        powers[x] = u
    (r,) = powers.keys() - {j}
    require(len({j, r, mag, *powers.values()}) == 5 and w[mag] < 0 and w[r] != 0)
    require(rows[cap] == {u: -1 for u in powers.values()} and b[cap] > 0)
    return Piece(w[j], w[r], -w[mag], b[cap])


def extract(K):
    parent, cones, w, forced, blocks, _ = split.separate(K)
    ((ids, cols),) = blocks
    sub = split.restrict(K, parent, cones, w, set(K["nonneg"]), ids, cols)
    rows, inc, _ = split.unpack(sub)
    eq, origin, slope, boxes, pieces = separator.partition(sub)
    require(not any(origin) and sum(slope) and all(abs(x) == 1 for x in slope))
    orient = 1 if sum(slope) > 0 else -1
    d = {i: orient * x for i, x in zip(eq, slope, strict=True)}
    local = {}
    for indices, graph, delta in pieces:
        (i,) = {i for k in indices for j in rows[k] for i in inc[j] if i in d}
        require(i not in local)
        local[i] = (indices, graph, [orient * v for v in delta])
    (start,) = [i for i in eq if i not in local and d[i] == 1]
    (end,) = [i for i in eq if i not in local and d[i] == -1]
    require(len(eq) == len(local) + 2)
    b = list(map(F, sub["b"]))
    path = {}
    for j, neighbors in enumerate(inc):
        pair = neighbors.intersection(eq)
        if not pair or not neighbors - pair <= boxes:
            continue
        left, right = sorted(pair, key=lambda i: rows[i][j] * d[i])
        require(rows[left][j] * d[left] == -1 and rows[right][j] * d[right] == 1)
        require(not sub["direction"][j] and left not in path)
        choices = {int(-rows[k][j]): k for k in neighbors - pair}
        require(len(choices) == len(neighbors - pair))
        if left in local and right in local:
            require(set(choices) == {-1, 1} and not b[choices[-1]])
            require(all(rows[k] == {j: -s} for s, k in choices.items()))
        path[left] = (right, choices)
    order = []
    bounds = {}
    i = path[start][0]
    while i != end:
        require(i in local and i not in order and d[i] == 1 and b[i] == 0)
        order.append(i)
        i, choices = path[i]
        if i != end:
            bounds[len(order)] = choices
    require(len(order) == len(local) and len(path) == len(order) + 1)
    (capacity,) = {b[choices[1]] for choices in bounds.values()}
    specs = [compile_piece(*local[i][1:]) for i in order]

    def restore(prices, active):
        # Recover a complete stationary witness via the original generic algorithm.
        vals = {start: prices[0], end: -prices[-1], **dict.fromkeys(boxes, F(0))}
        for i, t, spec in zip(order, prices, specs, strict=True):
            vals[i] = t
            indices, graph, delta = local[i]
            v = [x + t * r for x, r in zip(graph["direction"], delta, strict=True)]
            y, _ = canonical.recover(dict(graph, direction=v))
            require(
                sum(b[k] * x for k, x in zip(indices, y, strict=True)) == spec.cost(t)
            )
            vals.update(zip(indices, y, strict=True))
        for j, s in active.items():
            vals[bounds[j][s]] = s * (prices[j] - prices[j - 1])
        full = {**forced, **{ids[k]: x for k, x in vals.items()}}
        eta = [full[k] for k in range(len(parent))]
        split.check(K, eta)
        return eta

    return specs, b[start], b[end], capacity, restore
