"""Recover a dual from an unlabeled CVXPY polyhedral support graph.

Admit only a fixed-endpoint chain, scalar boxes and a hinge per stage.
All operations after canonicalization use exact rational arithmetic.
"""

from dataclasses import dataclass
from fractions import Fraction as F

from ..block_recovery import split


def require(condition):
    if not condition:
        raise ValueError("unsupported chain or inconsistent witness")


@dataclass(frozen=True)
class Stage:
    row: int
    lower: int
    upper: int
    zero: int
    hinge: int
    scale: F
    radius: F
    first: F
    second: F


def read_chain(K):
    """Use incidence and signed coefficients only; no period or device tags."""
    A, cones, w, fixed, blocks, _ = split.separate(K)
    require(not cones and len(blocks) == 1)
    active = set(blocks[0][0])
    positive = set(K["nonneg"]) & active
    b = list(map(F, K["b"]))
    boxes, hinges, ends, edges = {}, {}, {}, {}
    for i in active:
        r = A[i]
        if len(r) == 1:
            ((j, a),) = r.items()
            if i in positive:
                require(abs(a) == 1)
                boxes[j, a] = i
            else:
                require(a == -1)
                ends[j] = i
        elif i in positive:
            require(len(r) == 2 and not b[i])
            j, d = sorted(r, key=r.get)
            require(r[j] == -1 and r[d] == 1)
            hinges[j] = d, i
        else:
            require(len(r) == 3 and not b[i])
            j, v, u = sorted(r, key=r.get)
            require(r[j] < -1 and r[v] == -1 and r[u] == 1)
            edges[u] = v, j, i
    require(len(ends) == 2 and len(edges) == len(hinges) > 0)
    (start,) = ends.keys() & edges.keys()
    (stop,) = ends.keys() - edges.keys()
    path = [start]
    stages = []
    claimed = set(ends.values())
    while path[-1] != stop:
        v, j, i = edges.pop(path[-1])
        scale = -A[i][j]
        d, hinge = hinges[j]
        lo, hi, zero = boxes[j, 1], boxes[j, -1], boxes[d, 1]
        require(b[lo] == b[hi] > 0 and b[zero] == 0 and w[d] < 0)
        # The two slopes are marginal support values per unit of inventory.
        stages.append(
            Stage(
                i,
                lo,
                hi,
                zero,
                hinge,
                scale,
                scale * b[hi],
                w[j] / scale,
                (w[j] + w[d]) / scale,
            )
        )
        claimed.update((i, lo, hi, zero, hinge))
        path.append(v)
    state = [(boxes[j, 1], boxes[j, -1]) for j in path]
    (capacity,) = {b[hi] for _, hi in state}
    for j, (lo, hi) in zip(path, state, strict=True):
        require(not w[j] and not b[lo])
        claimed.update((lo, hi))
    left, right = ends[start], ends[stop]
    require(not edges and claimed == active and capacity > 0)
    require(all(0 <= b[i] <= capacity for i in (left, right)))

    def restore(g):
        multipliers = {i: F(0) for i in active}
        multipliers.update(fixed)
        multipliers[left], multipliers[right] = g[0], -g[-1]
        for s, price in zip(stages, g, strict=True):
            multipliers[s.row] = price
            rate = s.scale * (s.first - price)
            fee = s.scale * (s.first - s.second)
            multipliers[s.hinge] = min(fee, max(F(0), rate))
            multipliers[s.zero] = fee - multipliers[s.hinge]
            multipliers[s.lower] = max(F(0), -rate)
            multipliers[s.upper] = max(F(0), rate - fee)
        for k, (lo, hi) in enumerate(state[1:-1], 1):
            change = g[k] - g[k - 1]
            multipliers[lo], multipliers[hi] = max(F(0), -change), max(F(0), change)
        y = [multipliers[i] for i in range(len(A))]
        split.check(K, y)
        return y

    return stages, b[left], b[right], capacity, restore


def relaxed(stages, initial, target):
    """Maximize support with the right total export, ignoring internal boxes."""
    x = [-s.radius for s in stages]
    remaining = initial - target - sum(x)
    require(remaining >= 0)
    slopes = [(-v, k) for k, s in enumerate(stages) for v in (s.first, s.second)]
    for _, k in sorted(slopes):
        increment = min(remaining, stages[k].radius)
        x[k] += increment
        remaining -= increment
        if not remaining:
            break
    require(not remaining)
    energy = [initial]
    for value in x:
        energy.append(energy[-1] - value)
    return energy


def dispatch(stages, initial, terminal, capacity):
    """Exact maximal violation split. In ties keep a compatible optimum."""
    T = len(stages)
    pending = [(0, T, initial, terminal)]
    energy = [None] * (T + 1)
    trace = []
    while pending:
        i, j, left, right = pending.pop()
        e = relaxed(stages[i:j], left, right)
        k = max(range(len(e)), key=lambda k: max(-e[k], e[k] - capacity))
        if 0 <= e[k] <= capacity:
            energy[i : j + 1] = e
            continue
        target = capacity if e[k] > capacity else F(0)
        trace.append([i, j, i + k, str(e[k]), str(target)])
        pending.extend([(i + k, j, target, right), (i, i + k, left, target)])
    return energy, trace


def compatible(stages, energy, capacity):
    """Intersect marginal price intervals with dual signs at every boundary.

    Interior: equal prices. Full: right >= left. Empty: left >= right.
    Propagate lower bounds on this path in two sweeps, then check uppers.
    """
    lo = min(s.second for s in stages)
    hi = max(s.first for s in stages)
    g, limits = [], []
    for t, s in enumerate(stages):
        x = energy[t] - energy[t + 1]
        require(-s.radius <= x <= s.radius)
        g.append(s.first if x < 0 else s.second if x < s.radius else lo)
        limits.append(s.second if x > 0 else s.first if x > -s.radius else hi)
    for t in range(1, len(g)):
        if energy[t] > 0:
            g[t] = max(g[t], g[t - 1])
    for t in reversed(range(1, len(g))):
        if energy[t] < capacity:
            g[t - 1] = max(g[t - 1], g[t])
    require(all(a <= b for a, b in zip(g, limits, strict=True)))
    return g


def recover(K):
    stages, initial, terminal, capacity, restore = read_chain(K)
    energy, trace = dispatch(stages, initial, terminal, capacity)
    prices = compatible(stages, energy, capacity)
    return restore(prices), prices, energy, trace
