"""Verify breakpoint evidence without fitting, and rerun one ambiguous example."""

from copy import deepcopy
from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.breakpoint_recovery import run
from experiments.opf_splitting.breakpoint_recovery.evidence import replay
from experiments.opf_splitting.inventory_changes import faces


def forbidden(*args, **kwargs):
    raise AssertionError("unexpected solve or proposal")


def test_saved_proofs(monkeypatch):
    for target, method in (
        (cp.Problem, "solve"),
        (run.adaptive, "recover"),
        (run.adaptive.canonical, "recover"),
        (run.baseline, "record"),
        (faces, "proposals"),
    ):
        monkeypatch.setattr(target, method, forbidden)
    book = run.lab.read(replay.BOOK)
    work, old, gaps = replay.verify(book)
    assert work["exact_match"] == len(gaps) == 18
    assert max(gaps) < F(4, 10**28)
    assert (work["cuts"], work["probes"], work["spans"]) == (28, 104, 74)
    assert work["local_calls"] < old["local_calls"]
    for d in book["cases"]:
        r = d["result"]
        states = r["original"]["trace"]
        gains = [
            k for k, v in states[0]["probes"].items() if F(v) > F(states[0]["lower"])
        ]
        if r["name"] in ("IU", "IL", "UI", "LI"):
            assert len(gains) == len(states) == 2
        elif r["name"] in ("weak", "II"):
            assert not gains and len(states) == 1


def test_two_cuts_both_layouts(monkeypatch):
    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    monkeypatch.setattr(faces, "proposals", forbidden)
    a = run.cases.build("UL", {})
    i = run.cases.NAMES.index(a.name)
    new, _ = run.calculate(a, i)
    expected = run.lab.read(replay.BOOK)["cases"][i]["result"]
    assert new == expected
    assert run.audit.check(a, new, run.reference()[i]["result"], i) == "UL"


@pytest.mark.parametrize(
    "key",
    [
        "wrong winner",
        "omission",
        "sign",
        "extra cut",
        "price",
        "witness",
        "seed",
        "step",
        "counts",
    ],
)
def test_invalid(key):
    a = run.cases.build("IU", {})
    i = run.cases.NAMES.index(a.name)
    row = deepcopy(run.lab.read(replay.BOOK)["cases"][i]["result"])
    arm = row["original"]
    first, last = arm["trace"]
    if key == "wrong winner":
        first["selected"] = "1U"
    elif key == "omission":
        del first["probes"]["1L"]
    elif key == "sign":
        first["probes"]["1U"] = first["probes"]["1L"]
    elif key == "extra cut":
        last["selected"] = "1U"
    elif key == "price":
        last["g"][1] = "0"
    elif key == "witness":
        arm["full"]["point"]["energy"][2] = "7"
    elif key == "seed":
        row["seed"] += 1
    elif key == "step":
        first["probes"]["2U"] = str(F(first["probes"]["2U"]) + F(1, 10**22))
    else:
        arm["work"]["spans"] += 1
    row["permuted"] = deepcopy(arm)
    with pytest.raises(AssertionError):
        run.audit.check(a, row, run.reference()[i]["result"], i)


def test_physical_probe_scores():
    """Reconstruct the quantized disk price in closed form, without conic rows."""
    from math import isqrt

    from experiments.opf_splitting.inventory_changes import run as previous

    def score(a, g):
        dev = a.ideal
        L = g[-1] * F(dev.terminal_soc) - g[0] * F(dev.initial_soc)
        L -= F(dev.capacity) * sum(max(0, y - x) for x, y in zip(g, g[1:]))
        step = F(1, 2**72)
        for p, q, t in zip(a.p, a.q, g, strict=True):
            r = max(0, abs(F(p) - t) - F(dev.aging_weight))
            u = (r * r + F(q) ** 2) / 4
            rating2 = F(dev.apparent_power_rating) ** 2
            j = isqrt(u // (rating2 * step**2))
            L -= min(rating2 * z + u / z for z in (j * step, (j + 1) * step) if z)
        return L

    gains = []
    ties = []
    book = run.lab.read(replay.BOOK)
    for a, entry in zip(previous.inputs(), book["cases"], strict=True):
        for state in entry["result"]["original"]["trace"]:
            g = list(map(F, state["g"]))
            value = score(a, g)
            assert value == F(state["lower"])
            delta = {}
            for key, v in state["probes"].items():
                boundary = int(key[0])
                h = F(1 if key.endswith("U") else -1, 2**40)
                # A three-hour uncut boundary ties one adjacent pair.
                # Include the third hour iff its price is tied to that pair.
                trial = [
                    z if z != g[boundary] else z + (-h if i < boundary else h)
                    for i, z in enumerate(g)
                ]
                assert score(a, trial) == F(v)
                delta[key] = F(v) - value
                gains.append(delta[key])
            if (
                delta
                and max(delta.values()) > 0
                and list(delta.values()).count(max(delta.values())) > 1
            ):
                ties.append(a.name)
                assert state["selected"][0] == "1"
    assert ties == ["UU", "UL", "LU", "LL"]
    assert len(gains) == 104 and sum(v > 0 for v in gains) == 44
