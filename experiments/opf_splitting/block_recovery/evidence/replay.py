"""Verify joint multipliers in original coordinates without decomposition or recovery."""

import argparse
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
from statistics import median

from ...az_certificate import run as lab
from ...device_substitution import fixed
from ...device_transfer import transfer
from .. import combined, run

BOOK = Path(__file__).with_name("witnesses.json")


def compact(root):
    run.process(root, "verify")
    summary = lab.read(root / "summary.json")
    cases = []
    for ref in summary["cases"]:
        path = root / (ref["case"] + ".json")
        assert lab.digest(path) == ref["digest"]
        cases.append(lab.read(path)["data"])
    return dict(
        setup=lab.read(root / "setup.json"),
        summary=lab.digest(root / "summary.json"),
        cases=cases,
    )


def receipts(book):
    """Reconstruct even the ignored batch identities from the portable file."""
    head = book["setup"]
    assert head["prior"] == [*run.single.PRIOR, run.PIN] and head["seed"] == run.SEED
    setup = transfer.fingerprint(head)
    refs = []
    for d in book["cases"]:
        assert d["setup"] == setup
        digest = transfer.fingerprint(dict(data=d, digest=transfer.fingerprint(d)))
        refs.append(dict(case=d["result"]["case"], digest=digest))
    assert book["summary"] == transfer.fingerprint(dict(setup=setup, cases=refs))


def direct(K, y):
    """Explicit sparse transpose product and dual cone checks over rationals."""
    assert len(y) == K["shape"][0] and all(y[i] >= 0 for i in K["nonneg"])
    for i, *tail in K["soc"]:
        assert y[i] >= 0 and y[i] ** 2 >= sum(y[j] ** 2 for j in tail)
    residual = list(map(F, K["direction"]))
    for i, v in enumerate(y):
        for k in range(K["ptr"][i], K["ptr"][i + 1]):
            residual[K["cols"][k]] += F(K["data"][k]) * v
    assert not any(residual)
    return -sum(F(b) * v for b, v in zip(K["b"], y, strict=True))


def physical(part, y, ref):
    assert ref["graph"] == transfer.fingerprint(part.graph)
    assert ref["name"] == part.block.key and F(ref["offset"]) == part.offset
    assert F(ref["conversion"]) == part.fee
    nominal = direct(part.graph, y)
    _, rows, lift, _ = part.mapping

    def dot(j):
        return sum(a.get(j, 0) * v for a, v in zip(rows, y, strict=True))

    # Support majorant on the original representative box. Retain a
    # favorable coefficient shift only up to the nominal dual limit.
    upper = dot(-1)
    for j, ((lo, hi), price) in enumerate(
        zip(lift.bounds, lift.direction, strict=True)
    ):
        slope = price + dot(j)
        upper += max(lo * slope, hi * slope)
    return nominal, min(nominal, -upper) + part.offset - part.fee


def verify_case(i, result, case, original):
    name = fixed.CASES[i]
    assert name == case["case"] == result["case"]
    analytical, upper, hours = fixed.frozen(name, original)
    assert result["seed"] == run.SEED + i
    assert F(result["analytical"]) == analytical and F(result["upper"]) == upper
    K, parts = combined.build(hours)
    assert result["graph"] == transfer.fingerprint(K)
    assert result["shape"] == K["shape"] and result["nnz"] == len(K["data"])
    assert len(parts) == result["devices"] == len(case["records"])
    assert set(result["arms"]) == set(run.ARMS)
    stats = Counter()
    for mode, a in result["arms"].items():
        y = list(map(F, a["eta"]))
        joint = direct(K, y)
        local = lower = F(0)
        j = 0
        for h in hours:
            subtotal = h.network + h.endpoint
            for b, control in zip(h.blocks, h.controls, strict=True):
                part = parts[j]
                assert b is part.block
                ref = case["records"][j]
                eta = [y[k] for k in part.rows]
                canonical, amount = physical(part, eta, ref)
                error = run.prior.support_error(b, control, amount)
                local += canonical
                subtotal += amount
                stats[mode, "loss"] += error
                stats[mode, "eta"] += int(
                    list(map(str, eta)) == ref["canonical"]["eta"]
                )
                stats[mode, "equal"] += int(amount == F(ref["canonical"]["lower"]))
                stats[mode, "charges"] += int(
                    amount < canonical + part.offset - part.fee
                )
                j += 1
            lower += F((subtotal * fixed.GRID).__floor__(), fixed.GRID)
        assert joint == local == F(a["nominal"]) and j == len(parts)
        assert 0 < lower == F(a["lower"]) <= upper
        stats[mode, "delta"] = lower - F(case["bounds"]["canonical"])
        stats[mode, "ppm"] = 10**6 * (upper - lower) / lower
    return stats


def verify(book):
    archive, prior = run.inputs()
    receipts(book)
    counts = Counter()
    widths = []
    for i, (name, case, d) in enumerate(
        zip(fixed.CASES, prior, book["cases"], strict=True)
    ):
        result = d["result"]
        stats = verify_case(i, result, case, archive[name])
        counts.update(stats)
        widths.append(stats["canonical", "ppm"])
        print(
            name,
            "ppm",
            float(widths[-1]),
            "deltas",
            [float(stats[m, "delta"]) for m in run.ARMS],
        )
    print("median/max ppm", float(median(widths)), float(max(widths)))
    for mode in run.ARMS:
        print(
            mode,
            {k: float(counts[mode, k]) for k in ("eta", "equal", "charges", "loss")},
        )
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-batch", type=int)
    n = parser.parse_args().export_batch
    book = lab.read(BOOK) if n is None else compact(run.folder(n))
    verify(book)
    if n is not None:
        lab.publish(BOOK, book)
