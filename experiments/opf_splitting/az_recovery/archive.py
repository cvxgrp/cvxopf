"""Admit Week003, replay each fixed AC proof, and use the saved hour-160 prices."""

import argparse
from fractions import Fraction as F
from pathlib import Path

import numpy as np

from ..az_certificate import inputs, overview, run as lab, support, upper, voltage

BASE = lab.LAB / "results" / "az_001_week003_short"
REFIT = BASE.with_name(BASE.name + "_refit160.json.gz")
PINS = {
    BASE
    / "summary.json": "3167cac73d2b896a6223d6a73a5ca73e2132fd4ac0dd584eea5075c8f1aa2766",
    REFIT: "5a64cb2827c2d4a0393a3d6ccb956da3108c3874f555fc71d61bdc2a720d6ad8",
}


def admit():
    for file, pin in PINS.items():
        if lab.digest(file) != pin:
            raise ValueError("wrong archive")
    base = overview.inspect(BASE)  # all hourly hashes, UTC order, setup hash
    alt = lab.read(REFIT)
    if not (
        alt["parent"] == PINS[BASE / "summary.json"]
        and alt["prefer_alternate"]
        and alt["proposal"]["t"] == 160
        and alt["upper"] == base["upper"]
    ):
        raise ValueError("refit binding")
    data = inputs.load("week003", "short")
    historical = lab.read(BASE / "setup.json")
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
        and not data.study.lossy
        and not data.study.cyclic
        and data.T == 168
        and len(data.bat) == 12
        and data.M == 100
    ):
        raise ValueError("not Week003")
    return (
        data,
        base,
        alt,
        dict(
            **current,
            drift=drift,
            summary_sha=PINS[BASE / "summary.json"],
            refit_sha=PINS[REFIT],
            replay_sha=lab.digest(Path(__file__)),
            reader_sha=lab.digest(Path(overview.__file__)),
        ),
    )


def hour_check(a, t, xs, original, replacement):
    """Reproduce the same existence box and both versions of the lower terms."""
    if upper.hour(a, t, xs[t]) != original["proof"]:
        raise ValueError(f"upper mismatch at {t}")
    for row in (original, replacement) if t == 160 else (original,):
        p, q, d = [np.array(row[k]) for k in ("p", "q", "d")]
        gram = voltage.verify(a, p, q, d, row["gram"]["columns"])
        if (
            gram["lower"] != row["gram"]["lower"]
            or str(support.conventional(a, t, p, q)) != row["conventional"]
        ):
            raise ValueError(f"lower mismatch at {t}")
    return dict(
        proof={
            "upper": original["proof"]["upper"],
            "lower": (replacement if t == 160 else original)["gram"]["lower"],
        }
    )


def replay(batch, mode):
    a, base, alt, meta = admit()
    root = BASE.parent / f"az_recovery_proof_{batch:03d}"
    path = root / "summary.json"
    if mode == "verify" and not path.is_file():
        raise ValueError("missing completed proof")
    xs, bill, shift = support.schedule(a)
    rows = [lab.read(BASE / f"hour-{t:03}.json.gz") for t in range(a.T)]

    def compute(t):
        if mode == "verify":
            raise ValueError("missing proof")
        return hour_check(a, t, xs, rows[t], alt["proposal"])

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
        "Week003 archived width",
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
    parser.add_argument("batch", type=int)
    args = parser.parse_args()
    replay(args.batch, args.mode)
