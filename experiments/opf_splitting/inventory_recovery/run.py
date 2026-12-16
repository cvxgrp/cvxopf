"""Three-hour dual recovery on all eight frozen graphs; serial case receipts."""

import argparse
from fractions import Fraction as F
from pathlib import Path
from time import perf_counter_ns

from ..az_certificate import run as lab
from ..block_recovery import run as old, split
from ..block_recovery.evidence import replay as previous
from ..canonical_recovery.compare import shuffle
from ..device_substitution import fixed
from ..device_substitution.run import compare_or_publish
from ..device_transfer import transfer
from . import contact, joint, separator

PIN = "dee903b3f8352caaca4015d1f6a9d354ae99a8915ffe344dbf3741affb281e00"
PRIOR = [*old.single.PRIOR, old.PIN, PIN]
SEED = 20261214


def inputs():
    if lab.digest(previous.BOOK) != PIN:
        raise ValueError("previous combined graph evidence changed")
    archive, cases = old.inputs()
    prior = lab.read(previous.BOOK)
    previous.receipts(prior)
    for case, d in zip(cases, prior["cases"], strict=True):
        result = d["result"]
        assert case["case"] == result["case"]
        assert all(case["bounds"][m] == result["arms"][m]["lower"] for m in old.ARMS)
    return archive, cases


def metadata():
    meta = old.metadata()
    meta.update(
        prior=PRIOR,
        seed=SEED,
        split="full 3-hour ideal storage with terminal equality",
        recovery="one-dimensional canonical separator",
        depth=separator.DEPTH,
        max_power=separator.MAX_POWER,
        contact_grid=contact.GRID,
    )
    for f in (
        __file__,
        separator.__file__,
        joint.__file__,
        contact.__file__,
        previous.__file__,
    ):
        path = Path(f).resolve()
        meta["sources"][str(path.relative_to(lab.ROOT))] = lab.digest(path)
    return meta


def audit(K, pieces, hours, y, work):
    nominal = split.check(K, y)
    local = F(0)
    totals = [h.network for h in hours]
    assert len(work["joints"]) == 1
    for a in pieces:
        v = [y[i] for i in a.rows]
        local += split.check(a.graph, v)
        result = transfer.bound(a.graph, a.mapping, v)
        assert result["stationarity"] == "0"
        amount = F(result["lower"]) + a.offset - a.fee
        if len(a.blocks) == 1:
            totals[int(a.blocks[0].key.split("/")[0])] += amount
        else:
            g, terms = contact.hourly(a, v)
            assert sum(terms) == amount
            totals = [s + t for s, t in zip(totals, terms, strict=True)]
            point = contact.proposal(a.blocks, g)
            feasible, states = contact.evaluate(a.blocks, point)
            assert feasible >= amount
            battery = dict(
                price=str(g),
                lower=str(amount),
                feasible=str(feasible),
                point=point,
                states=list(map(str, states)),
                terms=list(map(str, terms)),
            )
    assert local == nominal
    lower = sum(F(fixed.proof.floor_cost(t), fixed.GRID) for t in totals)
    return dict(
        eta=list(map(str, y)),
        nominal=str(nominal),
        lower=str(lower),
        work=work,
        battery=battery,
    )


def calculate(name, orig, seed):
    _, upper, hours = fixed.frozen(name, orig)
    K, pieces = joint.build(joint.unpriced(hours))
    start = perf_counter_ns()
    y, work = separator.recover(K)
    ns = perf_counter_ns() - start
    other, idx = shuffle(K, seed)
    v, permwork = separator.recover(other)
    arms = dict(
        canonical=audit(K, pieces, hours, y, work),
        permuted=audit(K, pieces, hours, [v[idx[i]] for i in range(len(y))], permwork),
    )
    assert all(0 < F(a["lower"]) <= upper for a in arms.values())
    return dict(
        case=name,
        seed=seed,
        upper=str(upper),
        graph=transfer.fingerprint(K),
        shape=K["shape"],
        arms=arms,
    ), ns


def folder(batch):
    return lab.LAB / "results" / f"inventory_recovery_{batch:03d}"


def process(root, mode):
    archive, cases = inputs()
    setup = root / "setup.json"
    if mode == "run":
        meta = metadata()
        root.mkdir(parents=True)
        lab.publish(setup, meta)
    else:
        before = lab.read(setup)
        if before["prior"] != PRIOR:
            raise ValueError("changed inputs")
        if mode == "resume":
            meta = metadata()
            for key in ("start", "revision", "local"):
                meta[key] = before[key]
            if lab.raw(meta) != lab.raw(before):
                raise ValueError("changed configuration")
    pin = lab.digest(setup)
    refs = []
    for i, (name, case) in enumerate(zip(fixed.CASES, cases, strict=True)):
        assert name == case["case"]
        f = root / (name + ".json")
        if mode == "verify" or (mode == "resume" and f.exists()):
            d = lab.read(f)
            data = d["data"]
            assert d["digest"] == transfer.fingerprint(data)
            assert data["setup"] == pin and data["result"]["case"] == name
            if mode == "verify":
                assert data["result"] == calculate(name, archive[name], SEED + i)[0]
        else:
            print("recovering", name, flush=True)
            result, ns = calculate(name, archive[name], SEED + i)
            data = dict(setup=pin, result=result, recovery_ns=ns)
            lab.publish(f, dict(data=data, digest=transfer.fingerprint(data)))
        refs.append(dict(case=name, digest=lab.digest(f)))
        arm = data["result"]["arms"]["canonical"]
        b = arm["battery"]
        print(
            f"{i + 1}/{len(cases)}",
            name,
            "price",
            float(F(b["price"])),
            "battery gap",
            float(F(b["feasible"]) - F(b["lower"])),
            "AC gain",
            float(F(arm["lower"]) - F(case["bounds"]["canonical"])),
            flush=True,
        )
    compare_or_publish(
        root / "summary.json", dict(setup=pin, cases=refs), mode != "verify"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "resume", "verify"))
    p.add_argument("batch", type=int)
    args = p.parse_args()
    process(folder(args.batch), args.mode)
