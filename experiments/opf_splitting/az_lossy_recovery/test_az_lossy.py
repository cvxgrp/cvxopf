"""Lossy graph proof, cyclic seam, invalid input and interrupted publication checks."""

from dataclasses import replace
from fractions import Fraction as F
from random import Random

import pytest

from experiments.opf_splitting.az_lossy_recovery import physical, recovery, run

A = physical.Input(37, 123, 5.0, 0.1, (6.0, 2.0, 3.0, 1.0), 0.99, 0.95, 1 / 0.95, False)


@pytest.mark.parametrize("cyclic", [True, False])
def test_against_original_and_permutation(cyclic):
    a = replace(A, cyclic=cyclic)
    r = run.calculate(a, lambda: [0.0] * a.T)
    report = run.verify(a, [1.0] * a.T, r)
    assert (
        report["shortfall_usd"]["automatic"] == 0 < report["shortfall_usd"]["fresh_lp"]
    )
    assert report["trials"] == (2 if cyclic else 1)
    assert report["initial_mwh"] == (5 if cyclic else 2.5)
    assert report["wrap"] < 0


@pytest.mark.parametrize("cyclic", [True, False])
def test_longer_chains(cyclic):
    rng = Random(9)
    for _ in range(12):
        a = replace(
            A,
            cyclic=cyclic,
            rating_pu=0.013,
            prices=tuple(float(rng.randrange(1, 10)) for _ in range(18)),
        )
        K = physical.graph(a)
        y, g, e, trace = recovery.recover(K)
        physical.audit(a, K, dict(eta=y, gamma=g, energy=e, trace=trace))


def test_empty_anchor_invalid_with_interior_start():
    a = replace(A, cyclic=True, rating_pu=0.015625, prices=(6.0, 1.0, 1.0))
    K = physical.graph(a)
    y, g, e, trace = recovery.recover(K)
    assert len(trace) > 1 and 0 < e[0] < a.capacity and e[0] == e[-1]
    assert g[-1] == F(a.rho) * g[0]
    physical.audit(a, K, dict(eta=y, gamma=g, energy=e, trace=trace))
    y[0] += 1
    with pytest.raises(ValueError):
        physical.audit(a, K, dict(eta=y, gamma=g, energy=e, trace=trace))


def test_reject_unsupported_regime():
    with pytest.raises(recovery.split.Unsupported):
        recovery.recover(physical.graph(replace(A, prices=(1.0, -2.0, 5.0))))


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


@pytest.mark.parametrize("week", [4, 5])
def test_portable_books(week, monkeypatch):
    from experiments.opf_splitting.az_lossy_recovery.evidence import replay

    def fail(*args, **kwargs):
        pytest.fail("verifying must not refit")

    monkeypatch.setattr(run.support, "inventory_prices", fail)
    monkeypatch.setattr(recovery, "recover", fail)
    book = replay.read_book(week)
    stats = replay.verify(book)
    assert all(row["pinned"] == 169 and row["alternate"] > 0 for row in stats)
    assert sum(row["alternate"] for row in stats) == {4: 717, 5: 849}[week]
    for row in book["fleet"]:
        a = physical.Input(**row["inputs"])
        note = run.verify(a, row["archived"], row["result"])
        assert note["shortfall_usd"]["automatic"] == 0
    # The physical objective can be indifferent to a small change of price
    # at idle. The graph identity, unlike that value, must still change.
    altered = replay.read_book(week)["fleet"][0]
    altered["inputs"]["prices"][1] += 1
    with pytest.raises(AssertionError):
        run.verify(
            physical.Input(**altered["inputs"]), altered["archived"], altered["result"]
        )
    book["fleet"][0]["result"]["proof"]["gamma"][1] = "-1"
    with pytest.raises(AssertionError):
        replay.verify(book)


def test_difference_uses_exact_endpoints():
    from experiments.opf_splitting.az_lossy_recovery.evidence import replay

    a, b = map(replay.read_book, [4, 5])
    assert replay.difference(a, b, "automatic") == (2730.366026, 2730.369239)
