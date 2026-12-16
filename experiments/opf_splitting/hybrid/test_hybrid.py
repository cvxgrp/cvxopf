"""Non-solving checks of transfer, stopping and arm-level persistence."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pytest

from experiments.opf_splitting.hybrid import run as runner
from experiments.opf_splitting.hybrid.method import run
from experiments.opf_splitting.hybrid.report import check_transition


class Scripted:
    """Deterministic oracle with an improvement, a rejected trial, then ties."""

    project = staticmethod(lambda h: h)

    def __init__(self, limit=90, accept=None):
        self.start = np.array([[[2, 1j], [-1j, 2]]])
        self.limit, self.accept = limit, accept
        self.calls, self.best, self.points, self.trace = 0, None, [], []

    def prox(self, z, rho):
        self.calls += 1
        self.points.append(z.copy())
        return z + {1: 2, 3: 3}.get(self.calls, 1) * rho * np.eye(2)

    def record(self, w, r, **kw):
        gap = {1: 2, 3: 3}.get(self.calls, 1)
        if self.best is None or gap < self.best["gap"]:
            self.best = dict(call=self.calls, gap=gap)
        self.trace.append(kw)
        return self.calls == self.accept


@pytest.mark.parametrize(
    "name,k,rule",
    [
        ("restart40", 42, "anderson"),
        ("hybrid40", 42, "broyden"),
        ("hybrid80", 82, "broyden"),
    ],
)
def test_one_handoff_keeps_best_input_and_budget(name, k, rule):
    oracle = Scripted()
    handoff = run(oracle, name)
    assert (handoff["after"], handoff["source"]) == (k, 2)
    np.testing.assert_array_equal(oracle.points[k], oracle.points[1])
    assert oracle.trace[k]["accelerator"] == rule
    if rule == "broyden":
        assert oracle.trace[k]["broyden_memory"] == 0
    assert oracle.calls == oracle.limit
    assert oracle.trace[2]["rejected"]


@pytest.mark.parametrize("limit,accept", [(42, None), (90, 42), (90, 5)])
def test_no_switch_if_done(limit, accept):
    oracle = Scripted(limit, accept)
    assert run(oracle, "hybrid40") is None
    assert oracle.calls == (accept or limit)


def test_audit_checks_restored_matrix_and_source():
    def sample(name):
        oracle = Scripted(limit=47)
        transfer = run(oracle, name)
        return dict(
            method=name,
            handoff=transfer,
            trace=[
                dict(call=k, gap={1: 2, 3: 3}.get(k, 1), cost=1, diagnostics=d)
                for k, d in enumerate(oracle.trace, 1)
            ],
        )

    ref, trial = sample("anderson"), sample("hybrid40")
    assert check_transition(trial, ref)["switch_after"] == 42
    trial["handoff"]["source"] = 42
    with pytest.raises(ValueError, match="stall decision"):
        check_transition(trial, ref)
    trial["handoff"]["source"] = 2
    trial["handoff"]["z_real"][0][0][0] += 1.0
    with pytest.raises(ValueError, match="complete best Z"):
        check_transition(trial, ref)


def test_completed_arms_reused_and_incomplete_not_retried(monkeypatch):
    attempts = []
    monkeypatch.setattr(runner, "CASES", ("base",))
    monkeypatch.setattr(runner, "ARMS", {"anderson": (), "hybrid40": ()})
    monkeypatch.setattr(runner, "setup", lambda: dict(inputs={"base": "input"}))

    def fake(case, arm):
        attempts.append(arm)
        if arm == "hybrid40":
            raise KeyboardInterrupt
        return dict(
            case=case,
            method=arm,
            outcome="budget",
            calls=1000,
            seed=dict(input_sha256="input", start_sha256="seed"),
            wall_seconds=1,
            best=dict(call=12, gap=1.0),
        )

    monkeypatch.setattr(runner, "evaluate", fake)
    root = runner.ROOT / "results"
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root) as folder:
        dest = Path(folder) / "rehearsal"
        with pytest.raises(KeyboardInterrupt):
            runner.execute(dest)
        previous = (dest / "base_anderson.json").read_bytes()
        with pytest.raises(FileExistsError):
            runner.execute(dest, resume=True)
        assert attempts == ["anderson", "hybrid40"]
        assert (dest / "base_anderson.json").read_bytes() == previous
