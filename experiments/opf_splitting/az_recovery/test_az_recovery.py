"""Small exact comparisons, invalid witnesses and restart without scientific LPs."""

from dataclasses import replace
from fractions import Fraction as F
from itertools import product
from random import Random

import pytest

from experiments.opf_splitting.az_recovery import physical, recovery, run

A = physical.Input(37, 123, 1.0, 0.01, (4.0, 4.0, 2.0, 8.0, 1.0))


def test_permutation_and_control():
    r = run.calculate(A, lambda: [1.0] * A.T)
    check = run.verify(A, [2.0] * A.T, r)
    assert check["shortfall_usd"]["automatic"] == 0
    assert check["shortfall_usd"]["fresh_lp"] > 0
    assert check["splits"] > 0
    assert physical.lower(A, [F(0)] * A.T) < 0


def test_exact_against_exhaustive_lattice():
    # In units of one rating-hour, integral capacities give a
    # network-flow LP. Enumerate all possible integer states independently.
    rng = Random(2)
    for _ in range(24):
        prices = tuple(float(rng.randrange(-2, 4)) for _ in range(6))
        a = replace(A, prices=prices, capacity=2.0, rating_pu=0.015625)
        # 1.5625 MW rating: scale box and enumeration to the same rational grid.
        unit = 100 * F(a.rating_pu)
        a = replace(a, capacity=float(2 * unit))

        def value(inside):
            energy = (1, *inside, 1)
            x = [u - v for u, v in zip(energy, energy[1:])]
            if max(map(abs, x)) > 1:
                return F(0)  # idle is always feasible
            return unit * sum(
                F(0.01) * abs(v) - F(p) * v for v, p in zip(x, prices, strict=True)
            )

        expect = min(map(value, product(range(3), repeat=a.T - 1)))
        K = physical.graph(a)
        y, g, e, trace = recovery.recover(K)
        cost, _ = physical.audit(a, K, dict(eta=y, gamma=g, energy=e, trace=trace))
        assert cost == expect


@pytest.mark.parametrize("key", ["energy", "gamma", "eta"])
def test_corrupt(key):
    r = run.calculate(A, lambda: [0.0] * A.T)
    r["proof"][key][1] = "123456"
    with pytest.raises((AssertionError, ValueError)):
        run.verify(A, [0.0] * A.T, r)


def test_resume(tmp_path, monkeypatch):
    root = tmp_path / "sample"
    cases = [A, replace(A, unit=40)]
    prior = [[0.0] * A.T] * 2
    calls = []

    def stub(k, a):
        calls.append(k)
        if k and len(calls) < 4:
            raise KeyboardInterrupt
        return [2.0] * a.T

    def collect(mode="resume", revision=1, arms=cases):
        return run.collect(root, mode, dict(version=revision), arms, prior, stub)

    for mode in ("run", "resume"):
        with pytest.raises(KeyboardInterrupt):
            collect(mode)
    with pytest.raises(ValueError, match="settings"):
        collect(revision=2)
    with pytest.raises(ValueError, match="unit"):
        collect(arms=[replace(A, bus_index=2), cases[1]])
    result = collect()
    assert calls == [0, 1, 1, 1] and len(list(root.glob("*.stop"))) == 2

    def deny(*args, **kwargs):
        pytest.fail("repeated calculation")

    monkeypatch.setattr(recovery, "recover", deny)
    monkeypatch.setattr(run, "control", deny)
    assert result == collect("verify") == collect()
    assert calls == [0, 1, 1, 1]


def test_repeated_contact():
    a = replace(A, prices=(2.0, 8.0, 8.0, 2.0), rating_pu=0.5, capacity=10.0)
    r = run.calculate(a, lambda: [1.0] * a.T)
    result = run.verify(a, [0.0] * a.T, r)
    assert result["jumps"] < result["full"] + result["empty"]


def test_saved_week(monkeypatch):
    from experiments.opf_splitting.az_recovery.evidence import replay

    def deny(*args, **kwargs):
        pytest.fail("replay invoked a solver or search")

    monkeypatch.setattr(recovery, "recover", deny)
    monkeypatch.setattr(run.support, "inventory_prices", deny)
    book = replay.read_book()
    stats = replay.verify(book)
    assert all(s["pinned"] == 169 and s["different"] > 0 for s in stats)
    assert sum(s["different"] for s in stats) == 1571
    assert sum(s["changed"] for s in stats) == 2
    for r in book["fleet"]:
        a = physical.Input(**r["inputs"])
        result = run.verify(a, r["archived"], r["result"])
        assert result["shortfall_usd"]["automatic"] == 0
    book["fleet"][0]["inputs"]["prices"][10] += 1
    with pytest.raises(AssertionError):
        replay.verify(book)
