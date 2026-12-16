"""Recover a dual on each joint support lift. No OPF or conic optimizer calls."""

import argparse
from fractions import Fraction as F
from pathlib import Path
from time import perf_counter_ns

from ..az_certificate import run as lab
from ..canonical_recovery import compare, run as single
from ..canonical_recovery.evidence import replay as prior
from ..device_substitution import fixed, run as old
from ..device_transfer import transfer
from . import combined, split

PIN = "95a2db117bcf093d2aa5554d322cfc06dda56ade009e65e614b7dfec2c14aecc"
SEED = 20261214
ARMS = ("canonical", "permuted")


def inputs():
    if lab.digest(prior.BOOK) != PIN:
        raise ValueError("changed canonical book")
    archive, *_ = single.inputs()
    return archive, lab.read(prior.BOOK)["cases"]


def metadata():
    meta = single.metadata()
    meta.update(
        prior=[*single.PRIOR, PIN],
        recovery="singleton stationarity and cone components",
        seed=SEED,
    )
    for file in (__file__, combined.__file__, split.__file__, prior.__file__):
        p = Path(file).resolve()
        meta["sources"][str(p.relative_to(lab.ROOT))] = lab.digest(p)
    return meta


def audit(K, parts, hours, y, work):
    nominal = split.check(K, y)
    local = F(0)
    lower = F(0)
    k = 0
    for h in hours:
        terms = []
        for block in h.blocks:
            part = parts[k]
            assert part.block is block
            a = [y[i] for i in part.rows]
            local += split.check(part.graph, a)
            checked = transfer.bound(part.graph, part.mapping, a)
            assert checked["stationarity"] == "0"
            terms.append(F(checked["lower"]) + part.offset - part.fee)
            k += 1
        lower += h.lower(terms)
    assert k == len(parts) and local == nominal
    return dict(
        eta=list(map(str, y)), nominal=str(nominal), lower=str(lower), work=work
    )


def calculate(case, original, seed):
    name = case["case"]
    analytical, upper, hours = fixed.frozen(name, original)
    assert analytical == F(case["analytical"]) and upper == F(case["upper"])
    K, parts = combined.build(hours)
    start = perf_counter_ns()
    y, work = split.recover(K)
    elapsed = perf_counter_ns() - start
    alt, idx = compare.shuffle(K, seed)
    v, other = split.recover(alt)
    arms = dict(
        canonical=audit(K, parts, hours, y, work),
        permuted=audit(K, parts, hours, [v[idx[i]] for i in range(len(y))], other),
    )
    assert all(0 < F(a["lower"]) <= upper for a in arms.values())
    return dict(
        case=name,
        analytical=str(analytical),
        upper=str(upper),
        seed=seed,
        graph=transfer.fingerprint(K),
        shape=K["shape"],
        nnz=len(K["data"]),
        devices=len(parts),
        arms=arms,
    ), elapsed


def folder(batch):
    return lab.LAB / "results" / f"block_recovery_{batch:03d}"


def process(root, mode):
    archive, cases = inputs()
    setup = root / "setup.json"
    if mode == "run":
        meta = metadata()
        root.mkdir(parents=True)
        lab.publish(setup, meta)
    else:
        before = lab.read(setup)
        if before["prior"] != [*single.PRIOR, PIN]:
            raise ValueError("changed inputs")
        if mode == "resume":
            meta = metadata()
            for key in ("revision", "start", "local"):
                meta[key] = before[key]
            if lab.raw(meta) != lab.raw(before):
                raise ValueError("changed configuration")
    pin = lab.digest(setup)
    results = []
    for i, (name, case) in enumerate(zip(fixed.CASES, cases, strict=True)):
        assert name == case["case"]
        path = root / f"{name}.json"
        if mode == "verify" or (mode == "resume" and path.exists()):
            record = lab.read(path)
            data = record["data"]
            assert record["digest"] == transfer.fingerprint(data)
            assert data["setup"] == pin and data["result"]["case"] == name
            if mode == "verify":
                fresh, _ = calculate(case, archive[name], SEED + i)
                assert fresh == data["result"]
        else:
            result, elapsed = calculate(case, archive[name], SEED + i)
            data = dict(setup=pin, result=result, recovery_ns=elapsed)
            lab.publish(path, dict(data=data, digest=transfer.fingerprint(data)))
        result = data["result"]
        arm = result["arms"]["canonical"]
        results.append(dict(case=name, digest=lab.digest(path)))
        print(
            name,
            result["shape"],
            arm["work"]["stages"],
            "change from isolated",
            float(F(arm["lower"]) - F(case["bounds"]["canonical"])),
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
