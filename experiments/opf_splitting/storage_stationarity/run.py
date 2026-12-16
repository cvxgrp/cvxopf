"""Apply storage-only recovery to the eight pinned balanced-disk cases."""

import argparse
from fractions import Fraction as F
from pathlib import Path

from ..az_certificate import run as lab
from ..device_substitution import fixed, run as old
from ..renewable_stationarity.evidence import replay as renew
from . import recover

PIN = "cff82e9c5d1dad5cef2fe7383e6efc782c77df5fbd3b5c71112e99c6f069e75f"
PRIOR = [*renew.run.PRIOR, PIN]
SOURCES = renew.run.gen.SOURCES


def inputs():
    if lab.digest(renew.BOOK) != PIN:
        raise ValueError("different renewable witnesses")
    return *renew.run.inputs(), lab.read(renew.BOOK)["cases"]


def metadata():
    meta = renew.run.metadata()
    meta.update(prior=PRIOR, renewable="balanced", recovery=list(recover.MODES))
    for source in (__file__, recover.__file__, renew.__file__):
        path = Path(source).resolve()
        meta["sources"][str(path.relative_to(lab.ROOT))] = lab.digest(path)
    return meta


def paired_case(case, hours, generators, renewables):
    """Reconstruct each previous unfloored hour, replacing only the battery."""
    totals = {s: dict.fromkeys(("old", *recover.MODES), F(0)) for s in SOURCES}
    rows = []
    j = k = n = 0
    for h in hours:
        partial = dict.fromkeys(SOURCES, h.network + h.endpoint)
        battery = None
        for b, c in zip(h.blocks, h.controls, strict=True):
            oldrow = case["records"][j]
            j += 1
            assert oldrow["name"] == b.key
            if b.family == "generators":
                for s in SOURCES:
                    r = generators["records"][s][k]
                    assert r["name"] == b.key
                    partial[s] += F(r["boundary"]["lower"])
                k += 1
                continue
            if b.family == "storage":
                assert battery is None
                battery = recover.compare(b, oldrow, c)
                continue
            if b.family == "nondispatchable":
                r = renewables["records"][n]
                assert r["name"] == b.key
                v = F(r["balanced"]["lower"])
                n += 1
            else:
                assert b.family == "loads"
                v = F(oldrow["lower"])
            for s in SOURCES:
                partial[s] += v
        assert battery is not None
        rows.append(battery)
        for s, base in partial.items():
            for mode in totals[s]:
                value = battery["old"] if mode == "old" else battery[mode]["lower"]
                totals[s][mode] += F(
                    fixed.proof.floor_cost(base + F(value)), fixed.GRID
                )
    assert (
        j == len(case["records"]) and n == len(renewables["records"]) and len(rows) == 3
    )
    for s, t in totals.items():
        assert k == len(generators["records"][s])
        assert t["old"] == F(renewables["bounds"][s]["balanced"])
        assert all(0 < v <= F(case["upper"]) for v in t.values())
    return dict(
        case=case["case"],
        records=rows,
        bounds={s: {m: str(v) for m, v in t.items()} for s, t in totals.items()},
    )


def folder(batch):
    return lab.LAB / "results" / f"storage_stationarity_{batch:03d}"


def process(root, mode):
    archive, books, _, gens, nds = inputs()
    setup = root / "setup.json"
    if mode == "run":
        meta = metadata()
        root.mkdir(parents=True)
        lab.publish(setup, meta)
    else:
        before = lab.read(setup)
        if before["prior"] != PRIOR:
            raise ValueError("different inputs")
        if mode == "resume":
            meta = metadata()
            for key in ("start", "revision", "local"):
                meta[key] = before[key]
            if lab.raw(meta) != lab.raw(before):
                raise ValueError("changed configuration")
    pin = lab.digest(setup)
    cases = []
    for name, case, gen, nd in zip(fixed.CASES, books, gens, nds, strict=True):
        assert name == case["case"] == gen["case"] == nd["case"]
        path = root / f"{name}.json"
        if mode == "resume" and path.exists():
            receipt = lab.read(path)
            data = receipt["data"]
            assert data["setup"] == pin and data["case"] == name
            assert receipt["digest"] == old.transfer.fingerprint(data)
        else:
            analytical, upper, hours = fixed.frozen(name, archive[name])
            assert analytical == F(case["old"]) and upper == F(case["upper"])
            data = dict(paired_case(case, hours, gen, nd), setup=pin)
        envelope = dict(data=data, digest=old.transfer.fingerprint(data))
        digest = old.compare_or_publish(path, envelope, mode != "verify")
        cases.append(dict(case=name, digest=digest, bounds=data["bounds"]))
        print(
            name,
            "uniform ppm",
            {
                m: float(10**6 * (F(case["upper"]) / F(v) - 1))
                for m, v in data["bounds"]["uniform"].items()
            },
            flush=True,
        )
    old.compare_or_publish(
        root / "summary.json", dict(setup=pin, cases=cases), mode != "verify"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "resume", "verify"))
    parser.add_argument("batch", type=int)
    args = parser.parse_args()
    process(folder(args.batch), args.mode)
