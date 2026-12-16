"""Guard continuation preserves stopped evidence and attempts only fresh arms."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from experiments.opf_splitting.networks import remaining as r


def test_finish(monkeypatch):
    attempts = []
    config = dict(limit=1000)
    monkeypatch.setattr(r, "setup", lambda: config)
    monkeypatch.setattr(r, "CASES", ["sample"])

    def evaluate(case, method, limit):
        attempts.append(method)
        return dict(
            case=case,
            method=method,
            outcome="budget",
            calls=limit,
            best=None,
            physical=None,
            handoff=None,
            wall_seconds=1.0,
        )

    monkeypatch.setattr(r, "evaluate", evaluate)
    root = r.ROOT / "results"
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root) as folder:
        p = Path(folder)
        (p / "setup.json").write_text(json.dumps(config))
        previous = p / "sample_broyden.json"
        previous.write_text(
            json.dumps(
                dict(
                    case="sample",
                    method="broyden",
                    outcome="stopped",
                    exception="ValueError: Invalid penalty or non-Hermitian target",
                )
            )
        )
        before = previous.read_bytes()
        r.finish(p)
        r.finish(p)
        assert attempts == ["hybrid40"] and previous.read_bytes() == before
        previous.write_text("{}")
        with pytest.raises(ValueError, match="pre-stop"):
            r.finish(p)
