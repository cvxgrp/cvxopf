"""Interpret every insertion from retained evidence only."""

import cvxpy as cp

from experiments.opf_splitting.long_breakpoints.evidence import replay


def test_saved_intervals(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected proposal or solve")

    for obj, key in [
        (cp.Problem, "solve"),
        (replay.run.search, "recover"),
        (replay.run.search.separator, "search"),
        (replay.physical, "witness"),
    ]:
        monkeypatch.setattr(obj, key, forbidden)
    book = replay.lab.read(replay.BOOK)
    rows = replay.verify(book)
    assert len(rows) == 17 and all(x[0] == "verified" for x in rows.values())
    standard = [v for k, v in rows.items() if k.startswith(("daily", "irregular"))]
    assert len(standard) == 10 and all(
        set(v[1]) == {"strict_max"} and not v[2] for v in standard
    )
    assert sum(v[1]["strict_max"] for v in standard) == 403
    trials = {d["name"]: d["result"] for d in book["cases"]}
    for k in ("stress_4_up", "stress_4_down", "stress_24_up"):
        b = k + "_small"
        assert rows[k][1] == dict(strict_max=1, not_max=1)
        assert rows[b][1] == dict(strict_max=1)
        assert rows[k][2][0] > 0.29999 and not rows[b][2]
        assert trials[k]["graph"] == trials[b]["graph"]
        assert trials[k]["proof"] == trials[b]["proof"]
        assert abs(trials[k]["path"][2]["release"]) == 3
