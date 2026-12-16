"""Verify durable screened/resized evidence and retry accounting without solves."""

import pytest
from experiments.opf_splitting.trust import replay_guard as g, replay_wide as w


def saved(run, key):
    f = g.batch.record(g.directory(run), key)
    if not f.exists():
        pytest.skip("Requires local trust investigation records")
    r = g.read(f)
    kw = g.batch.history.fixture(key[0])
    build = g.batch.build_opf_multistep(**kw)
    return r, kw, build


def test_changed_step_radius_rejected():
    r, kw, b = saved("guard", ("case14_ramp", -1, "adaptive"))
    v, p = g.cold.initialize(kw, b, "angle")
    g.simulate(r, kw, b, "guard", v, p)
    r["steps"][0]["next_radius"] = 0.777
    with pytest.raises(ValueError, match="Resize"):
        g.simulate(r, kw, b, "guard", v, p)


def test_skips_are_not_calls():
    r, kw, b = saved("tangent_screen", ("case30_ramp", 0, "screen"))
    v, p = g.cold.initialize(kw, b, "angle")
    paid, prior, _ = g.simulate(r, kw, b, "tangent_screen", v, p)
    assert paid == len(r["steps"]) - 1 and prior == 0
    r["steps"][0]["check"]["reject"] = False
    with pytest.raises(ValueError):
        g.simulate(r, kw, b, "tangent_screen", v, p)


def test_replay_keeps_prior_failure():
    r, kw, b = saved("loose", ("case30_ramp", 0, "quarter"))
    v, p = g.cold.initialize(kw, b, "angle")
    calls, prior, _ = g.simulate(r, kw, b, "loose", v, p)
    assert prior == 3 and calls == 2
    r["paid"] -= 1
    with pytest.raises(ValueError, match="Prior costs"):
        g.simulate(r, kw, b, "loose", v, p)


def test_shared_prefix_cannot_change():
    key = ("tree9_ramp", 13, "wide")
    r, kw, b = saved("wide", key)
    prior, _ = w.wide.donor(key)
    w.validate(key, r, prior, kw, b)
    r["steps"][0]["solve_s"] = 0
    with pytest.raises(ValueError, match="Prefix"):
        w.validate(key, r, prior, kw, b)
