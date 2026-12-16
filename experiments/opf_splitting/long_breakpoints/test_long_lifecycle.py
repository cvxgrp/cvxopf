"""Short paired search and two interruptions of the actual receipt path."""

from copy import deepcopy

import pytest

from experiments.opf_splitting.long_breakpoints import run


def test_stopped(tmp_path, monkeypatch):
    root = tmp_path / "serial"
    pair = list(run.cases.inputs())[1:3]
    monkeypatch.setattr(run.cases, "inputs", lambda: iter(pair))
    real = run.calculate
    calls = []

    def task(a, *args):
        calls.append(a.name)
        if len(calls) in (2, 3):
            raise KeyboardInterrupt
        return real(a, *args)

    monkeypatch.setattr(run, "calculate", task)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    path = root / "stress_4_up.json"
    digest = run.lab.digest(path)
    with monkeypatch.context() as ctx:
        ctx.setattr(run.cases, "SEED", 124)
        with pytest.raises(ValueError, match="changed execution"):
            run.process(root, "resume")
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "resume")
    assert not (root / "summary.json").exists()
    run.process(root, "resume")
    run.process(root, "resume")
    run.process(root, "verify")
    assert calls == ["stress_4_up"] + ["stress_4_up_small"] * 3
    assert run.lab.digest(path) == digest
    a, b = [
        run.lab.read(root / (spec[0].name + ".json"))["data"]["result"] for spec in pair
    ]
    assert a["proof"] == b["proof"]
    assert a["work"]["releases"] == 1 and b["work"]["releases"] == 0
    _, gap, margin = run.check(pair[0], run.cases.SEED, a)
    assert gap < run.physical.GAP and min(margin) > 0.29
    for key in ("release", "price", "primal", "dual", "probe"):
        bad = deepcopy(a)
        if key == "release":
            bad["path"][2]["release"] = 1
        elif key == "price":
            bad["path"][-1]["prices"][0] = "3"
        elif key == "primal":
            bad["proof"]["point"]["energy"][3] = "8"
        elif key == "dual":
            bad["proof"]["eta"][1] = "0"
        else:
            bad["path"][0]["insert"] = 1
        bad["permuted"] = None
        with pytest.raises(AssertionError):
            run.check((*pair[0][:2], False), run.cases.SEED, bad)
