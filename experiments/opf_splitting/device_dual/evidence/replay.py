"""Reconstruct the lift and check compact rational witnesses without any solve."""

import argparse
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path

from ...az_certificate import run as lab
from .. import cases, cones, run


def compact(root):
    summary = lab.read(root / "summary.json")
    header = lab.read(root / "setup.json")
    assert lab.digest(root / "setup.json") == summary["setup"]
    records = []
    for info in summary["rows"]:
        path = root / (info["name"] + ".json.gz")
        assert lab.digest(path) == info["sha256"]
        r = lab.read(path)
        eta = cones.repair(r["lift"], r["eta"])
        records.append(
            dict(
                name=info["name"],
                lift_hash=sha256(lab.raw(r["lift"])).hexdigest(),
                eta=list(map(str, eta)),
                lower=info["lower"],
                reference=info["reference"],
                solves={
                    arm: [r[arm]["status"], r[arm]["value"]]
                    for arm in ("direct", "support", "margin")
                },
            )
        )
    return dict(
        summary_hash=lab.digest(root / "summary.json"),
        revision=header["revision"],
        versions=header["versions"],
        records=records,
    )


def check(record, p):
    assert record["name"] == p.name
    _, h, w = cones.native(p)
    k = cones.lift(h, w)
    assert sha256(lab.raw(k)).hexdigest() == record["lift_hash"]
    y = list(map(F, record["eta"]))
    assert len(y) == len(k["b"]) == len(k["matrix"])
    # Independent scalar sums rather than the array-based repair/check.
    for col, price in zip(zip(*k["matrix"], strict=True), k["direction"], strict=True):
        assert sum(F(a) * v for a, v in zip(col, y, strict=True)) == -F(price)
    assert all(y[i] >= 0 for i in k["nonneg"])
    for idx in k["soc"]:
        assert y[idx[0]] >= 0 and 2 * y[idx[0]] ** 2 >= sum(y[i] ** 2 for i in idx)
    bound = -sum(v * F(b) for v, b in zip(y, k["b"], strict=True))
    ref, _ = cases.reference(p)
    assert ref == F(record["reference"]) and bound == F(record["lower"])
    assert 0 <= ref - bound <= run.PROOF_TOL
    for key in ("direct", "support"):
        status, val = record["solves"][key]
        assert status == "optimal" and abs(F(val) - ref) <= F(run.NUM_TOL)
    return float(ref - bound)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-batch", type=int)
    args = parser.parse_args()
    book = lab.read(Path(__file__).with_name("witnesses.json"))
    if args.compare_batch is not None:
        assert book == compact(
            lab.LAB / "results" / f"device_dual_{args.compare_batch:03d}"
        )
    for entry, probe in zip(book["records"], cases.PROBES, strict=True):
        print(probe.name, check(entry, probe))
