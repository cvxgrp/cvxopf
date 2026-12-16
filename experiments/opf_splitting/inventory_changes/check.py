"""Verification uses physical units and the original, unpermuted canonical lift."""

from fractions import Fraction as F

from ..block_recovery.evidence.replay import direct
from . import cases

GAP = F(1, 10**12)
TOL = F(1, 10**8)


def reference(a, E, g):
    """Analytical contact and marginal conditions for independently constructed prices."""
    if a.name not in cases.PATTERNS and a.name != "weak":
        return
    if a.name == "weak":
        target = [2, 8, 2, 2]
        assert all(abs(x - 10) <= TOL for x in g)
        # Direct exact weak-contact control: (P,Q)=(-6,8),(6,8),(0,10).
        for p, q, x, y in zip(a.p, a.q, (-6, 6, 0), (8, 8, 10), strict=True):
            assert x * x + y * y == 100
            assert F(p) - 10 == F(q) * x / y + F(a.ideal.aging_weight) * (
                (x > 0) - (x < 0)
            )
    else:
        anchors = {0: 4, 3: 4}
        for t, state in enumerate(a.name, 1):
            if state != "I":
                anchors[t] = 8 if state == "U" else 0
            jump = g[t] - g[t - 1]
            if state == "I":
                assert jump == 0
            else:
                assert (jump if state == "U" else -jump) > 5
        target = []
        for t in range(4):
            i = max(k for k in anchors if k <= t)
            j = min(k for k in anchors if k >= t)
            target.append(
                F(anchors[i])
                if i == j
                else F((j - t) * anchors[i] + (t - i) * anchors[j], j - i)
            )
    assert all(abs(x - v) <= TOL for x, v in zip(E, target, strict=True))
    for t, price in enumerate(g):
        p = target[t] - target[t + 1]
        slope = F(a.p[t]) - price
        w = F(a.ideal.aging_weight)
        if p == 0:
            assert abs(slope) <= w + TOL
        else:
            # Invert the slope of the reactive disk support, without a floating root.
            v = slope * (1 if p > 0 else -1) - w
            r2 = F(a.q[t]) ** 2 * p * p / (100 - p * p)
            assert v > TOL and (v - TOL) ** 2 <= r2 <= (v + TOL) ** 2


def verify(a, K, y, point, relaxed):
    lower = direct(K, y)
    g = y[1:4]
    assert y[0] == g[0] and y[4] == -g[2]
    lo, hi = y[14:17], y[17:20]
    assert not lo[-1] and not hi[-1]
    if relaxed:
        assert not any(lo + hi)
    E, P, Q = [list(map(F, point[k])) for k in ("energy", "p", "q")]
    assert len(E) == 4 and len(P) == len(Q) == 3
    unit = a.ideal
    S, cap, w = map(F, (unit.apparent_power_rating, unit.capacity, unit.aging_weight))
    assert unit.terminal_constraint == "equality" and a.delta == 1
    assert E[0] == F(unit.initial_soc) and E[3] == F(unit.terminal_soc)
    assert 0 <= E[0] <= cap and 0 <= E[3] <= cap
    slacks = []
    for k in range(2):
        assert g[k + 1] - g[k] == hi[k] - lo[k] and not hi[k] * lo[k]
        if not relaxed:
            assert 0 <= E[k + 1] <= cap
        slacks.append(lo[k] * E[k + 1] + hi[k] * (cap - E[k + 1]))
    predicted = g[2] * E[3] - g[0] * E[0] - cap * sum(hi)
    cost = F(0)
    for i, (x, z) in enumerate(zip(P, Q, strict=True)):
        assert x * x + z * z <= S * S and E[i + 1] == E[i] - x
        p, q = F(a.p[i]), F(a.q[i])
        rate = w * abs(x) - p * x - q * z
        cost += rate
        # Affine disk ceiling includes the two square-cone intercepts.
        D = S * S * y[11 + i]
        for j in (i, i + 3):
            h, t, _ = K["soc"][j]
            D += y[h] - y[t]
        slope = max(F(0), abs(p - g[i]) - w)
        assert D >= 0 and D**2 >= S * S * (slope * slope + q * q)
        predicted -= D
        slacks.append(D + rate + g[i] * x)
    assert predicted == lower and min(slacks) >= 0 and sum(slacks) == cost - lower
    assert 0 <= cost - lower <= GAP
    if not relaxed:
        reference(a, E, g)
    return lower, cost
