"""Check portable AC brackets directly, never proposing or projecting a dual."""

import argparse
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

from ...az_certificate import run as lab
from ...device_transfer import transfer
from .. import devices, fixed, run

BOOK = Path(__file__).with_name("witnesses.json")


def compact(root):
    """Export only checked device witnesses; the old archive supplies prices and centers."""
    result = lab.read(root / "summary.json")
    setup = lab.read(root / "setup.json")
    assert result["setup"] == lab.digest(root / "setup.json")
    assert setup["inputs"] == fixed.PINS
    cases = []
    for name, case in zip(fixed.CASES, result["rows"], strict=True):
        proof = root / f"{name}.check.json"
        receipt = lab.read(proof)
        assert receipt["setup"] == result["setup"]
        assert dict(receipt["summary"], check=lab.digest(proof)) == case
        assert case["case"] == name and case["complete"]
        records = []
        for j, r in enumerate(receipt["rows"]):
            path = root / f"{name}-{j:03d}.json.gz"
            raw = lab.read(path)
            assert lab.digest(path) == r["proposal"] and raw["case"] == name
            assert raw["setup"] == result["setup"] and raw["name"] == r["name"]
            assert raw["solve"]["status"] == r["status"]
            # This particular batch used unmodified, already cone-feasible multipliers.
            # Replaying the raw doubles below will reject any that need projection.
            assert not r["projection"]
            records.append(
                dict(
                    name=r["name"],
                    graph=raw["graph"],
                    eta=raw["eta"],
                    lower=r["value"],
                    status=r["status"],
                )
            )
        cases.append(
            dict(
                case=name,
                old=case["old"],
                lower=case["lower"],
                upper=case["upper"],
                records=records,
            )
        )
    return dict(
        inputs=setup["inputs"],
        summary=lab.digest(root / "summary.json"),
        execution=setup,
        cases=cases,
    )


def direct(block, record):
    """Maximize the physical affine majorant over the full representative box."""
    (_, _, K), (_, rows, L, _), offset, charge = devices.model(block)
    assert record["graph"] == transfer.fingerprint(K) and record["name"] == block.key
    y = list(map(F, record["eta"]))
    assert len(y) == len(rows)
    assert all(y[j] >= 0 for j in K["nonneg"])
    for i, *tail in K["soc"]:
        assert y[i] >= 0 and y[i] ** 2 >= sum(y[j] ** 2 for j in tail)

    def dot(col):
        return sum(m * row.get(col, 0) for m, row in zip(y, rows, strict=True))

    ceiling = dot(-1)
    for j, ((lo, hi), w) in enumerate(zip(L.bounds, L.direction, strict=True)):
        slope = w + dot(j)
        ceiling += max(slope * lo, slope * hi)
    value = F(record["lower"])
    assert value <= -ceiling + offset - charge
    return value


def replay(book):
    archive = fixed.archive()
    assert book["inputs"] == book["execution"]["inputs"] == fixed.PINS
    status = Counter()
    losses = Counter()
    under = 0
    for name, case in zip(fixed.CASES, book["cases"], strict=True):
        assert name == case["case"]
        old, upper, hours = fixed.frozen(name, archive[name])
        assert (old, upper) == (F(case["old"]), F(case["upper"]))
        records = case["records"]
        j = 0
        new = F(0)
        for h in hours:
            subtotal = h.network + h.endpoint
            for block, control in zip(h.blocks, h.controls, strict=True):
                row = records[j]
                value = direct(block, row)
                assert value <= control
                status[row["status"]] += 1
                losses[block.family] += control - value
                subtotal += value
                j += 1
            new += F((subtotal * fixed.GRID).__floor__(), fixed.GRID)
        assert j == len(records) and 0 < new == F(case["lower"]) <= old <= upper
        ppm = 10**6 * (upper - new) / new
        under += ppm < 1
        print(name, j, "checked; ppm <=", fixed.original.digits(ppm, 6))
    print(status, under, "below 1 ppm")
    print("absolute widening before rounding", {k: float(v) for k, v in losses.items()})
    return status, losses


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-batch", type=int)
    args = parser.parse_args()
    book = (
        lab.read(BOOK)
        if args.export_batch is None
        else compact(run.folder(args.export_batch))
    )
    replay(book)
    if args.export_batch is not None:
        lab.publish(BOOK, book)
