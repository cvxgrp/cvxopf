"""Rehearse a stopped study without running any numerical optimization."""

from collections import Counter

import pytest

from experiments.opf_splitting.device_substitution import devices, fixed, run


def test_all_control_totals_and_graphs():
    totals = Counter()
    for name, record in fixed.archive().items():
        old, upper, hours = fixed.frozen(name, record)
        assert 0 < old <= upper
        for h in hours:
            for block in h.blocks:
                devices.model(block)
                totals[block.family] += 1
    assert totals == dict(generators=102, storage=24, nondispatchable=48, loads=222)


def test_wrong_leaf_price_rejected(monkeypatch):
    name = "case14_ramp"
    monkeypatch.setitem(fixed.LEAF, name, (0, 0, 0))
    with pytest.raises(ValueError, match="frozen price"):
        fixed.frozen(name, fixed.archive()[name])


def test_stop_resume_inconclusive_and_replay(tmp_path, monkeypatch):
    name = "case9_ramp"
    archive = fixed.archive()
    monkeypatch.setattr(fixed, "CASES", (name,))
    monkeypatch.setattr(fixed, "archive", lambda: archive)
    header = dict(
        inputs=fixed.PINS, start="initial", revision="abc", local="", margin=1e-7
    )
    monkeypatch.setattr(run, "identity", lambda: header.copy())
    calls = []

    def stub(a, model):
        if len(calls) in (2, 5, 28):
            calls.append("interrupt")
            raise KeyboardInterrupt
        if a.name in calls:
            pytest.fail("repeated completed proposal")
        calls.append(a.name)
        return dict(
            name=a.name,
            graph=run.transfer.fingerprint(model[2]),
            solve={"status": "solver_error"},
        )

    monkeypatch.setattr(run.previous, "propose", stub)
    root = tmp_path / "sandbox"
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    saved = {p: p.read_bytes() for p in root.iterdir()}
    header.update(margin=1e-5)
    with pytest.raises(ValueError, match="changed inputs"):
        run.process(root, "resume")
    header.update(margin=1e-7, revision="def")
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "resume")
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "resume")
    summary = run.process(root, "resume")
    (row,) = summary["rows"]
    assert row["total"] == 27 and row["checked"] == 0
    assert "lower" not in row and not row["complete"]
    assert all(path.read_bytes() == value for path, value in saved.items())
    assert run.process(root, "verify") == run.process(root, "resume") == summary
    assert len(calls) == 30
