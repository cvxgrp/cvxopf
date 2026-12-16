"""No optimizer calls: analytic identity, model structure and publication."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import cvxpy as cp
import numpy as np
import pytest
from cvxopf import build_opf_multistep

from experiments.opf_splitting.correction import report, run
from experiments.opf_splitting.correction.method import (
    audit,
    local_model,
    tangent,
    voltage,
)


def test_tangent():
    rng = np.random.default_rng(3)
    v, dv = rng.normal(size=(2, 5, 3)) + 1j * rng.normal(size=(2, 5, 3))
    pairs = np.array([[0, 1], [2, 3], [4, 0], [2, 4]])
    terms = tangent(v, cp.Constant(dv.real), cp.Constant(dv.imag), pairs)
    i, j = pairs.T
    exact = (v + dv)[i] * (v + dv)[j].conj()
    residual = dv[i] * dv[j].conj()
    np.testing.assert_allclose(
        terms[0].value, abs(v + dv) ** 2 - abs(dv) ** 2, atol=1e-14, rtol=0
    )
    np.testing.assert_allclose(
        terms[1].value + 1j * terms[2].value, exact - residual, atol=1e-14, rtol=0
    )


@pytest.fixture(scope="module")
def archived():
    if not run.SOURCE.is_dir():
        pytest.skip("Local archived candidates not present")
    return run.inputs()


@pytest.mark.parametrize("name", run.CASES)
def test_model(archived, name):
    origin = archived[0][name]["point"]
    kw = run.fixture(name)
    build = build_opf_multistep(**kw)
    model, dx, dy = local_model(build, origin, origin)
    removed = set(build.prob.constraints) - set(model.prob.constraints)
    assert len(removed) == 1
    assert set(removed.pop().cone_sizes()) == {4}
    assert sum(isinstance(c, cp.SOC) for c in model.prob.constraints) == 4
    assert model.is_convex and model.prob.is_dcp()
    assert dx.shape == dy.shape == voltage(origin).T.shape
    assert audit(build, kw, origin)["passed"] == (
        archived[0][name]["outcome"] == "passed"
    )


def test_resume(archived, monkeypatch):
    monkeypatch.setattr(run, "inputs", lambda: archived)
    monkeypatch.setitem(archived[1], "threads", {"test": "1"})
    seen = []

    def fake(name, source):
        seen.append(name)
        return dict(
            case=name, source=source["archive"], steps=[dict(outcome="solver_failure")]
        )

    monkeypatch.setattr(run, "evaluate", fake)
    with TemporaryDirectory(dir=run.SOURCE.parent) as folder:
        path = Path(folder) / "smoke"
        run.execute(path)
        before = (path / "case9_ramp.json").read_bytes()
        run.execute(path, resume=True)
        assert seen == list(run.CASES)
        assert (path / "case9_ramp.json").read_bytes() == before
        (path / "pending.started").touch()
        with pytest.raises(ValueError, match="interrupted"):
            run.execute(path, resume=True)


def test_replay_and_bad_voltage(archived, monkeypatch):
    path = run.SOURCE.parent / "correction_001"
    if not path.is_dir():
        pytest.skip("Local correction results not present")
    monkeypatch.setattr(
        cp.Problem, "solve", lambda *_a, **_kw: pytest.fail("Unexpected solve")
    )
    rows = report.report(path)
    assert len(rows) == 8 and sum(r["prior_pass"] for r in rows) == 3
    assert all(r["steps"] == 1 and r["outcome"] == "passed" for r in rows)
    assert sum(r["status"] == "AlmostSolved" for r in rows) == 6
    name = "case30_valley"
    record = json.loads((path / f"{name}.json").read_text())
    record["steps"][0]["candidate"]["Vm"][0][1] += 5e-4
    with pytest.raises(ValueError, match="Changed acceptance"):
        report.verify(name, archived[0][name], record)
