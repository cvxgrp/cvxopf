"""Check immutable duals directly on the physical supports. No solver or recovery."""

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
MODES = ("old", "disk", "stationary", "inventory", "joint")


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
                **{m: dict(eta=r[m]["eta"], lower=r[m]["lower"]) for m in MODES[1:]},
            )
            for r in data["records"]
        ]
        cases.append(dict(row, records=records))
    return dict(
        setup=lab.read(root / "setup.json"),
        summary=lab.digest(root / "summary.json"),
        cases=cases,
    )


def verify_one(block, prior, row):
    """Check the whole dual, including the one-hour inventory and aging faces."""
    assert row["name"] == prior["name"] == block.key
    values = {"old": base.direct(block, prior)}
    (_, _, K), (emitted, physical, L, _), offset, fee = devices.model(block)
    assert K["shape"] == [16, 10] and K["soc"] == [[10, 11, 12], [13, 14, 15]]
    old = list(map(F, prior["eta"]))
    p = block.p - block.gamma
    a = F(float(p))
    S = F(block.unit.apparent_power_rating)
    w = F(block.unit.aging_weight)
    assert offset == 0 and fee == S * abs(a - p)
    assert L.direction == [a, block.q, -1] + [0] * 7
    step = F(1, 2**72)
    # For an exact physical support H, H^2 is rational even when H is not.
    squared = S**2 * (max(F(0), abs(p) - w) ** 2 + block.q**2)
    for mode in MODES[1:]:
        y = list(map(F, row[mode]["eta"]))
        assert set(row[mode]) == {"eta", "lower"}
        lower = base.direct(block, dict(prior, eta=y, lower=row[mode]["lower"]))
        values[mode] = lower
        assert lower <= 0 and lower**2 >= squared
        lam = y[4]
        tail2 = y[12] ** 2 + y[15] ** 2
        assert (lam / step).denominator == 1 and tail2 <= (S * lam) ** 2
        assert lam == 0 or (S * (lam - step)) ** 2 < tail2
        for i in (10, 13):
            x, b, d = y[i : i + 3]
            assert x + b == lam and x * x == b * b + d * d
            if not lam:
                assert x == b == d == 0
        if mode == "disk":
            assert all(y[j] == old[j] for j in (*range(4), *range(5, 10), 12, 15))
        else:
            assert y[5:7] == (old[5:7] if mode == "stationary" else [0, 0])
            s = y[7] - y[8]
            target = a if mode == "joint" else old[7] - old[8]
            assert y[7] + y[8] == w and -w <= s <= w
            # Projection inequality, checked at both endpoints.
            assert all((target - s) * (endpoint - s) <= 0 for endpoint in (-w, w))
        for rows, direction in ((emitted, K["direction"]), (physical, L.direction)):

            def dot(col):
                return sum(t * r.get(col, 0) for t, r in zip(y, rows, strict=True))

            slopes = [F(t) + dot(j) for j, t in enumerate(direction)]
            assert slopes[3] == slopes[5] == 0
            if mode != "disk":
                assert not any(slopes)
            bound = dot(-1) + sum(
                max(t * lo, t * hi)
                for t, (lo, hi) in zip(slopes, L.bounds, strict=True)
            )
            assert lower == -bound - fee
    # Verifies an upper bound on the true error by squaring nonnegative quantities.
    ceiling = -values["joint"]
    assert max(0, ceiling - 2 * fee - S**2 * step) ** 2 <= squared
    return values


def error_upper(block, lower):
    """For H² rational and C=-lower >= H >= 0 use H >= H²/C."""
    S = F(block.unit.apparent_power_rating)
    real = max(0, abs(block.p - block.gamma) - F(block.unit.aging_weight))
    h2 = S * S * (real * real + block.q**2)
    c = -lower
    assert c >= 0 and c * c >= h2
    return (c * c - h2) / (c + h2 / c) if c else F(0)


