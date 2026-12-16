"""Rational primal witnesses for the battery and the constant-price relaxation."""

from fractions import Fraction as F

from ..inventory_recovery.contact import root


def construct(a, y, relaxed):
    S, cap, start, end, w = map(
        F,
        (
            a.ideal.apparent_power_rating,
            a.ideal.capacity,
            a.ideal.initial_soc,
            a.ideal.terminal_soc,
            a.ideal.aging_weight,
        ),
    )
    p = []
    for x, q, g in zip(map(F, a.p), map(F, a.q), y[1:4], strict=True):
        v = x - g
        s = max(F(0), abs(v) - w)
        if not q:
            raise ValueError("contact needs nonzero reactive prices")
        p.append((1 if v > 0 else -1) * root(S * S * s * s / (s * s + q * q)))
    if relaxed:
        # Keep the exact energy budget, but allow out-of-range intermediate states.
        k = min(range(3), key=lambda i: abs(p[i]))
        p[k] += start - end - sum(p)
        E = [start, start - p[0], start - p[0] - p[1], end]
    else:
        E = [start]
        for t in range(2):
            v = min(cap, max(F(0), E[-1] - p[t]))
            if y[14 + t]:
                v = F(0)
            if y[17 + t]:
                v = cap
            E.append(v)
        E.append(end)
        p = [x - z for x, z in zip(E, E[1:])]
    q = [
        (1 if r > 0 else -1) * root(S * S - x * x) for x, r in zip(p, a.q, strict=True)
    ]
    return dict(energy=list(map(str, E)), p=list(map(str, p)), q=list(map(str, q)))
