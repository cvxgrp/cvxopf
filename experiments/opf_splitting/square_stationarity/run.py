"""Paired postprocessing of four saved dual sources. No numerical solves."""

import argparse
from fractions import Fraction as F
from pathlib import Path

from ..az_certificate import run as lab
from ..cone_margins.evidence import replay as margins
from ..device_substitution import devices, fixed, run as old
from ..device_substitution.evidence import replay as base
from . import recover

PIN = "48e92d1389f3e8876da3d1e016c1f4aa65ff672196e49ba32a387446bd95dba5"
SOURCES = ("reference", *margins.run.ARMS)
HERE = Path(__file__).resolve().parent


def inputs():
    if (
        not __debug__
        or lab.digest(margins.BOOK) != PIN
        or lab.digest(base.BOOK) != margins.run.PIN
    ):
        raise ValueError("require original books and enabled checks")
    return (
        fixed.archive(),
        lab.read(base.BOOK)["cases"],
        lab.read(margins.BOOK)["cases"],
    )


def metadata():
    data = old.identity()
    for k in ("margin", "options", "split"):
        del data[k]
    data.update(prior=[margins.run.PIN, PIN], recovery=list(recover.MODES), solver=None)
    for path in [
        Path(p).resolve()
        for p in (
            __file__,
            recover.__file__,
            base.__file__,
            margins.__file__,
            margins.run.__file__,
        )
    ]:
        data["sources"][str(path.relative_to(lab.ROOT))] = lab.digest(path)
    return data


def paired_case(case, hours, variants):
    """Rebuild common terms once and retain all outcomes, not just improvements."""
    assert case["case"] == variants["case"]
    records = {s: [] for s in SOURCES}
    totals = {s: {k: F(0) for k in ("old", *recover.MODES)} for s in SOURCES}
    j = k = 0
    for h in hours:
        partial = {
            s: dict.fromkeys(t, h.network + h.endpoint) for s, t in totals.items()
        }
        for b, control in zip(h.blocks, h.controls, strict=True):
            r = case["records"][j]
            j += 1
            assert r["name"] == b.key
            if b.family != "generators":
                value = base.direct(b, r)
                assert value <= control
                for subs in partial.values():
                    for mode in subs:
                        subs[mode] += value
                continue
            problem = devices.model(b)
            for s in SOURCES:
                source = r if s == "reference" else variants["arms"][s]["records"][k]
                assert source["name"] == b.key
                result = recover.compare(problem, source, control)
                records[s].append(result)
                partial[s]["old"] += F(result["old"])
                for mode in recover.MODES:
                    partial[s][mode] += F(result[mode]["lower"])
            k += 1
        for s, subs in partial.items():
            for mode, value in subs.items():
                totals[s][mode] += F(fixed.proof.floor_cost(value), fixed.GRID)
    assert j == len(case["records"])
    for s, t in totals.items():
        prior = case if s == "reference" else variants["arms"][s]
        assert s == "reference" or k == len(prior["records"])
        assert t["old"] == F(prior["lower"])
        assert all(0 < v <= F(case["old"]) <= F(case["upper"]) for v in t.values())
    return dict(
        case=case["case"],
        upper=case["upper"],
        analytical=case["old"],
        bounds={s: {m: str(v) for m, v in t.items()} for s, t in totals.items()},
        records=records,
    )


def folder(batch):
    return lab.LAB / "results" / f"square_stationarity_{batch:03d}"


def process(root, mode):
    original, books, all_arms = inputs()
    setup = root / "setup.json"
    write = mode != "verify"
    if mode == "run":
        meta = metadata()
        root.mkdir(parents=True)
        lab.publish(setup, meta)
    else:
        before = lab.read(setup)
        if before["prior"] != [margins.run.PIN, PIN]:
            raise ValueError("different inputs")
        if write:
            meta = metadata()
            for key in ("start", "local", "revision"):
                meta[key] = before[key]
            if lab.raw(meta) != lab.raw(before):
                raise ValueError("changed configuration")
    pin = lab.digest(setup)
    cases = []
    for name, case, variants in zip(fixed.CASES, books, all_arms, strict=True):
        assert name == case["case"]
        old_bound, upper, hours = fixed.frozen(name, original[name])
        assert old_bound == F(case["old"]) and upper == F(case["upper"])
        path = root / f"{name}.json"
        if mode == "resume" and path.exists():
            envelope = lab.read(path)
            receipt = envelope["data"]
            assert envelope["digest"] == old.transfer.fingerprint(receipt)
            assert receipt["case"] == name and receipt["setup"] == pin
        else:
            receipt = dict(paired_case(case, hours, variants), setup=pin)
        envelope = dict(data=receipt, digest=old.transfer.fingerprint(receipt))
        digest = old.compare_or_publish(path, envelope, write)
        cases.append(dict(case=name, digest=digest, bounds=receipt["bounds"]))
        print(
            name,
            {
                s: round(float(10**6 * (upper / F(t["boundary"]) - 1)), 6)
                for s, t in receipt["bounds"].items()
            },
            flush=True,
        )
    old.compare_or_publish(root / "summary.json", dict(setup=pin, cases=cases), write)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "resume", "verify"))
    p.add_argument("batch", type=int)
    args = p.parse_args()
    process(folder(args.batch), args.mode)
