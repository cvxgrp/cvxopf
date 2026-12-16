"""Admit Week004/005, replay each fixed AC proof, and use the saved hour-160 prices."""

import argparse
from fractions import Fraction as F
from pathlib import Path

import numpy as np

from ..az_certificate import inputs, overview, run as lab, support

from ..az_recovery import archive as prior

PINS = {
    4: (
        "2542c0ecb227ac487c08ab468bbd4edc37d7389a8056c2fc8437881e91876f81",
        "6cd908d5b5bd031a134edb9f140fa5b469ea9d9e495adc84d62b547761cfb3d6",
    ),
    5: (
        "0368be49f649b3f71d54c5e18457022053848f9b441b19b8eb15863682b76c3d",
        "caf68d91cd1388a28f3226db7fe53c9d2e1f2907b0ae2659450fc96ddd3fa008",
    ),
}


def admit(week):
    name = f"week{week:03d}"
    root = lab.LAB / "results" / f"az_001_{name}_short"
    refit = root.with_name(root.name + "_refit160.json.gz")
    summary_sha, refit_sha = PINS[week]
    for file, pin in ((root / "summary.json", summary_sha), (refit, refit_sha)):
        if lab.digest(file) != pin:
            raise ValueError("wrong archive")
    base = overview.inspect(root)  # all hourly hashes, UTC order, setup hash
    alt = lab.read(refit)
    if not (
        alt["parent"] == summary_sha
        and alt["prefer_alternate"]
        and alt["proposal"]["t"] == 160
        and alt["upper"] == base["upper"]
    ):
        raise ValueError("refit binding")
    data = inputs.load(name, "short")
    historical = lab.read(root / "setup.json")
    current = lab.identity(data)
    old, new = historical["source"], current["source"]
    drift = {
        p: (old.get(p), new.get(p))
        for p in old.keys() | new.keys()
        if old.get(p) != new.get(p)
    }
    # Later studies extended the Arizona runner. Keep the two identities
    # separate; require the physical arrays, study, model, requests and point.
    for name in drift:
        if not (
            name.startswith("experiments/gridsfm_arizona/")
            and (
                Path(name).name.startswith("test_")
                or Path(name).name
                in {"day_run.py", "solar_inputs.py", "county_inputs.py"}
            )
        ):
            raise ValueError("unreviewed source drift: " + name)
    if lab.raw(dict(current, source=old)) != lab.raw(historical):
        raise ValueError("historical model or environment mismatch")
    if not (
        data.study.throughput
        and data.study.lossy
        and data.study.cyclic == (week == 5)
        and data.T == 168
        and len(data.bat) == 12
        and data.M == 100
    ):
        raise ValueError("wrong study")
    return (
        root,
        data,
        base,
        alt,
        dict(
            **current,
            drift=drift,
            summary_sha=summary_sha,
            refit_sha=refit_sha,
            checker_sha=lab.digest(Path(prior.__file__)),
            replay_sha=lab.digest(Path(__file__)),
            reader_sha=lab.digest(Path(overview.__file__)),
        ),
    )


def replay(week, batch, mode):
    source, a, base, alt, meta = admit(week)
    root = source.parent / f"az_lossy_proof_{week}_{batch:03d}"
    path = root / "summary.json"
    if mode == "verify" and not path.is_file():
        raise ValueError("missing completed proof")
    xs, bill, shift = support.schedule(a)
    rows = [lab.read(source / f"hour-{t:03}.json.gz") for t in range(a.T)]

    def compute(t):
        if mode == "verify":
            raise ValueError("missing proof")
        return prior.hour_check(a, t, xs, rows[t], alt["proposal"])

    # Use the prior lab's restartable one-hour receipts. Convert tuples
    # to their JSON form before checking setup equality on disk.
    meta["drift"] = {k: list(v) for k, v in meta["drift"].items()}
    checks, hashes = lab.hours(root, meta, mode != "run", compute)
    original = lab.summarize(a, rows, bill, shift, base["gamma"])
    if any(v != base[k] for k, v in original.items()):
        raise ValueError("first-pass total mismatch")
    rows[160].update(alt["proposal"])
    refined = lab.summarize(a, rows, bill, shift, base["gamma"])
    if any(
        refined[k] != alt[k] for k in ("lower", "upper", "storage_lower", "gap_usd")
    ):
        raise ValueError("refined total mismatch")
    for row, check in zip(rows, checks, strict=True):
        if check["proof"] != dict(
            upper=row["proof"]["upper"], lower=row["gram"]["lower"]
        ):
            raise ValueError("retained proof mismatch")
    result = dict(
        hours=hashes,
        setup=lab.digest(root / "setup.json"),
        fixed_lower=str(F(refined["lower"]) - F(refined["storage_lower"])),
        upper=refined["upper"],
        archived=refined["lower"],
        replay_seconds=sum(x["seconds"] for x in checks),
    )
    if not path.exists():
        lab.publish(path, result)
    if lab.read(path) != result:
        raise ValueError("proof summary mismatch")
    print(
        f"Week{week:03d} archived width",
        refined["gap_usd"],
        "proof seconds",
        result["replay_seconds"],
    )
    return (
        a,
        np.asarray([r["p"] for r in rows]),
        base["gamma"],
        result,
        lab.digest(path),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "resume", "verify"])
    parser.add_argument("week", type=int, choices=PINS)
    parser.add_argument("batch", type=int)
    args = parser.parse_args()
    replay(args.week, args.batch, args.mode)
