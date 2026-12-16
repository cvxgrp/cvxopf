"""Budget and lifecycle rehearsals without any OPF solves."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pytest
from experiments.opf_splitting.early import report, run


def test_early_joint_success_does_not_displace_best():
    o = object.__new__(run.FixedBudget)
    o.trace = []
    o.best = o.physical = None
    o.limit = 3
    o.audit = lambda w, r: dict(ac_feasible=True, exact_products=True)
    for o.calls, gap in enumerate([1e-5, 3e-8, 4e-8], 1):
        o.pending = {"call": o.calls}
        assert not o.record(np.array([gap]), np.zeros(1))
        assert not o.passed
    assert o.first_pass == 2 and o.best["call"] == 2 and len(o.trace) == 3


def test_resume(monkeypatch):
    cases = list(run.order())
    assert len(set(cases)) == len(cases) == 40
    config = run.manifest()
    config["threads"] = {"test": "1"}
    monkeypatch.setattr(run, "manifest", lambda: config)
    seen = []

    def fake(name, arm):
        seen.append((name, arm))
        return dict(
            case=name,
            arm=arm,
            input=config["inputs"][name],
            outcome="split_failure",
            total_s=0.1,
        )

    monkeypatch.setattr(run, "evaluate", fake)
    with TemporaryDirectory(dir=run.ROOT / "results") as folder:
        path = Path(folder) / "test"
        monkeypatch.setattr(run, "order", lambda: cases[:3])
        run.execute(path)
        monkeypatch.setattr(run, "order", lambda: cases)
        run.execute(path, True)
        run.execute(path, True)
        assert seen == cases
        (path / "arm.started").touch()
        with pytest.raises(ValueError, match="interrupted"):
            run.execute(path, True)


def test_early_replay(monkeypatch):
    path = run.ROOT / "results/early_001"
    if not path.exists():
        pytest.skip("Local early_001 records absent")
    monkeypatch.setattr(
        run.cp.Problem, "solve", lambda *a, **kw: pytest.fail("Unexpected solve")
    )
    rows = report.report(path)
    assert len(rows) == 40
    assert [
        sum(r["arm"] == arm and r["outcome"] == "passed" for r in rows)
        for arm in ("ipopt", *run.BUDGETS)
    ] == [8, 4, 6, 7, 7]
    for r in rows:
        if r["outcome"] != "passed":
            assert "cost" not in r and "delta_pct" not in r
    assert len([r for r in rows if r.get("unavoidable_mva")]) == 3
    row = json.loads((path / "case30_ramp_20.json").read_text())
    assert report.selected(row)["call"] == 19
    row["best"]["call"] = 20
    with pytest.raises(ValueError, match="selection"):
        report.selected(row)
