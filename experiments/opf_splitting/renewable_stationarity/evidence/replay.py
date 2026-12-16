"""Verify saved disk witnesses and AC intervals; no optimization or recovery."""

import argparse
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
from statistics import median

from ...az_certificate import run as lab
from ...device_substitution import devices, fixed
from ...device_substitution.evidence import replay as base
from .. import run

BOOK = Path(__file__).with_name("witnesses.json")
MODES = ("old", "minimal", "boundary", "balanced")


def compact(root):
    run.process(root, "verify")
    summary = lab.read(root / "summary.json")
    cases = []
    for row in summary["cases"]:
        path = root / (row["case"] + ".json")
        assert lab.digest(path) == row["digest"]
        data = lab.read(path)["data"]
        records = [
            dict(
                name=r["name"],
                **{m: dict(dual=r[m]["dual"], lower=r[m]["lower"]) for m in MODES[1:]},
            )
            for r in data["records"]
        ]
        cases.append(dict(row, records=records))
    return dict(
        setup=lab.read(root / "setup.json"),
        summary=lab.digest(root / "summary.json"),
        cases=cases,
    )


def verify_one(block, control, prior, record):
    """Check the saved five coordinates directly in both affine graphs."""
    assert block.key == prior["name"] == record["name"]
    values = {"old": base.direct(block, prior)}
    (_, _, K), (emitted, physical, L, _), _, _ = devices.model(block)
    assert K["soc"] == [[6, 7, 8], [9, 10, 11]]
    saved = list(map(F, prior["eta"]))
    r2 = F(block.unit.apparent_power_rating) ** 2
    assert saved[4] > 0 and physical[4] == {4: -1, 5: -1, -1: r2}
    for mode in MODES[1:]:
        y = saved.copy()
        y[4], y[6], y[7], y[9], y[10] = map(F, record[mode]["dual"])
        lam = y[4]
        if mode == "balanced":
            step = F(1, 2**72)
            norm2 = y[8] ** 2 + y[11] ** 2
            assert lam >= 0 and (lam / step).denominator == 1
            assert norm2 <= lam**2 * r2 and (lam == 0 or (lam - step) ** 2 * r2 < norm2)
        else:
            assert lam == saved[4]
        for i in (6, 9):
            a, b, d = y[i : i + 3]
            assert a + b == lam and a >= 0 and a * a >= b * b + d * d
            if mode == "minimal":
                v0 = saved[i] - saved[i + 1]
                assert a - b >= v0 and (a - b == v0 or a * a == b * b + d * d)
            else:
                assert a * a == b * b + d * d
                if lam == 0:
                    assert a == b == d == 0
        for rows, w in ((emitted, K["direction"]), (physical, L.direction)):
            for col, weight in enumerate(w):
                slope = F(weight) + sum(
                    t * r.get(col, 0) for t, r in zip(y, rows, strict=True)
                )
                if col in (4, 5):
                    assert slope == 0
                else:
                    assert slope == F(weight) + sum(
                        t * r.get(col, 0) for t, r in zip(saved, rows, strict=True)
                    )
        values[mode] = base.direct(
            block, dict(prior, eta=y, lower=record[mode]["lower"])
        )
    assert max(values.values()) <= control
    return values


def verify(book):
    archive, previous, alternatives, generators = run.inputs()
    assert (
        book["setup"]["prior"] == run.PRIOR and book["setup"]["generator"] == "boundary"
    )
    arms = {(s, m): [] for s in run.gen.SOURCES for m in MODES}
    counts = Counter()
    losses = Counter()
    availability, balancing_gain = Counter(), Counter()
    for name, case, other, gen, result in zip(
        fixed.CASES, previous, alternatives, generators, book["cases"], strict=True
    ):
        assert name == case["case"] == other["case"] == gen["case"] == result["case"]
        analytical, upper, hours = fixed.frozen(name, archive[name])
        assert analytical == F(case["old"]) and upper == F(case["upper"])
        j = k = n = 0
        totals, short = Counter(), Counter()
        for h in hours:
            partial = dict.fromkeys(arms, h.network + h.endpoint)
            for b, c in zip(h.blocks, h.controls, strict=True):
                old = case["records"][j]
                j += 1
                if b.family == "generators":
                    for s in run.gen.SOURCES:
                        prior = (
                            old if s == "reference" else other["arms"][s]["records"][k]
                        )
                        row = gen["records"][s][k]
                        assert b.key == prior["name"] == row["name"]
                        y = prior["eta"].copy()
                        y[7:9] = row["boundary"]["ab"]
                        v = base.direct(
                            b, dict(prior, eta=y, lower=row["boundary"]["lower"])
                        )
                        assert v <= c
                        short[s] += c - v
                        for mode in MODES:
                            partial[s, mode] += v
                    k += 1
                elif b.family == "nondispatchable":
                    values = verify_one(b, c, old, result["records"][n])
                    n += 1
                    # Descriptive only: group by the input cap, not the dispatch.
                    (cap,) = b.values
                    rating = b.unit.apparent_power_rating
                    assert 0 <= cap <= rating
                    group = (
                        "zero" if not cap else "full" if cap == rating else "partial"
                    )
                    availability[group] += 1
                    balancing_gain[group] += values["balanced"] - values["boundary"]
                    for m, v in values.items():
                        short[m] += c - v
                        counts[
                            m,
                            "gain"
                            if v > values["old"]
                            else "loss"
                            if v < values["old"]
                            else "tie",
                        ] += 1
                        for s in run.gen.SOURCES:
                            partial[s, m] += v
                else:
                    v = base.direct(b, old)
                    assert v <= c
                    short[b.family] += c - v
                    for tag in partial:
                        partial[tag] += v
            for tag, v in partial.items():
                totals[tag] += F((v * 10**10).__floor__(), 10**10)
        assert j == len(case["records"]) and n == len(result["records"]) == 6
        assert set(result["bounds"]) == set(run.gen.SOURCES)
        for (s, m), v in totals.items():
            assert k == len(gen["records"][s]) and set(result["bounds"][s]) == set(
                MODES
            )
            assert 0 < v == F(result["bounds"][s][m]) <= analytical <= upper
            if m == "old":
                assert v == F(gen["bounds"][s]["boundary"])
            gap = short[s] + short[m] + short["storage"] + short["loads"]
            assert abs(analytical - v - gap) < F(len(hours), 10**10)
            arms[s, m].append(10**6 * (upper - v) / v)
        losses.update(short)
        print(name, "uniform ppm", *(float(arms["uniform", m][-1]) for m in MODES))
        print(
            "shortfalls",
            {
                k: float(v)
                for k, v in dict(short, analytical=upper - analytical).items()
            },
        )
    print(counts, "total losses", {k: float(v) for k, v in losses.items()})
    for group, n in availability.items():
        print(
            "balancing gain by P availability", group, n, float(balancing_gain[group])
        )
    for tag, widths in arms.items():
        print(tag, "median/max ppm", float(median(widths)), float(max(widths)))
    return counts, arms


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export-batch", type=int)
    n = p.parse_args().export_batch
    data = lab.read(BOOK) if n is None else compact(run.folder(n))
    verify(data)
    if n is not None:
        lab.publish(BOOK, data)
