"""Serial canonical-only dual generation. Keep per-case receipts for replay."""

import argparse
from fractions import Fraction as F
from pathlib import Path

from ..az_certificate import run as lab
from ..device_substitution import fixed, run as old
from ..storage_stationarity.evidence import replay as storage
from . import canonical, compare


PIN = "cb2c6be3d52fee27bc1168420d4d0d9c62edb609473f3241c970d30cfa2ebe26"
PRIOR = [*storage.run.PRIOR, PIN]
SEED = 20261214


def inputs():
    if lab.digest(storage.BOOK) != PIN:
        raise ValueError("different storage archive")
    return *storage.run.inputs(), lab.read(storage.BOOK)["cases"]


def metadata():
    meta = storage.run.metadata()
    meta.update(
        prior=PRIOR,
        recovery="canonical square perspectives",
        seed=SEED,
        step=str(canonical.STEP),
    )
    for source in (__file__, canonical.__file__, compare.__file__, storage.__file__):
        path = Path(source).resolve()
        meta["sources"][str(path.relative_to(lab.ROOT))] = lab.digest(path)
    return meta


def calculate(case, previous, original, seed):
    name = case["case"]
    analytical, upper, hours = fixed.frozen(name, original)
    assert analytical == F(case["old"]) and upper == F(case["upper"])
    records = []
    timings = []
    totals = dict.fromkeys(("canonical", "permuted"), F(0))
    for h in hours:
        terms = {m: [] for m in totals}
        for block in h.blocks:
            j = len(records)
            source = case["records"][j]
            assert block.key == source["name"]
            record, elapsed = compare.one(block, source["graph"], seed + j)
            timings.append(elapsed)
            records.append(record)
            for m in terms:
                terms[m].append(F(record[m]["lower"]))
        for m, values in terms.items():
            totals[m] += h.lower(values)
    assert len(records) == len(case["records"]) and all(
        0 < t <= upper for t in totals.values()
    )
    return dict(
        case=name,
        analytical=case["old"],
        upper=case["upper"],
        prior={s: v["joint"] for s, v in previous["bounds"].items()},
        bounds={m: str(v) for m, v in totals.items()},
        records=records,
    ), timings


def folder(batch):
    return lab.LAB / "results" / f"canonical_recovery_{batch:03d}"


def process(root, mode):
    archive, cases, _, _, _, previous = inputs()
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
    results = []
    for k, (name, case, prior) in enumerate(
        zip(fixed.CASES, cases, previous, strict=True)
    ):
        assert name == case["case"] == prior["case"]
        path = root / f"{name}.json"
        if mode == "verify" or (mode == "resume" and path.exists()):
            envelope = lab.read(path)
            data = envelope["data"]
            assert envelope["digest"] == old.transfer.fingerprint(data)
            assert data["case"] == name and data["setup"] == pin
            if mode == "verify":
                fresh, _ = calculate(case, prior, archive[name], SEED + 1000 * k)
                assert fresh == data["result"]
        else:
            result, ns = calculate(case, prior, archive[name], SEED + 1000 * k)
            data = dict(case=name, setup=pin, result=result, recovery_ns=ns)
            lab.publish(path, dict(data=data, digest=old.transfer.fingerprint(data)))
        result = data["result"]
        results.append(
            dict(case=name, digest=lab.digest(path), bounds=result["bounds"])
        )
        print(
            name,
            len(result["records"]),
            "device-hours; ppm",
            {
                m: float(10**6 * (F(result["upper"]) / F(v) - 1))
                for m, v in dict(
                    result["bounds"],
                    previous=result["prior"]["uniform"],
                    analytical=result["analytical"],
                ).items()
            },
            flush=True,
        )
    old.compare_or_publish(
        root / "summary.json", dict(setup=pin, cases=results), mode != "verify"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "resume", "verify"))
    parser.add_argument("batch", type=int)
    args = parser.parse_args()
    process(folder(args.batch), args.mode)
