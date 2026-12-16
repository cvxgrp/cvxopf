"""Verify saved choices and compare work without performing the search."""

import argparse
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

from ...az_certificate import run as lab
from ...device_transfer import transfer
from ...inventory_changes import run as baseline
from ...inventory_changes.evidence import replay as old
from .. import run

BOOK = Path(__file__).with_name("witnesses.json")


def verify(book):
    if not __debug__:
        raise ValueError("assertions required")
    assert all(book["setup"][k] == v for k, v in run.config().items())
    pin = transfer.fingerprint(book["setup"])
    refs = []
    counts, exhaustive = Counter(), Counter()
    gaps = []
    cases = zip(baseline.inputs(), book["cases"], run.reference(), strict=True)
    for i, (a, data, ref) in enumerate(cases):
        digest = transfer.fingerprint(
            dict(data=data, digest=transfer.fingerprint(data))
        )
        refs.append(dict(case=a.name, digest=digest))
        status = run.validate(a, i, ref, pin, data)
        arm = data["result"]["original"]
        old_arm = ref["result"]["original"]
        counts.update(arm["work"])
        counts["ns"] += data["ns"]["original"]
        counts["exact_match"] += int(arm["full"] == old_arm["full"])
        exhaustive.update(old_arm["work"])
        exhaustive["ns"] += ref["recovery_ns"]
        gap = F(arm["full"]["upper"]) - F(arm["full"]["lower"])
        gaps.append(gap)
        print(
            a.name,
            status,
            [s["selected"] for s in arm["trace"][:-1]],
            "local calls",
            arm["work"]["local_calls"],
            "vs",
            old_arm["work"]["local_calls"],
            "gap",
            float(gap),
        )
    assert book["summary"] == transfer.fingerprint(dict(setup=pin, cases=refs))
    print("adaptive", dict(counts), "max gap", float(max(gaps)))
    print("exhaustive", dict(exhaustive))
    return counts, exhaustive, gaps


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-batch", type=int)
    batch = parser.parse_args().export_batch
    book = lab.read(BOOK) if batch is None else old.compact(run.folder(batch))
    verify(book)
    if batch is not None:
        lab.publish(BOOK, book)
