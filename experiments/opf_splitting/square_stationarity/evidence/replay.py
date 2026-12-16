"""Verify physical bounds without computing the correction or running a solver."""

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
MODES = ("minimal", "boundary")


def compact(root):
    run.process(root, "verify")
    cases = []
    for receipt in lab.read(root / "summary.json")["cases"]:
        path = root / (receipt["case"] + ".json")
        assert lab.digest(path) == receipt["digest"]
        data = lab.read(path)["data"]
        records = {
            s: [
                dict(
                    name=r["name"],
                    **{m: {"ab": r[m]["ab"], "lower": r[m]["lower"]} for m in MODES},
                )
                for r in seq
            ]
            for s, seq in data["records"].items()
        }
        cases.append(dict(receipt, records=records))
    return dict(
        setup=lab.read(root / "setup.json"),
        summary=lab.digest(root / "summary.json"),
        cases=cases,
    )


def verify_one(b, c, prior, row):
    """Require the saved values, not a fresh projection or recalculated charge."""
    assert b.key == prior["name"] == row["name"]
    before = base.direct(b, prior)
    (_, _, K), (emitted, physical, L, _), _, _ = devices.model(b)
    ((i, j, k),) = K["soc"]
    a, beta, d = (F(prior["eta"][index]) for index in (i, j, k))
    values = {"old": before}
    for m in MODES:
        candidate = prior["eta"].copy()
        x, y = map(F, row[m]["ab"])
        candidate[i], candidate[j] = str(x), str(y)
        assert x + y > 0 and x >= 0
        if m == "boundary":
            assert x * x == y * y + d * d
        else:
            assert x - y >= a - beta and (x - y == a - beta or x * x == y * y + d * d)
        assert len(L.bounds) == 6 and physical[i][5] == physical[j][5] == 1
        for rows, w in ((emitted, K["direction"]), (physical, L.direction)):
            assert (
                w[5]
                + sum(F(t) * r.get(5, 0) for t, r in zip(candidate, rows, strict=True))
                == 0
            )
        values[m] = base.direct(b, dict(prior, eta=candidate, lower=row[m]["lower"]))
    assert max(values.values()) <= c and values["boundary"] >= values["minimal"]
    return values


def verify(book):
    original, baseline, variants = run.inputs()
    assert book["setup"]["prior"] == [run.margins.run.PIN, run.PIN]
    widths = {(s, m): [] for s in run.SOURCES for m in ("old", *MODES)}
    counts = Counter()
    losses = Counter()
    for name, case, arms, result in zip(
        fixed.CASES, baseline, variants, book["cases"], strict=True
    ):
        assert name == case["case"] == arms["case"] == result["case"]
        analytical, upper, hours = fixed.frozen(name, original[name])
        assert upper == F(case["upper"]) and analytical == F(case["old"])
        totals = Counter()
        fixed_loss = Counter()
        gen_loss = Counter()
        j = k = 0
        for h in hours:
            partial = dict.fromkeys(widths, h.network + h.endpoint)
            for b, c in zip(h.blocks, h.controls, strict=True):
                old = case["records"][j]
                j += 1
                if b.family != "generators":
                    lower = base.direct(b, old)
                    assert lower <= c
                    fixed_loss[b.family] += c - lower
                    for tag in partial:
                        partial[tag] += lower
                    continue
                for s in run.SOURCES:
                    src = old if s == "reference" else arms["arms"][s]["records"][k]
                    row = result["records"][s][k]
                    values = verify_one(b, c, src, row)
                    for m, v in values.items():
                        tag = (s, m)
                        partial[tag] += v
                        gen_loss[tag] += c - v
                        counts[tag] += int(v > values["old"])
                k += 1
            for tag, v in partial.items():
                totals[tag] += F((v * 10**10).__floor__(), 10**10)
        assert j == len(case["records"])
        for (s, m), v in totals.items():
            assert k == len(result["records"][s])
            src = case if s == "reference" else arms["arms"][s]
            if m == "old":
                assert v == F(src["lower"])
            assert 0 < v == F(result["bounds"][s][m]) <= analytical <= upper
            assert abs(analytical - v - fixed_loss.total() - gen_loss[s, m]) < F(
                len(hours), 10**10
            )
            widths[s, m].append(10**6 * (upper - v) / v)
        losses.update(gen_loss)
        print(
            name,
            "uniform ppm (previous, minimal, boundary)",
            *(
                fixed.original.digits(widths["uniform", m][-1], 6)
                for m in ("old", *MODES)
            ),
        )
        print(
            "width by source, uniform boundary",
            {
                k: float(v)
                for k, v in dict(
                    fixed_loss,
                    analytical=upper - analytical,
                    generators=gen_loss["uniform", "boundary"],
                ).items()
            },
        )
    for tag, v in widths.items():
        print(
            tag,
            "median/max ppm",
            float(median(v)),
            float(max(v)),
            "better",
            counts[tag],
            "shortfall",
            float(losses[tag]),
        )
    return counts, widths


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export-batch", type=int)
    n = p.parse_args().export_batch
    data = lab.read(BOOK) if n is None else compact(run.folder(n))
    verify(data)
    if n is not None:
        lab.publish(BOOK, data)
