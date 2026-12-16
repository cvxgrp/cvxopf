"""Exact-price brackets for the four-hour counterexample, without a graph."""

from fractions import Fraction as F

from experiments.opf_splitting.inventory_recovery.contact import GRID, root
from experiments.opf_splitting.long_breakpoints.cases import stress


def test_wrong_first_breakpoint():
    a = stress(4, 1)
    u = a.ideal
    assert a.delta == 1 and u.apparent_power_rating == 10 and u.capacity == 8
    assert u.initial_soc == u.terminal_soc == 4 and u.terminal_constraint == "equality"
    assert u.terminal_cost is None and u.aging_weight == 0.01
    p, q = tuple(map(F, a.p)), tuple(map(F, a.q))
    assert len(p) == len(q) == 4 and min(q) > 0
    w, h, eps = F(u.aging_weight), F(1, 2**40), F(1, GRID)

    def excess(i, g):
        x = p[i] - g
        return x - max(-w, min(w, x))

    def power(i, g):
        # Unique disk contact; signed discharge falls with inventory price g.
        x = excess(i, g)
        mag = root(100 * x**2 / (x**2 + q[i] ** 2))
        return mag if x >= 0 else -mag  # absolute error < eps

    def bracket(first, end, discharge, lo, hi):
        def mismatch(g):
            return sum(power(i, g) for i in range(first, end)) - discharge

        assert mismatch(lo) > 4 * eps and mismatch(hi) < -4 * eps
        return lo, hi

    # Relaxed endpoint-only path. E1 > 11.4, then E2 = E3 < E1.
    left, right = bracket(0, 4, 0, F(0), h / 1000)
    assert -8 < power(0, right) - eps and power(0, left) + eps < F("-7.4")
    assert F(".29") < power(1, right) - eps and power(1, left) + eps < F(".31")
    assert excess(2, left) == excess(2, right) == 0

    def check_winner(n, end_energy, lo, hi, step, winner):
        # The change in -support for +step decreases with g (concavity).
        # For -step it increases. Enclose each term at the bracket endpoints.
        def disk(i, g):
            return -root(100 * (excess(i, g) ** 2 + q[i] ** 2))

        def gain(j, sign, side):
            value = sign * (2 * (0 if sign > 0 else 8) - 4 - end_energy) * step
            for i in range(n):
                direction = sign if i < j else -sign
                g = hi if direction == side else lo
                value += disk(i, g + direction * step) - disk(i, g)
            return value - side * 2 * n * eps

        best = gain(winner, -1, 1)
        assert best > step / 4
        for j in range(1, n):
            for sign in (-1, 1):
                if (j, sign) != (winner, -1):
                    assert best - gain(j, sign, -1) > step / 4

    # Large probe chooses 3U despite E1 being higher. Small probe chooses 1U.
    check_winner(4, 4, left, right, h, 3)
    # Hour index 2 now operates just above the positive cycling kink.
    kink = p[2] - w
    prefix = bracket(0, 3, -4, kink - h / 250, kink - h / 500)
    check_winner(3, 8, *prefix, h, 1)
    narrow = bracket(0, 4, 0, h / 10000, h / 5000)
    check_winner(4, 4, *narrow, h / 16, 1)

    # Refit with E1 = E3 = 8: the jump at 3 must be negative.
    mid, _ = bracket(1, 3, 0, F(".79") * h, F(".81") * h)
    _, last = bracket(3, 4, 4, F(".31") * h, F(".32") * h)
    assert last - mid < F("-.46") * h

    # E1 alone: disk contacts meet both endpoints, and the only price
    # increase is at capacity. Feasibility + complementary slackness
    # certifies optimality. Each disk response is unique since q > 0.
    _, first = bracket(0, 1, -4, F("-.8"), F("-.6"))
    lo, hi = bracket(1, 4, 4, F(".33") * h, F(".35") * h)
    assert first < lo
    assert F(".29") < power(1, hi) - eps and power(1, lo) + eps < F(".31")
    assert excess(2, lo) == excess(2, hi) == 0  # 7.69 < E2 = E3 < 7.71
