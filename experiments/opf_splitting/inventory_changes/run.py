"""Serial recovery and atomic receipts for the short-chain experiment."""

import argparse
from dataclasses import asdict
from fractions import Fraction as F
from pathlib import Path
from time import perf_counter_ns

from ..az_certificate import run as lab
from ..block_recovery import split
from ..block_recovery.evidence import replay as previous
from ..canonical_recovery import canonical, compare
from ..device_substitution import fixed, run as storage
from ..device_transfer import transfer
from ..inventory_recovery import contact as earlier, separator
from . import cases, check, contact, faces

SEED = 20261214
LAYOUTS = ("original", "permuted")


def inputs():
    archive = fixed.archive()
    return [cases.build(n, archive) for n in cases.NAMES]


def config():
    return dict(
        inputs=fixed.PINS,
        cases=list(cases.NAMES),
        seed=SEED,
        depth=separator.DEPTH,
        max_power=separator.MAX_POWER,
        step=str(canonical.STEP),
        grid=earlier.GRID,
        gap=str(check.GAP),
        reference_tol=str(check.TOL),
        solver=None,
    )


def metadata():
    meta = storage.identity()
    for key in ("options", "margin", "split", "leaf_prices"):
        del meta[key]
    meta.update(config())
    for path in [
        __file__,
        *(
            m.__file__
            for m in (
                split,
                previous,
                canonical,
                compare,
                earlier,
                separator,
                cases,
                check,
                contact,
                faces,
            )
        ),
    ]:
        p = Path(path).resolve()
        meta["sources"][str(p.relative_to(lab.ROOT))] = lab.digest(p)
    return meta


def record(a, K, y, relaxed):
    point = contact.construct(a, y, relaxed)
    lower, upper = check.verify(a, K, y, point, relaxed)
    return dict(eta=list(map(str, y)), point=point, lower=str(lower), upper=str(upper))


def calculate(a, seed):
    K = cases.graph(a)
    out = dict(name=a.name, inputs=asdict(a), graph=transfer.fingerprint(K), seed=seed)
    for mode in LAYOUTS:
        if mode == "original":
            start = perf_counter_ns()
            y, v, work = faces.recover(K)
            elapsed = perf_counter_ns() - start
        else:
            other, idx = compare.shuffle(K, seed)
            y, v, work = faces.recover(other)
            y = [y[idx[i]] for i in range(len(y))]
            v = [v[idx[i]] for i in range(len(v))]
        assert work["faces"] == 9
        full = record(a, K, y, False)
        base = record(a, K, v, True)
        assert F(full["lower"]) >= F(base["lower"])
        out[mode] = dict(full=full, constant=base, work=work)
    return out, elapsed


def folder(batch):
    return lab.LAB / "results" / f"inventory_changes_{batch:03d}"


def process(root, mode):
    data = inputs()
    setup = root / "setup.json"
    if mode == "run":
        head = metadata()
        root.mkdir(parents=True)
        lab.publish(setup, head)
    else:
        before = lab.read(setup)
        if any(before[k] != v for k, v in config().items()):
            raise ValueError("changed inputs")
        if mode == "resume":
            meta = metadata()
            for key in ("start", "revision", "local"):
                meta[key] = before[key]
            if lab.raw(meta) != lab.raw(before):
                raise ValueError("changed configuration")
    pin = lab.digest(setup)
    refs = []
    for i, a in enumerate(data):
        path = root / (a.name + ".json")
        if mode == "verify" or (mode == "resume" and path.exists()):
            d = lab.read(path)
            row = d["data"]
            assert transfer.fingerprint(row) == d["digest"] and row["setup"] == pin
            assert lab.raw(row["result"]["inputs"]) == lab.raw(asdict(a))
            if mode == "verify":
                assert lab.raw(calculate(a, SEED + i)[0]) == lab.raw(row["result"])
        else:
            print("recovering", a.name, flush=True)
            result, ns = calculate(a, SEED + i)
            row = dict(setup=pin, result=result, recovery_ns=ns)
            lab.publish(path, dict(data=row, digest=transfer.fingerprint(row)))
        refs.append(dict(case=a.name, digest=lab.digest(path)))
        m = row["result"]["original"]
        full = m["full"]
        print(
            f"{i + 1}/{len(data)}",
            a.name,
            "prices",
            [round(float(F(v)), 6) for v in full["eta"][1:4]],
            "gain >=",
            float(F(full["lower"]) - F(m["constant"]["upper"])),
            "gap",
            float(F(full["upper"]) - F(full["lower"])),
            flush=True,
        )
    storage.compare_or_publish(
        root / "summary.json", dict(setup=pin, cases=refs), mode != "verify"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "resume", "verify"))
    p.add_argument("batch", type=int)
    args = p.parse_args()
    process(folder(args.batch), args.mode)
