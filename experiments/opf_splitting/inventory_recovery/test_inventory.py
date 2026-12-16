"""Run without external solvers, and perturb inventory inputs independently."""

from dataclasses import replace
from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.inventory_recovery import contact, joint, run, separator
from experiments.opf_splitting.canonical_recovery.test_canonical import graph


@pytest.fixture(scope="module")
def hours():
    archive, _ = run.inputs()
    n = run.fixed.CASES[0]
    return run.fixed.frozen(n, archive[n])[2]


def test_no_gamma(hours, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("no black box solves")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    K, _ = joint.build(joint.unpriced(hours))
    fake = [
        replace(
            h,
            endpoint=F(10**6),
            controls=(),
            blocks=tuple(replace(b, gamma=F(-99999)) for b in h.blocks),
        )
        for h in hours
    ]
    G, parts = joint.build(joint.unpriced(fake))
    assert K == G

    def recover(G, parts):
        y, diag = separator.recover(G)
        return run.audit(G, parts, fake, y, diag)["battery"]

    base = recover(G, parts)
    assert F(base["states"][-1]) == 18 and F(base["price"]) != next(
        b.gamma for b in hours[0].blocks if b.family == "storage"
    )
    # Change only the physical terminal equality. Both targets leave state bounds redundant.
    variants = [
        [
            replace(b, unit=replace(b.unit, terminal_soc=22.0))
            if b.family == "storage"
            else b
            for b in period
        ]
        for period in joint.unpriced(fake)
    ]
    altered = recover(*joint.build(variants))
    assert F(altered["states"][-1]) == 22 and F(altered["price"]) > F(base["price"])
    for a in (base, altered):
        assert 0 <= F(a["feasible"]) - F(a["lower"]) < F(1, 10**15)


def test_dead_direction():
    with pytest.raises(separator.Unsupported):
        separator.search(lambda x: (F(0), []))
    with pytest.raises(separator.Unsupported):
        separator.partition(graph([[1], [1], [1]], [0, 0, 0], [0], [], []))


def test_no_shortcuts(hours):
    K, parts = joint.build(joint.unpriced(hours))
    battery = parts[-1]
    assert all(p.gamma == 0 for p in battery.blocks)
    assert not battery.fee and battery.graph["shape"] == [45, 26]
    bad = dict(p=["0", "0", "0"], q=["0"] * 3)
    with pytest.raises(AssertionError):
        contact.evaluate(battery.blocks, bad)
    with pytest.raises(AssertionError):
        contact.evaluate(battery.blocks, dict(bad, p=["11", "-9", "0"]))
    K["direction"][0] += 1
    with pytest.raises(ValueError):
        joint.align(K, parts)


def test_repeat_resume(tmp_path, monkeypatch):
    root = tmp_path / "batch"
    monkeypatch.setattr(run.fixed, "CASES", "ab")
    cases = [dict(case=n, bounds=dict(canonical="1")) for n in "ab"]
    monkeypatch.setattr(run, "inputs", lambda: (dict.fromkeys("ab"), cases))
    meta = dict(prior=run.PRIOR, start="", revision="", local="", depth=1)
    monkeypatch.setattr(run, "metadata", meta.copy)
    calls = []

    def fake(name, *_):
        calls.append(name)
        if len(calls) in (2, 3):
            raise KeyboardInterrupt
        b = dict(lower="0", feasible="0", price="0")
        return dict(case=name, arms=dict(canonical=dict(lower="1", battery=b))), len(
            calls
        )

    monkeypatch.setattr(run, "calculate", fake)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    pin = run.lab.digest(root / "a.json")
    meta.update(depth=2)
    with pytest.raises(ValueError):
        run.process(root, "resume")
    meta.update(depth=1)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "resume")
    assert not (root / "summary.json").exists()
    run.process(root, "resume")
    run.process(root, "resume")
    assert calls == list("abbb") and run.lab.digest(root / "a.json") == pin
    run.process(root, "verify")
    assert calls == list("abbbab")
