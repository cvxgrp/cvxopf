"""Check the physical inequality directly, without solving or repairing."""

import argparse
from dataclasses import asdict
from fractions import Fraction as F
from pathlib import Path

from ...az_certificate import run as lab
from .. import fixtures, transfer

BOOK = Path(__file__).with_name("witnesses.json")


def compact(root):
    summary = lab.read(root / "summary.json")
    setup = lab.read(root / "setup.json")
    assert summary["setup"] == lab.digest(root / "setup.json")
    records = []
    for a, info in zip(fixtures.CASES, summary["rows"], strict=True):
        assert info["name"] == a.name
        path = root / (a.name + ".json.gz")
        proof = root / (a.name + ".check.json")
        check = lab.read(proof)
        assert info["check"] == lab.digest(proof) and check["proposal"] == lab.digest(
            path
        )
        row = lab.read(path)
        assert row["setup"] == summary["setup"]
        K = transfer.extract(*transfer.native(a))
        assert row["graph"] == transfer.fingerprint(K)
        y = transfer.make_feasible(K, row["eta"])
        # Store exact changed coordinates as fractions. Unchanged binary64
        # coordinates round-trip exactly through Python's JSON reader.
        values = [
            v if F(v) == x else str(x) for x, v in zip(y, row["eta"], strict=True)
        ]
        records.append(
            dict(
                name=a.name,
                inputs=transfer.fingerprint(asdict(a)),
                graph=row["graph"],
                eta=values,
                lower=info["sparse"]["lower"],
                reference=info["reference"],
                status=info["status"],
            )
        )
    return dict(
        revision=setup["revision"],
        versions=setup["versions"],
        summary=lab.digest(root / "summary.json"),
        records=records,
    )


def direct_check(a, record):
    assert record["name"] == a.name and record["inputs"] == transfer.fingerprint(
        asdict(a)
    )
    K = transfer.extract(*transfer.native(a))
    assert record["graph"] == transfer.fingerprint(K)
    _, rows, L, _ = transfer.align(a, K)
    y = list(map(F, record["eta"]))
    assert len(y) == len(rows)
    assert all(y[j] >= 0 for j in K["nonneg"])
    for i, *tail in K["soc"]:
        assert y[i] >= 0 and y[i] ** 2 >= sum(y[j] ** 2 for j in tail)

    # For the *physical* lift, test whether the entire affine majorant
    # b*'eta + (A*'eta + w*)'x lies below -lower on the representative box.
    columns = [[] for _ in L.bounds]
    constant = F(0)
    for row, mult in zip(rows, y, strict=True):
        constant += mult * row.get(-1, 0)
        for j, v in row.items():
            if j != -1:
                columns[j].append(mult * v)
    maximum = constant
    for col, d, (lo, hi) in zip(columns, L.direction, L.bounds, strict=True):
        slope = sum(col, d)
        maximum += slope * (hi if slope >= 0 else lo)
    ref = fixtures.reference(a)
    lower = F(record["lower"])
    assert ref == F(record["reference"]) and maximum <= -lower
    assert 0 <= ref - lower <= F(len(a.p) if len(a.p) >= 24 else 1, 10000)
    return float(ref - lower)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--compare-batch", type=int)
    options.add_argument("--export-batch", type=int)
    args = parser.parse_args()
    book = lab.read(BOOK) if args.export_batch is None else None
    batch = args.export_batch if args.export_batch is not None else args.compare_batch
    if batch is not None:
        archived = compact(lab.LAB / "results" / f"device_transfer_{batch:03d}")
        if book is None:
            book = archived
        else:
            assert book == archived
    for a, r in zip(fixtures.CASES, book["records"], strict=True):
        print(a.name, direct_check(a, r))
    if args.export_batch is not None:
        lab.publish(BOOK, book)