def verify(book):
    archive, baseline, variants, gens, renewables = run.inputs()
    setup = book["setup"]
    assert setup["prior"] == run.PRIOR and setup["generator"] == "boundary"
    assert setup["renewable"] == "balanced" and setup["recovery"] == list(MODES[1:])
    widths = {(s, m): [] for s in run.SOURCES for m in MODES}
    gains, errors = Counter(), Counter()
    for name, case, other, gen, nd, res in zip(
        fixed.CASES, baseline, variants, gens, renewables, book["cases"], strict=True
    ):
        assert all(c["case"] == name for c in (case, other, gen, nd, res))
        analytical, upper, hours = fixed.frozen(name, archive[name])
        assert analytical == F(case["old"]) and upper == F(case["upper"])
        assert len(hours) == len(res["records"]) == 3
        j = k = n = 0
        total, loss = Counter(), Counter()
        for t, h in enumerate(hours):
            subtotal = dict.fromkeys(widths, h.network + h.endpoint)
            for b, c in zip(h.blocks, h.controls, strict=True):
                old = case["records"][j]
                j += 1
                if b.family == "storage":
                    endpoint = b.gamma * (
                        F(b.unit.terminal_soc) - F(b.unit.initial_soc)
                    )
                    assert h.endpoint == (endpoint if t == 0 else 0)
                    values = verify_one(b, old, res["records"][t])
                    prior = values["old"]
                    for mode, v in values.items():
                        loss[mode] += c - v
                        errors[mode] += error_upper(b, v)
                        gains[mode] += int(v > prior)
                        prior = v
                        for s in run.SOURCES:
                            subtotal[s, mode] += v
                elif b.family == "generators":
                    for s in run.SOURCES:
                        src = (
                            old if s == "reference" else other["arms"][s]["records"][k]
                        )
                        row = gen["records"][s][k]
                        assert src["name"] == b.key == row["name"]
                        y = src["eta"].copy()
                        y[7:9] = row["boundary"]["ab"]
                        v = base.direct(
                            b, dict(src, eta=y, lower=row["boundary"]["lower"])
                        )
                        assert v <= c
                        loss[s] += c - v
                        for m in MODES:
                            subtotal[s, m] += v
                    k += 1
                else:
                    if b.family == "nondispatchable":
                        v = run.renew.verify_one(b, c, old, nd["records"][n])[
                            "balanced"
                        ]
                        n += 1
                    else:
                        assert b.family == "loads"
                        v = base.direct(b, old)
                    assert v <= c
                    loss[b.family] += c - v
                    for tag in subtotal:
                        subtotal[tag] += v
            for tag, value in subtotal.items():
                total[tag] += F((value * 10**10).__floor__(), 10**10)
        assert j == len(case["records"]) and n == len(nd["records"])
        assert set(res["bounds"]) == set(run.SOURCES)
        for (s, m), v in total.items():
            assert k == len(gen["records"][s]) and set(res["bounds"][s]) == set(MODES)
            assert 0 < v == F(res["bounds"][s][m]) <= upper
            if m == "old":
                assert v == F(nd["bounds"][s]["balanced"])
            widening = loss[m] + loss[s] + loss["loads"] + loss["nondispatchable"]
            assert abs(analytical - v - widening) < F(3, 10**10)
            widths[s, m].append(10**6 * (upper - v) / v)
        print(name, "uniform ppm", *(float(widths["uniform", m][-1]) for m in MODES))
        print("shortfalls", {k: float(v) for k, v in loss.items()})
    print(
        "incremental gains",
        gains,
        "storage error upper estimates",
        {k: float(v) for k, v in errors.items()},
    )
    for tag, seq in widths.items():
        print(tag, "median/max ppm", float(median(seq)), float(max(seq)))
    return gains, errors, widths


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export-batch", type=int)
    n = p.parse_args().export_batch
    data = lab.read(BOOK) if n is None else compact(run.folder(n))
    verify(data)
    if n is not None:
        lab.publish(BOOK, data)
