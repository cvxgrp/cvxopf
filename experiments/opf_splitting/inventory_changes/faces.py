"""Discover candidate cuts in private columns of a sparse canonical chain."""

from fractions import Fraction as F
from functools import lru_cache
from itertools import product

from ..block_recovery import split
from ..canonical_recovery import canonical
from ..inventory_recovery import separator

Unsupported = canonical.Unsupported


def structure(K):
    """Find links between equality rows, signed bound rows and local pieces."""
    rows, inc, _ = split.unpack(K)
    eq, origin, slope, boxes, pieces = separator.partition(K)
    # Orient the free basis consistently across permutations. In this
    # unscaled chain all equality prices are ± the same scalar before cuts.
    if any(origin) or not sum(slope) or any(abs(v) != 1 for v in slope):
        raise Unsupported("expected a homogeneous unit separator")
    sign = 1 if sum(slope) > 0 else -1
    direction = {i: sign * v for i, v in zip(eq, slope, strict=True)}
    links = {}
    for j, neighbors in enumerate(inc):
        pair = neighbors.intersection(eq)
        if not pair or not neighbors - pair <= boxes:
            continue
        if len(pair) != 2 or K["direction"][j] != 0:
            raise Unsupported("not a private chain link")
        links[j] = (pair, sorted(neighbors - pair))
    local = {}
    for ids, sub, delta in pieces:
        touching = {i for k in ids for j in rows[k] for i in inc[j] if i in direction}
        if len(touching) != 1:
            raise Unsupported("ambiguous local piece")
        (i,) = touching
        if i in local:
            raise Unsupported("multiple local pieces on one row")
        local[i] = (ids, sub, [sign * v for v in delta])
    # A singleton equality pins an endpoint. Only internal links can cut.
    cuts = {}
    for j, (pair, choices) in links.items():
        if pair <= local.keys():
            if len(choices) != 2 or {rows[k][j] for k in choices} != {-1, 1}:
                raise Unsupported("expected paired scalar boxes")
            cuts[j] = [None, *choices]
    if not 0 < len(cuts) <= 2 or len(links) != len(eq) - 1:
        raise Unsupported("outside the short-chain experiment")
    return rows, direction, links, local, cuts


def groups(nodes, links, cut):
    """Components of equality rows still tied through uncut private columns."""
    sets = [{i} for i in nodes]
    for j, (pair, _) in links.items():
        if j in cut:
            continue
        overlap = [g for g in sets if g & pair]
        if len(overlap) != 2:
            raise Unsupported("cyclic private links")
        sets = [g for g in sets if not g & pair] + [set.union(*overlap)]
    return [tuple(sorted(g)) for g in sets]


def proposals(K):
    rows, direction, links, local, cuts = structure(K)
    b = list(map(F, K["b"]))
    calls = 0

    @lru_cache(maxsize=1024)
    def piece(i, t):
        ids, sub, delta = local[i]
        w = [a + t * v for a, v in zip(sub["direction"], delta, strict=True)]
        y, _ = canonical.recover(dict(sub, direction=w))
        return dict(zip(ids, y, strict=True)), sum(
            b[k] * x for k, x in zip(ids, y, strict=True)
        )

    @lru_cache(maxsize=None)
    def span(group, linear):
        def evaluate(t):
            y = {i: t * direction[i] for i in group}
            cost = linear * t
            for i in group:
                if i in local:
                    values, term = piece(i, t)
                    y.update(values)
                    cost += term
            return cost, y

        estimate, diag = separator.search(evaluate)
        nonlocal calls
        calls += diag["evaluations"]
        return estimate

    candidates = []
    rejected = 0
    for selected in product(*cuts.values()):
        cut = {j: k for j, k in zip(cuts, selected, strict=True) if k is not None}
        # Substitute the active coordinate into the affine intercepts.
        # Reconstruct its multiplier below, never assume its sign is valid.
        c = b.copy()
        for j, k in cut.items():
            fixed = -b[k] / rows[k][j]
            for i in links[j][0]:
                c[i] += rows[i][j] * fixed
        y = [F(0)] * len(rows)
        for group in groups(direction, links, cut):
            linear = sum(c[i] * direction[i] for i in group)
            for i, v in span(group, linear).items():
                y[i] = v
        for j, k in cut.items():
            y[k] = -sum(y[i] * rows[i][j] for i in links[j][0]) / rows[k][j]
        if any(y[k] < 0 for k in cut.values()):
            rejected += 1
            continue
        lower = split.check(K, y)
        assert lower == -sum(c[i] * v for i, v in enumerate(y) if i not in cut.values())
        candidates.append((lower, len(cut), y))
    # First in the product is always the all-free comparator.
    assert candidates[0][1] == 0
    _, count, winner = max(candidates, key=lambda item: (item[0], -item[1]))
    work = dict(
        faces=len(candidates) + rejected,
        rejected=rejected,
        cuts=count,
        spans=span.cache_info().misses,
        samples=calls,
        local_calls=piece.cache_info().misses,
    )
    return winner, candidates[0][2], work


def recover(K):
    """Input is just the full conic graph; layout and physical labels are unknown."""
    rows, cones, w, forced, blocks, _ = split.separate(K)
    if len(blocks) != 1:
        raise Unsupported("expected one coupled lift")
    indices, cols = blocks[0]
    sub = split.restrict(K, rows, cones, w, set(K["nonneg"]), indices, cols)
    winner, base, work = proposals(sub)

    def restore(y):
        full = {**forced, **dict(zip(indices, y, strict=True))}
        result = [full[i] for i in range(len(rows))]
        split.check(K, result)
        return result

    return restore(winner), restore(base), work
