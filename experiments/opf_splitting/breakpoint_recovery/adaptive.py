"""Propose breakpoints by finite changes in the verified canonical dual bound."""

from fractions import Fraction as F
from functools import lru_cache

from ..block_recovery import split
from ..canonical_recovery import canonical
from ..inventory_changes import faces
from ..inventory_recovery import separator

STEP = F(1, 2**40)
Unsupported = canonical.Unsupported


def sides(direction, links, rows, cuts):
    """Orient the path by signed incidence, independently of row/column order."""
    out = {}
    for j in cuts:
        pair = links[j][0]
        left, right = sorted(pair, key=lambda i: direction[i] * rows[i][j])
        if (
            direction[left] * rows[left][j] != -1
            or direction[right] * rows[right][j] != 1
        ):
            raise Unsupported("expected unit incidence")
        parts = faces.groups(direction, links, {j})
        before, after = sorted(parts, key=lambda group: left not in group)
        if right not in after:
            raise Unsupported("expected a path")
        out[j] = set(before)
    if len({len(z) for z in out.values()}) != len(cuts):
        raise Unsupported("ambiguous ordering")
    return out


def recover(K):
    """Use the graph only. Return the full dual, visited faces, and search counts."""
    parent, cones, w, forced, blocks, _ = split.separate(K)
    if len(blocks) != 1:
        raise Unsupported("expected one coupled lift")
    ids, cols = blocks[0]
    sub = split.restrict(K, parent, cones, w, set(K["nonneg"]), ids, cols)
    rows, direction, links, local, cuts = faces.structure(sub)
    before = sides(direction, links, rows, cuts)
    b = list(map(F, sub["b"]))
    samples = 0

    @lru_cache(maxsize=1024)
    def piece(i, t):
        indices, graph, slope = local[i]
        v = [x + t * d for x, d in zip(graph["direction"], slope, strict=True)]
        y, _ = canonical.recover(dict(graph, direction=v))
        vals = dict(zip(indices, y, strict=True))
        return vals, sum(b[k] * x for k, x in vals.items())

    @lru_cache(maxsize=None)
    def price(group, linear):
        def evaluate(t):
            return linear * t + sum(piece(i, t)[1] for i in group if i in local), t

        best, diag = separator.search(evaluate)
        nonlocal samples
        samples += diag["evaluations"]
        return best

    def assemble(prices, active):
        y = [F(0)] * len(rows)
        for i, t in prices.items():
            y[i] = t * direction[i]
            if i in local:
                for k, x in piece(i, t)[0].items():
                    y[k] = x
        for j, k in active.items():
            y[k] = -sum(y[i] * rows[i][j] for i in links[j][0]) / rows[k][j]
            if y[k] <= 0:
                raise Unsupported("selected multiplier lost its sign")
        full = {**forced, **dict(zip(ids, y, strict=True))}
        eta = [full[i] for i in range(len(parent))]
        return split.check(K, eta), eta

    active = {}
    trace = []
    probes = 0
    while True:
        # Substitute only previously selected faces into the span intercepts.
        c = b.copy()
        for j, k in active.items():
            fixed = -b[k] / rows[k][j]
            for i in links[j][0]:
                c[i] += rows[i][j] * fixed
        groups = faces.groups(direction, links, active)
        prices = {}
        for group in groups:
            t = price(group, sum(direction[i] * c[i] for i in group))
            prices.update(dict.fromkeys(group, t))
        lower, eta = assemble(prices, active)
        if trace and lower <= trace[-1]["lower"]:
            raise Unsupported("reoptimization failed to improve")
        state = dict(
            lower=lower,
            prices={ids[i]: prices[i] for i in local},
            probes={},
            selected=None,
        )
        trace.append(state)
        best = lower
        chosen = None
        for j in sorted(cuts.keys() - active.keys(), key=lambda j: len(before[j])):
            pair, choices = links[j]
            group = next(g for g in groups if pair.issubset(g))
            for k in sorted(choices, key=lambda k: -rows[k][j]):
                # At equal prices this creates multiplier 2h on row k.
                # A lower row has coefficient +1; an upper row has -1.
                step = STEP * rows[k][j]
                trial = prices.copy()
                for i in group:
                    trial[i] += step if i in before[j] else -step
                value, _ = assemble(trial, {**active, j: k})
                probes += 1
                state["probes"][ids[k]] = value
                if value > best:
                    best, chosen = value, (j, k)
        if chosen is None:
            break
        j, k = chosen
        active[j] = k
        state["selected"] = ids[k]
    return (
        eta,
        trace,
        dict(
            faces=len(trace),
            cuts=len(active),
            probes=probes,
            spans=price.cache_info().misses,
            samples=samples,
            local_calls=piece.cache_info().misses,
        ),
    )
