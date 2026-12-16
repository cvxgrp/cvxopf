"""Feasible battery paths and independent physical checks; no optimizer or search."""

from fractions import Fraction as F
from functools import lru_cache
from math import isqrt

from ..device_transfer import transfer
from ..inventory_recovery.contact import GRID, root

GAP = F(1, 10**12)


def params(a):
    u = a.ideal
    assert (
        a.delta == 1 and u.terminal_constraint == "equality" and u.terminal_cost is None
    )
    return tuple(
        map(
            F,
            (
                u.apparent_power_rating,
                u.capacity,
                u.initial_soc,
                u.terminal_soc,
                u.aging_weight,
            ),
        )
    )


def witness(a, y):
    S, cap, initial, final, w = params(a)
    T = len(a.p)
    g = y[1 : T + 1]
    prices = list(map(F, a.q))
    power = []
    for p, q, t in zip(map(F, a.p), prices, g, strict=True):
        v = p - t
        h = max(0, abs(v) - w)
        power.append((1 if v >= 0 else -1) * root(S**2 * h**2 / (h**2 + q**2)))
    anchors = {0: initial, T: final}
    for j in range(1, T):
        if g[j] != g[j - 1]:
            anchors[j] = cap if g[j] > g[j - 1] else F(0)
    E = [F(0)] * (T + 1)
    edges = sorted(anchors)
    for i, j in zip(edges, edges[1:]):
        # Enforce each energy budget exactly, absorbing remaining rounding
        # at a responsive, non-idle hour (important for very small |q|).
        k = min(range(i, j), key=lambda t: (not power[t], abs(prices[t])))
        E[i], E[j] = anchors[i], anchors[j]
        for t in range(i, k):
            E[t + 1] = min(cap, max(F(0), E[t] - power[t]))
        for t in reversed(range(k + 1, j)):
            E[t] = min(cap, max(F(0), E[t + 1] + power[t]))
    P = [x - z for x, z in zip(E, E[1:])]
    Q = [
        (1 if q > 0 else -1) * root(S * S - x * x)
        for x, q in zip(P, prices, strict=True)
    ]
    return dict(energy=list(map(str, E)), p=list(map(str, P)), q=list(map(str, Q)))


def bounds(a, K, y, point):
    S, cap, initial, final, w = params(a)
    transfer.check_cone(K, y)
    cost, r = transfer.residual(transfer.rows(K), K["direction"], y)
    assert not any(r)
    T = len(a.p)
    g = y[1 : T + 1]
    assert y[0] == g[0] and y[T + 1] == -g[-1]
    off = 3 * T + 2
    lo = y[off + T : off + 2 * T]
    hi = y[off + 2 * T : off + 3 * T]
    assert lo[-1] == hi[-1] == 0
    E, P, Q = [list(map(F, point[k])) for k in ("energy", "p", "q")]
    assert len(E) == T + 1 and E[0] == initial and E[-1] == final
    assert all(0 <= x <= cap for x in E)
    lower = final * g[-1] - initial * g[0] - cap * sum(hi)
    upper = F(0)
    for i, (x, z, p, q) in enumerate(zip(P, Q, map(F, a.p), map(F, a.q), strict=True)):
        assert x == E[i] - E[i + 1] and x * x + z * z <= S * S and q
        if i < T - 1:
            assert hi[i] - lo[i] == g[i + 1] - g[i] and not hi[i] * lo[i]
            assert not hi[i] * (cap - E[i + 1]) and not lo[i] * E[i + 1]
        ceiling = S * S * y[off + i]
        for k in (i, i + T):
            head, tail, _ = K["soc"][k]
            ceiling += y[head] - y[tail]
        assert ceiling >= 0 and ceiling**2 >= S * S * (
            max(0, abs(p - g[i]) - w) ** 2 + q * q
        )
        lower -= ceiling
        upper += w * abs(x) - p * x - q * z
    assert lower == -cost and upper >= lower
    return lower, upper


def margin(a, point, gap, j):
    """Certified distance of optimal E_j from the nearest limit via either endpoint."""
    S, cap, *_ = params(a)
    z = F(point["energy"][j])
    scale = min(sum(S / abs(F(q)) for q in side) for side in (a.q[:j], a.q[j:]))
    radius = root(2 * gap * scale) + F(1, GRID)
    assert radius**2 >= 2 * gap * scale
    return min(z, cap - z) - radius


def check_trace(a, h, path, work, stop):
    """Replay split rankings from physical data and saved span prices, not the graph."""
    S, cap, E0, ET, w = params(a)
    T = len(a.p)

    @lru_cache(maxsize=None)
    def trial(i, j, u, v, t):
        # Closed form counterpart to the two lifted square cones.
        def disk(k, price):
            e = max(0, abs(F(a.p[k]) - price) - w)
            r = (e * e + F(a.q[k]) ** 2) / 4
            n = isqrt((r * 2**144) // (S * S))
            return min(S * S * d + r / d for d in (F(n, 2**72), F(n + 1, 2**72)) if d)

        def cost(k, price):
            return sum((disk(t0, price) for t0 in k), F(0))

        if j == i + 1:
            return []
        base = cost(range(i, j), t)
        out = []
        for sign, target in [(-1, F(0)), (1, cap)]:
            left = t - sign * h
            right = t + sign * h
            prefix = F(0)
            suffix = cost(range(i, j), right)
            for k in range(i + 1, j):
                prefix += disk(k - 1, left)
                suffix -= disk(k - 1, right)
                diff = (
                    base
                    - prefix
                    - suffix
                    + (t - left) * u
                    + (right - t) * v
                    + (left - right) * target
                )
                out.append((diff, k, sign))
        return out

    active = {}
    probes = added = dropped = 0
    visited = set()
    for n, state in enumerate(path):
        keys = sorted(active)
        assert state["cuts"] == [k * active[k] for k in keys]
        edges = [0, *keys, T]
        e = [E0, *(cap if active[k] > 0 else F(0) for k in keys), ET]
        prices = list(map(F, state["prices"]))
        assert len(prices) == len(keys) + 1
        parts = list(zip(edges[:-1], edges[1:], e[:-1], e[1:], prices, strict=True))
        visited.update(parts)
        bad = [
            (active[k] * (prices[m + 1] - prices[m]), k)
            for m, k in enumerate(keys)
            if active[k] * (prices[m + 1] - prices[m]) <= 0
        ]
        if bad:
            _, k = min(bad)
            assert state["release"] == k * active.pop(k) and state["insert"] is None
            dropped += 1
            continue
        assert state["release"] is None
        if stop in ("no_progress", "adjacent_step") and n == len(path) - 1:
            break
        gains = [choice for part in parts for choice in trial(*part)]
        probes += len(gains)
        win = None
        best = F(0)
        for gain, k, s in sorted(gains, key=lambda x: x[1:]):
            if gain > best:
                best, win = gain, s * k
        assert state["insert"] == win
        if win is None:
            assert n == len(path) - 1 and stop == "candidate"
        else:
            active[abs(win)] = 1 if win > 0 else -1
            added += 1
    assert (
        work["probes"] == probes
        and work["insertions"] == added
        and work["releases"] == dropped
    )
    assert len(visited) == work["spans"]
    if stop == "candidate":
        assert path[-1]["insert"] is None and path[-1]["release"] is None
        return [t for i, j, _, _, t in parts for _ in range(i, j)]
    return None
