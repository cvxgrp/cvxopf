"""Serial search and physical verification of one immutable receipt per case."""

import argparse
from dataclasses import asdict
from fractions import Fraction as F
from pathlib import Path
from time import perf_counter_ns

from ..az_certificate import run as lab
from ..canonical_recovery import compare
from ..device_substitution import run as storage
from ..device_transfer import transfer
from ..inventory_changes import run as prior
from . import cases, chain, physical, search


def config():
    return dict(
        inputs=[
            dict(case=asdict(a), step=str(h), shuffle=s) for a, h, s in cases.inputs()
        ],
        seed=cases.SEED,
        depth=search.separator.DEPTH,
        max_power=search.separator.MAX_POWER,
        step=str(chain.canonical.STEP),
        grid=physical.GRID,
        gap=str(physical.GAP),
        policy="positive gain, release least nonpositive, 4T",
        solver=None,
    )


def metadata():
    m = prior.metadata()
    for k in ("cases", "reference_tol"):
        del m[k]
    m.update(config())
    for path in (
        __file__,
        cases.__file__,
        chain.__file__,
        physical.__file__,
        search.__file__,
    ):
        p = Path(path).resolve()
        m["sources"][str(p.relative_to(lab.ROOT))] = lab.digest(p)
    return m


def calculate(a, h, shuffle, seed):
    K = cases.graph(a)
    start = perf_counter_ns()
    y, path, work, stop = search.recover(K, h)
    ns = perf_counter_ns() - start
    result = dict(
        graph=transfer.fingerprint(K),
        path=path,
        work=work,
        stop=stop,
        original_ns=ns,
        permuted=None,
        proof=None,
    )
    if shuffle:
        G, idx = compare.shuffle(K, seed)
        start = perf_counter_ns()
        z, other, counts, state = search.recover(G, h)
        duration = perf_counter_ns() - start
        if z is not None:
            z = [z[idx[i]] for i in range(len(z))]
        assert (z, other, counts, state) == (y, path, work, stop)
        result["permuted"] = dict(
            graph=transfer.fingerprint(G),
            ns=duration,
            mapped=transfer.fingerprint(
                [None if z is None else list(map(str, z)), other, counts, state]
            ),
        )
    if y is not None:
        point = physical.witness(a, y)
        L, U = physical.bounds(a, K, y, point)
        result["proof"] = dict(
            eta=list(map(str, y)), point=point, lower=str(L), upper=str(U)
        )
    return result


def check(spec, seed, result):
    a, h, shuffle = spec
    K = cases.graph(a)
    assert result["graph"] == transfer.fingerprint(K) and result["original_ns"] > 0
    path, work, stop = (result[k] for k in ("path", "work", "stop"))
    assert stop in {"candidate", "no_progress", "cycle", "budget", "adjacent_step"}
    g = physical.check_trace(a, h, path, work, stop)
    proof = result["proof"]
    if shuffle:
        G, _ = compare.shuffle(K, seed)
        ctrl = result["permuted"]
        assert ctrl["graph"] == transfer.fingerprint(G) and ctrl["ns"] > 0
        assert ctrl["mapped"] == transfer.fingerprint(
            [proof and proof["eta"], path, work, stop]
        )
    else:
        assert result["permuted"] is None
    if stop != "candidate":
        assert proof is None
        return stop, None, []
    T = len(a.p)
    y = list(map(F, proof["eta"]))
    assert y[1 : T + 1] == g
    L, U = physical.bounds(a, K, y, proof["point"])
    assert L == F(proof["lower"]) and U == F(proof["upper"])
    released = [
        physical.margin(a, proof["point"], U - L, abs(r["release"]))
        for r in path
        if r["release"]
    ]
    return ("verified" if U - L <= physical.GAP else "wide_gap"), U - L, released


def folder(batch):
    return lab.LAB / "results" / f"long_breakpoints_{batch:03d}"


def process(root, mode):
    specs = list(cases.inputs())
    setup = root / "setup.json"
    meta = metadata()
    if mode == "run":
        root.mkdir(parents=True)
        lab.publish(setup, meta)
    else:
        before = lab.read(setup)
        for k in ("start", "revision", "local"):
            meta[k] = before[k]
        if lab.raw(meta) != lab.raw(before):
            raise ValueError("changed execution inputs or settings")
    pin = lab.digest(setup)
    refs = []
    for i, spec in enumerate(specs):
        a, h, shuffle = spec
        path = root / (a.name + ".json")
        seed = cases.SEED + i
        if path.exists() or mode == "verify":
            receipt = lab.read(path)
            d = receipt["data"]
            assert (
                transfer.fingerprint(d) == receipt["digest"]
                and d["setup"] == pin
                and d["name"] == a.name
            )
            status, gap, _ = check(spec, seed, d["result"])
        else:
            print("start", a.name, flush=True)
            result = calculate(a, h, shuffle, seed)
            status, gap, _ = check(spec, seed, result)
            d = dict(name=a.name, setup=pin, result=result)
            lab.publish(path, dict(data=d, digest=transfer.fingerprint(d)))
        refs.append(dict(case=a.name, digest=lab.digest(path)))
        r = d["result"]
        print(
            f"{i + 1}/{len(specs)}",
            a.name,
            status,
            r["work"],
            "gap",
            None if gap is None else float(gap),
            "seconds",
            round(r["original_ns"] / 1e9, 3),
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
