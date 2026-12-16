"""Adaptive policy and publication tests; no solver calls."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from experiments.opf_splitting.adaptive import run


def failure():
    return dict(
        outcome="solver_failure",
        status="infeasible",
        native={"status": "PrimalInfeasible"},
    )


def test_screen_rounds_up_only_when_necessary():
    assert run.initial_radius("screened", 0.0) == 0.001
    assert run.initial_radius("screened", 0.002 + run.EPS / 2) == 0.002
    assert run.initial_radius("screened", 0.002 + 2 * run.EPS) == 0.004
    assert run.initial_radius("screened", 0.1) == 0.016
    with pytest.raises(ValueError):
        run.initial_radius("screened", float("nan"))


def test_every_expansion_charged_and_centers_move_only_on_misses(monkeypatch):
    def fake(radius, build, kw, center, origin):
        assert origin == 0
        if radius < 0.016:
            assert center == 0
            return failure()
        return dict(candidate=center + 1, outcome="miss" if center < 2 else "passed")

    monkeypatch.setattr(run, "trial", fake)
    steps = run.correct("expand", None, None, 0, None)
    assert [s["radius"] for s in steps] == [*run.RADII, 0.016, 0.016]
    assert [s["center"] for s in steps] == [0] * 5 + [1, 2]
    assert steps[-1]["outcome"] == "passed"
    assert len(run.correct("screened", None, None, 0, 0.009)) == 3
    assert len(run.correct("wide", None, None, 0, None)) == 3


@pytest.mark.parametrize(
    "overrides",
    [
        dict(exception="backend exception"),
        dict(status="infeasible_inaccurate"),
        dict(native={"status": "AlmostPrimalInfeasible"}),
        dict(outcome="unusable_primal"),
    ],
)
def test_dont_expand_on_other_failures(monkeypatch, overrides):
    monkeypatch.setattr(run, "trial", lambda *a: failure() | overrides)
    assert len(run.correct("expand", None, None, None, None)) == 1


def test_radius_restored_after_interruption(monkeypatch):
    def interrupt(*a):
        assert run.method.TRUST == 0.008
        raise KeyboardInterrupt

    monkeypatch.setattr(run, "step", interrupt)
    with pytest.raises(KeyboardInterrupt):
        run.trial(0.008, None, None, None, None)
    assert run.method.TRUST == 0.001


def test_publication_and_interruption(monkeypatch):
    key = ("case9_ramp", 10, "wide")
    src = dict(source="file", call=10, candidate="hash")
    setup = dict(execution=dict(threads={"test": "1"}), order=[list(key)])
    monkeypatch.setattr(run, "prepare", lambda: (setup, {key[:2]: src}, {}))
    monkeypatch.setattr(run, "order", lambda: iter([key]))

    def fake(*a):
        return dict(
            case=key[0],
            budget=key[1],
            policy=key[2],
            wall_s=0.100,
            attempts=[dict(radius=0.016, center=0, **failure())],
            **src,
        )

    def interrupt(*a):
        raise KeyboardInterrupt

    with TemporaryDirectory(dir=run.SOURCE.parent) as folder:
        path = Path(folder) / "finished"
        monkeypatch.setattr(run, "evaluate", fake)
        run.execute(path)
        monkeypatch.setattr(run, "evaluate", interrupt)
        run.execute(path, resume=True)
        other = path.parent / "partial"
        with pytest.raises(KeyboardInterrupt):
            run.execute(other)
        with pytest.raises(ValueError, match="interrupted"):
            run.execute(other, resume=True)
