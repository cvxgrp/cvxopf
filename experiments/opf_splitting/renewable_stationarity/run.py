"""Replay fixed generator-boundary brackets with alternative renewable duals."""

import argparse
from fractions import Fraction as F
from pathlib import Path

from ..az_certificate import run as lab
from ..device_substitution import fixed, run as old
from ..square_stationarity import run as gen
from ..square_stationarity.evidence import replay as genproof
from . import recover

PIN = "7efa644a35abde8cdadd5b65f6a164a706b200b68bb6fb3e63e67973389794b4"
PRIOR = [gen.margins.run.PIN, gen.PIN, PIN]


def inputs():
    if lab.digest(genproof.BOOK) != PIN:
        raise ValueError("different generator witnesses")
    return *gen.inputs(), lab.read(genproof.BOOK)["cases"]


def metadata():
    meta = gen.metadata()
    meta.update(prior=PRIOR, recovery=list(recover.MODES), generator="boundary")
    for source in (__file__, recover.__file__, genproof.__file__):
        path = Path(source).resolve()
        meta["sources"][str(path.relative_to(lab.ROOT))] = lab.digest(path)
    return meta


def paired_case(case, hours, generators):
    """Only the six renewable supports per example change across methods."""
    assert case["case"] == generators["case"]
    totals = {s: dict.fromkeys(("old", *recover.MODES), F(0)) for s in gen.SOURCES}
    rows = []
    j = k = 0
    for h in hours:
        devices = {s: [] for s in gen.SOURCES}
        delta = dict.fromkeys(recover.MODES, F(0))
        for b, control in zip(h.blocks, h.controls, strict=True):
            prior = case["records"][j]
            j += 1
            assert prior["name"] == b.key
            if b.family == "generators":
                for s in gen.SOURCES:
                    item = generators["records"][s][k]
                    assert item["name"] == b.key
                    devices[s].append(F(item["boundary"]["lower"]))
                k += 1
                continue
            for values in devices.values():
                values.append(F(prior["lower"]))
            if b.family == "nondispatchable":
                row = recover.compare(b, prior, control)
                rows.append(row)
                for mode in delta:
                    delta[mode] += F(row[mode]["lower"]) - F(prior["lower"])
        for s, terms in devices.items():
            totals[s]["old"] += h.lower(terms)
            for mode, gain in delta.items():
                value = h.network + h.endpoint + sum(terms) + gain
                totals[s][mode] += F(fixed.proof.floor_cost(value), fixed.GRID)
    assert j == len(case["records"]) and len(rows) == 6
    for s, values in totals.items():
        assert k == len(generators["records"][s])
        assert values["old"] == F(generators["bounds"][s]["boundary"])
        assert all(0 < v <= F(case["old"]) <= F(case["upper"]) for v in values.values())
    return dict(
        case=case["case"],
        records=rows,
        bounds={s: {m: str(v) for m, v in t.items()} for s, t in totals.items()},
    )


def folder(batch):
    return lab.LAB / "results" / f"renewable_stationarity_{batch:03d}"


def process(root, mode):
    archive, books, _, generators = inputs()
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
    for name, case, prior in zip(fixed.CASES, books, generators, strict=True):
        assert name == case["case"] == prior["case"]
        path = root / f"{name}.json"
        if mode == "resume" and path.exists():
            envelope = lab.read(path)
            data = envelope["data"]
            assert data["setup"] == pin and data["case"] == name
            assert envelope["digest"] == old.transfer.fingerprint(data)
        else:
            analytical, upper, hours = fixed.frozen(name, archive[name])
            assert analytical == F(case["old"]) and upper == F(case["upper"])
            data = dict(paired_case(case, hours, prior), setup=pin)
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
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "resume", "verify"))
    p.add_argument("batch", type=int)
    args = p.parse_args()
    process(folder(args.batch), args.mode)
