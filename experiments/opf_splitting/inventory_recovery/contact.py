"""Original-unit checks and feasible contact for a three-hour ideal battery."""

from fractions import Fraction as F
from math import isqrt

GRID = 2**112


def root(x):
    if x < 0:
        raise ValueError("negative radicand")
    return F(isqrt(x.numerator * GRID**2 // x.denominator), GRID)


def params(blocks):
    a = blocks[0].unit
    assert len(blocks) == 3 and all(b.unit == a for b in blocks)
    assert a.terminal_constraint == "equality" and a.terminal_cost is None
    return tuple(
        map(
            F,
            (
                a.apparent_power_rating,
                a.capacity,
                a.initial_soc,
                a.terminal_soc,
                a.aging_weight,
            ),
        )
    )


def proposal(blocks, gamma):
    """Reconstruct P from disk contact, correct the endpoint, then round Q inward."""
    S, _, start, end, weight = params(blocks)
    p = []
    for b in blocks:
        v = b.p - gamma
        z = max(F(0), abs(v) - weight)
        if not b.q:
            raise ValueError("reactive price zero: contact not covered")
        magnitude = root(S**2 * z**2 / (z**2 + b.q**2))
        p.append(magnitude if v > 0 else -magnitude)
    j = min(range(len(p)), key=lambda i: abs(p[i]))
    p[j] += start - end - sum(p)
    q = [
        (1 if b.q > 0 else -1) * root(S**2 - x * x)
        for x, b in zip(p, blocks, strict=True)
    ]
    return dict(p=list(map(str, p)), q=list(map(str, q)))


def evaluate(blocks, point):
    """Feasibility and objective in physical units; no multiplier needed."""
    S, cap, e, end, weight = params(blocks)
    states = [e]
    value = F(0)
    assert 0 <= e <= cap
    for b, x, y in zip(blocks, map(F, point["p"]), map(F, point["q"]), strict=True):
        assert x * x + y * y <= S * S
        e -= x
        assert 0 <= e <= cap
        states.append(e)
        value += weight * abs(x) - b.p * x - b.q * y
    assert e == end
    return value, states


def envelope(blocks, gamma):
    """Outward enclosure of the exact price-relaxed infimum, not a dual proposal."""
    S, _, start, end, weight = params(blocks)
    lower = upper = gamma * (end - start)
    for b in blocks:
        v = max(F(0), abs(b.p - gamma) - weight)
        norm2 = S**2 * (v**2 + b.q**2)
        lo = root(norm2)
        hi = lo + F(1, GRID)
        assert lo * lo <= norm2 < hi * hi
        lower -= hi
        upper -= lo
    return lower, upper


def hourly(a, y):
    """Split only the intercept for old hourly floors, never the optimization."""
    S, cap, start, end, weight = params(a.blocks)
    assert S < start < cap - S and S < end < cap - S
    g = y[1]
    assert y[:5] == [g, g, g, g, -g] and not any(y[14:20])
    assert a.graph["shape"] == [45, 26] and not a.offset and not a.fee
    assert not a.mapping[-1]["changed"]
    soc = a.graph["soc"]
    out = []
    for t, b in enumerate(a.blocks):
        term = -y[11 + t] * S * S
        for i, j, _ in (soc[t], soc[t + 3]):
            term -= y[i] - y[j]
        # Independent support inequality for this assigned hourly contribution.
        z = max(F(0), abs(b.p - g) - weight)
        assert term <= 0 and term**2 >= S**2 * (z * z + b.q * b.q)
        out.append(term)
    out[0] += g * (end - start)
    return g, out
