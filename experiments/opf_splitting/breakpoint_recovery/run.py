"""Serial breakpoint comparison with one immutable receipt per paired case."""

import argparse
from fractions import Fraction as F
from pathlib import Path
from time import perf_counter_ns

from ..az_certificate import run as lab
from ..canonical_recovery import compare
from ..device_substitution import run as storage
from ..device_transfer import transfer
from ..inventory_changes import cases, run as baseline
from ..inventory_changes.evidence import replay
from . import adaptive, audit

PIN = "d020533d72d71f6b75c7015215236d89dca9280e28df62fc60f6e3199283ac31"


def config():
    return dict(
        baseline.config(),
        reference=PIN,
        probe_step=str(adaptive.STEP),
        probe_tol=str(audit.PROBE_TOL),
        method="largest strict improvement; no release",
    )


def metadata():
    meta = baseline.metadata()
    meta.update(config())
    for file in (__file__, adaptive.__file__, audit.__file__, replay.__file__):
        path = Path(file).resolve()
        meta["sources"][str(path.relative_to(lab.ROOT))] = lab.digest(path)
    return meta


def reference():
    if lab.digest(replay.BOOK) != PIN:
        raise ValueError("different exhaustive reference")
    return lab.read(replay.BOOK)["cases"]


def calculate(a, i):
    K = cases.graph(a)
    seed = baseline.SEED + i
    row = dict(name=a.name, graph=transfer.fingerprint(K), seed=seed)
    elapsed = {}
    for mode in baseline.LAYOUTS:
        G, idx = (
            (K, range(K["shape"][0]))
            if mode == "original"
            else compare.shuffle(K, seed)
        )
        start = perf_counter_ns()
        eta, states, work = adaptive.recover(G)
        elapsed[mode] = perf_counter_ns() - start
        y = [eta[idx[k]] for k in range(len(eta))]
        row[mode] = dict(
            work=work,
            trace=audit.encode(states, idx),
            full=baseline.record(a, K, y, False),
        )
    return row, elapsed


def folder(batch):
    return lab.LAB / "results" / f"breakpoint_recovery_{batch:03d}"


def validate(a, i, ref, pin, data):
    assert data["setup"] == pin
    assert set(data["ns"]) == set(baseline.LAYOUTS) and min(data["ns"].values()) > 0
    return audit.check(a, data["result"], ref["result"], i)


def process(root, mode):
    if not __debug__:
        raise ValueError("assertions required")
    inputs, refs = baseline.inputs(), reference()
    setup = root / "setup.json"
    meta = metadata()
    if mode == "run":
        root.mkdir(parents=True)
        lab.publish(setup, meta)
    else:
        before = lab.read(setup)
        for key in ("start", "revision", "local"):
            meta[key] = before[key]
        if lab.raw(meta) != lab.raw(before):
            raise ValueError("different source, inputs or settings")
    pin = lab.digest(setup)
    results = []
    for i, (a, ref) in enumerate(zip(inputs, refs, strict=True)):
        path = root / (a.name + ".json")
        if path.exists() or mode == "verify":
            receipt = lab.read(path)
            data = receipt["data"]
            assert transfer.fingerprint(data) == receipt["digest"]
            status = validate(a, i, ref, pin, data)
        else:
            print("recovering", a.name, flush=True)
            row, ns = calculate(a, i)
            data = dict(setup=pin, result=row, ns=ns)
            status = validate(a, i, ref, pin, data)
            lab.publish(path, dict(data=data, digest=transfer.fingerprint(data)))
        results.append(dict(case=a.name, digest=lab.digest(path)))
        m = data["result"]["original"]
        gap = F(m["full"]["upper"]) - F(m["full"]["lower"])
        print(
            f"{i + 1}/{len(inputs)}",
            a.name,
            status,
            [x["selected"] for x in m["trace"][:-1]],
            "spans",
            m["work"]["spans"],
            "gap",
            float(gap),
            flush=True,
        )
    storage.compare_or_publish(
        root / "summary.json", dict(setup=pin, cases=results), mode != "verify"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "resume", "verify"))
    parser.add_argument("batch", type=int)
    args = parser.parse_args()
    process(folder(args.batch), args.mode)
