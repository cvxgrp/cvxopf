"""Keep the reference out of breakpoint proposals. Resume only verified cases."""

from dataclasses import replace

import cvxpy as cp
import pytest

from experiments.opf_splitting.breakpoint_recovery import run
from experiments.opf_splitting.inventory_changes import faces


def test_search_control(monkeypatch):
    def forbidden(*args):
        raise AssertionError("no solver, enumeration or reference during proposal")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    monkeypatch.setattr(faces, "proposals", forbidden)
    monkeypatch.setattr(run, "reference", forbidden)
    # Even a misleading fixture label cannot direct the graph-only search.
    a = replace(run.cases.build("IU", {}), name="LL")
    y, trace, work = run.adaptive.recover(run.cases.graph(a))
    assert work["spans"] == 3 and work["probes"] == 6
    assert trace[0]["probes"][18] > trace[0]["probes"][17] > trace[0]["lower"]
    assert trace[0]["selected"] == 18 and trace[1]["selected"] is None
    assert y[1] == y[2] < y[3]


def test_repeated_stop(tmp_path, monkeypatch):
    inputs = run.baseline.inputs()[:2]
    refs = [
        dict(
            result=dict(
                name=a.name,
                original=dict(
                    trace=[dict(selected=None)],
                    work=dict(spans=1),
                    full=dict(lower="0", upper="0"),
                ),
            )
        )
        for a in inputs
    ]
    monkeypatch.setattr(run.baseline, "inputs", lambda: inputs)
    monkeypatch.setattr(run, "reference", lambda: refs)
    meta = dict(start="", revision="", local="", sources="v1")
    monkeypatch.setattr(run, "metadata", meta.copy)
    calls = []

    def fake(a, i):
        calls.append(a.name)
        if len(calls) in (2, 3):
            raise KeyboardInterrupt
        return refs[i]["result"], {"original": 1, "permuted": 2}

    def check(a, row, ref, i):
        assert row == ref
        return a.name

    monkeypatch.setattr(run, "calculate", fake)
    monkeypatch.setattr(run.audit, "check", check)
    path = tmp_path / "batch"
    with pytest.raises(KeyboardInterrupt):
        run.process(path, "run")
    digest = run.lab.digest(path / "II.json")
    meta.update(sources="v2")
    with pytest.raises(ValueError, match="different source"):
        run.process(path, "resume")
    meta.update(sources="v1")
    with pytest.raises(KeyboardInterrupt):
        run.process(path, "resume")
    assert not (path / "summary.json").exists()
    run.process(path, "resume")
    run.process(path, "resume")
    run.process(path, "verify")
    assert run.lab.digest(path / "II.json") == digest
    assert calls == ["II", "IU", "IU", "IU"]
