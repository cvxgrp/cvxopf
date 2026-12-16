"""Deterministic synthetic nodal price sequences. No AC trajectory is implied."""

from dataclasses import replace
from math import sqrt
from random import Random

from ..breakpoint_recovery.adaptive import STEP
from ..device_transfer import fixtures, transfer

SEED = 20261214
TICKS = (6, 12, 24, 48, 168)


def battery(name, p, q):
    unit = replace(
        fixtures.IDEAL,
        capacity=8.0,
        apparent_power_rating=10.0,
        initial_soc=4.0,
        terminal_constraint="equality",
        terminal_soc=4.0,
    )
    return fixtures.Case(name, tuple(p), tuple(q), 1.0, 100, ideal=unit)


def stress(T, sign):
    h = float(STEP)
    w = 0.01
    p = [-w - 3 / sqrt(7), w + 0.3 / sqrt(100 - 0.09), -w + 0.8 * h, w + 0.55 * h]
    q = [1.0, 1.0, 0.01 * h, 0.53 * h]
    return battery(
        f"stress_{T}_{'up' if sign == 1 else 'down'}",
        [sign * x for x in p] + [0.0] * (T - 4),
        q + [1.0] * (T - 4),
    )


def inputs():
    yield battery("flat_24", [20.0] * 24, [1.0] * 24), STEP, True
    for T, sign in ((4, 1), (4, -1), (24, 1)):
        a = stress(T, sign)
        yield a, STEP, True
        yield replace(a, name=a.name + "_small"), STEP / 16, True
    for T in TICKS:
        # Identical prefixes; each horizon has its own final energy constraint.
        series = (
            18,
            16,
            14,
            13,
            14,
            16,
            20,
            22,
            21,
            18,
            15,
            12,
            10,
            9,
            10,
            13,
            17,
            23,
            29,
            27,
            24,
            22,
            21,
            20,
        )
        p = [series[t % 24] + (t // 24 % 3) * 0.25 for t in range(T)]
        q = [(-1) ** t * (1 + (t % 7) / 4) for t in range(T)]
        yield battery(f"daily_{T}", p, q), STEP, T in (6, 24)
        rng = Random(SEED)
        pairs = [
            (
                rng.randrange(80, 561) / 16,
                (1 if rng.randrange(2) else -1) * rng.randrange(2, 65) / 16,
            )
            for _ in range(T)
        ]
        yield battery(f"irregular_{T}", *zip(*pairs, strict=True)), STEP, T in (6, 24)


def graph(a):
    graph = transfer.extract(*transfer.native(a))
    actual, expected, lift, _ = transfer.align(a, graph)
    assert all(
        all(r.get(j, 0) == s.get(j, 0) for j in r.keys() | s.keys())
        for r, s in zip(actual, expected, strict=True)
    )
    assert lift.direction == graph["direction"]
    T = len(a.p)
    assert graph["shape"] == [14 * T + 3, 8 * T + 2]
    assert graph["nonneg"] == list(range(3 * T + 2, 8 * T + 3))
    return graph
