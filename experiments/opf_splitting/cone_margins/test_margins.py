"""No proposal solves: canonical controls and interrupted, partial, failed batches."""

from fractions import Fraction as F
import numpy as np
import pytest

from experiments.opf_splitting.cone_margins import run
from experiments.opf_splitting.device_substitution import fixed, devices


def single(name):
    case = next(c for c in run.lab.read(run.base.BOOK)["cases"] if c["case"] == name)
    _, _, hours = fixed.frozen(name, fixed.archive()[name])
    return case, hours


@pytest.mark.parametrize("name", fixed.CASES)
def test_only_soc_head_changes(name):
    case, hours = single(name)
    # All 102 native device-hours, including the adjusted leaf costs.
    prior = iter(case["records"])
    for h in hours:
        for b in h.blocks:
            r = next(prior)
            if b.family != "generators":
                continue
            model = devices.model(b)[0]
            assert run.transfer.fingerprint(model[2]) == r["graph"]
            old = run.cones.witness_problem(*model)[0].get_problem_data("CLARABEL")[0]
            assert old["dims"].soc == [3, 3] and old["b"][-3] == -1e-7
            mu = run.scaled(b)
            assert mu * (
                1 + max(b.unit.p_min_mw**2, b.unit.p_max_mw**2)
            ) == pytest.approx(1e-7, abs=1e-20)
            for margin in (mu, 0.0):
                new = run.witness(model, margin)[0].get_problem_data("CLARABEL")[0]
                assert str(old["dims"]) == str(new["dims"])
                assert (old["A"] != new["A"]).nnz == 0
                assert np.array_equal(old["c"], new["c"])
                rhs = old["b"].copy()
                rhs[-3] = -margin
                assert np.array_equal(rhs, new["b"])


def test_exact_cone_not_requested_margin():
    K = {"soc": [[0, 1, 2]]}
    y = [F(5), F(3), F(4)]
    assert run.contains(K, y, 0)
    assert not run.contains(K, y, 1e-15)
    assert not run.contains(K, [-F(5), F(3), F(4)], 0)


def test_resume_and_failed_unit(tmp_path, monkeypatch):
    name = "case9_ramp"
    case, hours = single(name)
    known = [r for r in case["records"] if "/generators/" in r["name"]]
    mean = 1e-11
    monkeypatch.setattr(run, "reference", lambda: ({}, {name: (case, hours)}, mean))
    header = dict(
        reference=run.PIN, mean=mean, start="", local="", revision="", orthant=1e-7
    )
    monkeypatch.setattr(run, "identity", lambda *_: header.copy())
    calls = []
    stops = iter([2, 13, 100])
    stop = next(stops)

    def fake(model, margin):
        nonlocal stop
        if len(calls) == stop:
            stop = next(stops)
            raise KeyboardInterrupt
        i = len(calls)
        calls.append(margin)
        if i == 1:
            return dict(solve=dict(status="solver_error"))
        return dict(eta=known[i // 3]["eta"], solve=dict(status="optimal"))

    monkeypatch.setattr(run, "propose", fake)
    root = tmp_path / "batch"
    with pytest.raises(KeyboardInterrupt):
        run.batch(root, "run")
    saved = {p: p.read_bytes() for p in root.iterdir()}
    header.update(orthant=1e-6)
    with pytest.raises(ValueError, match="execution settings"):
        run.batch(root, "resume")
    header.update(orthant=1e-7, revision="changed")
    with pytest.raises(KeyboardInterrupt):
        run.batch(root, "resume")
    rows = run.batch(root, "resume")
    assert rows == run.batch(root, "verify") == run.batch(root, "resume")
    assert all(p.read_bytes() == v for p, v in saved.items())
    assert len(calls) == 27
    scores = rows[0]["scores"]
    assert scores["uniform"]["checked"] == 8 and "lower" not in scores["uniform"]
    assert scores["scaled"]["lower"] == scores["zero"]["lower"] == case["lower"]
    with pytest.raises(ValueError, match="identity"):
        run.trial(root / f"{name}-000-scaled.json.gz", dict(margin=0.0), None, False)
