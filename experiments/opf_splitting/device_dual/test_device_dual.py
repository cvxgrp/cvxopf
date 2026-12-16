"""No optimizer required for these checks."""

from fractions import Fraction as F
import pytest
from experiments.opf_splitting.device_dual import cases, cones, run


def test_orthant_and_equality():
    # max 2x, x<=3 -> eta >= 0, -eta+2=0, lower -6
    k = dict(matrix=[[-1.0]], b=[3.0], direction=[2.0], nonneg=[0], soc=[])
    with pytest.raises(ValueError, match="stationarity"):
        cones.check(k, [F(2) + F(1, 10**12)])
    assert cones.check(k, cones.repair(k, [2.1])) == -6
    with pytest.raises(ValueError, match="orthant"):
        cones.check(dict(k, direction=[-2.0]), [F(-2)])


def test_soc():
    k = dict(
        matrix=[[0], [1], [0]], b=[1, 0, 0], direction=[-3], nonneg=[], soc=[[0, 1, 2]]
    )
    assert cones.check(k, list(map(F, [5, 3, -4]))) == -5
    for head in [F(-5), F(5) - F(1, 10**30)]:
        with pytest.raises(ValueError, match="Lorentz"):
            cones.check(k, [head, F(3), F(-4)])


@pytest.mark.parametrize("p", cases.PROBES, ids=lambda p: p.name)
def test_build(p):
    r, lower = cases.reference(p)
    assert 0 <= r - lower < F(1, 10**10)
    a, h, w = cones.native(p)
    lift = cones.lift(h, w)
    margin, _ = cones.witness_problem(h, w, lift)
    for obj in (a, cones.support_problem(h, w), margin):
        assert obj.is_dcp()
        obj.get_problem_data("CLARABEL")


def test_resume(tmp_path, monkeypatch):
    # A rejected arm must remain rejected across interruption and replay.
    monkeypatch.setattr(cases, "PROBES", cases.PROBES[:2])
    root = tmp_path / "two"
    seen = []

    def fake(probe):
        seen.append(probe.name)
        if len(seen) == 2:
            raise KeyboardInterrupt
        _, h, w = cones.native(probe)
        failed = dict(status="solver_error", value=None)
        return dict(lift=cones.lift(h, w), direct=failed, support=failed, margin=failed)

    monkeypatch.setattr(run, "execute", fake)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    assert not run.process(root, "resume")
    assert not run.process(root, "verify")
    assert seen == ["gen_min", "gen_interior", "gen_interior"]
