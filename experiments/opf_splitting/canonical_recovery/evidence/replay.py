"""Replay the portable multipliers without recovery or a numerical optimizer."""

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
ARMS = ("canonical", "permuted")


def compact(root):
    run.process(root, "verify")
    summary = lab.read(root / "summary.json")
    cases = []
    for ref in summary["cases"]:
        path = root / (ref["case"] + ".json")
        assert lab.digest(path) == ref["digest"]
        data = lab.read(path)["data"]
        cases.append(
            dict(data["result"], digest=ref["digest"], recovery_ns=data["recovery_ns"])
        )
    return dict(
        setup=lab.read(root / "setup.json"),
        summary=lab.digest(root / "summary.json"),
        cases=cases,
    )


def support_error(b, control, lower):
    """Bound the actual loss, not a difference of independently rounded norms."""
    if b.family in ("loads", "generators"):
        assert lower <= control
        return control - lower
    S = F(b.unit.apparent_power_rating)
    linear = F(0)
    if b.family == "storage":
        real = max(F(0), abs(b.p - b.gamma) - F(b.unit.aging_weight))
        squared = S * S * (real**2 + b.q**2)
    else:
        assert b.family == "nondispatchable"
        p = max(F(0), b.p)
        cap = min(S, F(b.values[0]))
        norm2 = p * p + b.q**2
        if (S * p) ** 2 <= cap**2 * norm2:
            squared = S * S * norm2
        else:
            linear = cap * p
            squared = b.q**2 * (S * S - cap**2)
    # Physical support is linear + sqrt(squared).
    C = -lower - linear
    assert C >= 0 and C * C >= squared
    return (C * C - squared) / (C + squared / C) if C else F(0)


def verify_one(block, control, prior, row):
    """Check original emitted equations, then the full physical affine majorant."""
    assert prior["name"] == row["name"] == block.key and prior["graph"] == row["graph"]
    (_, _, K), (emitted, physical, L, _), offset, fee = devices.model(block)
    assert offset == F(row["offset"]) and fee == F(row["conversion"])
    values = {}
    for mode in ARMS:
        arm = row[mode]
        y = list(map(F, arm["eta"]))
        value = base.direct(
            block, dict(name=block.key, graph=row["graph"], eta=y, lower=arm["lower"])
        )

        def dot(rows, j):
            return sum(m * r.get(j, 0) for m, r in zip(y, rows, strict=True))

        nominal = -dot(emitted, -1)
        charge = dot(physical, -1) + nominal
        for j, (lo, hi) in enumerate(L.bounds):
            assert dot(emitted, j) + F(K["direction"][j]) == 0
            slope = L.direction[j] + dot(physical, j)
            charge += max(lo * slope, hi * slope)
        assert nominal == F(arm["nominal"]) and max(0, charge) == F(arm["transfer"])
        assert value == nominal - max(0, charge) + offset - fee
        values[mode] = value
    assert row["canonical"]["nominal"] == row["permuted"]["nominal"]
    return values, {m: support_error(block, control, v) for m, v in values.items()}


def verify(book):
    archive, basecases, _, gens, nds, batteries = run.inputs()
    assert book["setup"]["prior"] == run.PRIOR and book["setup"]["seed"] == run.SEED
    sources = run.storage.run.SOURCES
    coverage, counts, losses, maxima = Counter(), Counter(), Counter(), Counter()
    widths = {m: [] for m in (*ARMS, *sources, "analytical")}
    for case_no, (name, case, gen, nd, bat, result) in enumerate(
        zip(fixed.CASES, basecases, gens, nds, batteries, book["cases"], strict=True)
    ):
        assert all(c["case"] == name for c in (case, gen, nd, bat, result))
        analytical, upper, hours = fixed.frozen(name, archive[name])
        assert F(result["analytical"]) == analytical and F(result["upper"]) == upper
        assert set(result["bounds"]) == set(ARMS) and set(result["prior"]) == set(
            sources
        )
        totals = Counter()
        j = k = n = 0
        for t, h in enumerate(hours):
            partial = dict.fromkeys((*ARMS, *sources), h.network + h.endpoint)
            for b, control in zip(h.blocks, h.controls, strict=True):
                prior = case["records"][j]
                row = result["records"][j]
                assert row["seed"] == run.SEED + 1000 * case_no + j
                values, errors = verify_one(b, control, prior, row)
                j += 1
                for mode in ARMS:
                    partial[mode] += values[mode]
                    losses[mode, b.family] += errors[mode]
                    maxima[mode, b.family] = max(maxima[mode, b.family], errors[mode])
                coverage[b.family] += 1
                counts["same"] += int(row["canonical"]["eta"] == row["permuted"]["eta"])
                # Compare with the pinned, previously verified device-specific sequence.
                if b.family == "generators":
                    group = {s: gen["records"][s][k] for s in sources}
                    method = "boundary"
                    k += 1
                elif b.family == "nondispatchable":
                    group = dict.fromkeys(sources, nd["records"][n])
                    method = "balanced"
                    n += 1
                elif b.family == "storage":
                    group = dict.fromkeys(sources, bat["records"][t])
                    method = "joint"
                else:
                    group = dict.fromkeys(sources, prior)
                    method = None
                for s, ref in group.items():
                    assert ref["name"] == b.key
                    v = F((ref if method is None else ref[method])["lower"])
                    partial[s] += v
                    gain = values["canonical"] - v
                    counts[
                        s, "gain" if gain > 0 else "tie" if not gain else "loss"
                    ] += 1
            for m, v in partial.items():
                totals[m] += F((v * 10**10).__floor__(), 10**10)

        # Verify coverage before reporting any result.
        assert (
            j
            == len(case["records"])
            == len(result["records"])
            == len(result["recovery_ns"])
        )
        assert n == len(nd["records"]) and len(bat["records"]) == len(hours)
        for s in sources:
            assert k == len(gen["records"][s])
            assert totals[s] == F(bat["bounds"][s]["joint"]) == F(result["prior"][s])
        for m in ARMS:
            assert totals[m] == F(result["bounds"][m])
        totals["analytical"] = analytical
        for m, v in totals.items():
            assert 0 < v <= upper
            widths[m].append(10**6 * (upper - v) / v)
        print(
            name,
            "uniform, new, analytical ppm",
            *(float(widths[m][-1]) for m in ("uniform", "canonical", "analytical")),
            "control - new",
            float(analytical - totals["canonical"]),
        )
    print("coverage", coverage, "comparisons", counts)
    for f in coverage:
        print(
            f,
            "sum / max error bounds",
            float(losses["canonical", f]),
            float(maxima["canonical", f]),
        )
    for m, seq in widths.items():
        print(m, "median/max ppm", float(median(seq)), float(max(seq)))
    return coverage, counts, losses, widths


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export-batch", type=int)
    n = p.parse_args().export_batch
    data = lab.read(BOOK) if n is None else compact(run.folder(n))
    verify(data)
    if n is not None:
        lab.publish(BOOK, data)
