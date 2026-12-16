"""One serial, resumable device-transfer batch. No OPF solves."""

import argparse
from dataclasses import asdict
from fractions import Fraction as F
from pathlib import Path
import subprocess
from time import perf_counter
import tracemalloc

import numpy as np

from ..az_certificate import run as lab
from ..device_dual import cones, run as prior
from . import fixtures, transfer

HERE = Path(__file__).resolve().parent
BOOK = prior.HERE / "evidence" / "witnesses.json"
BOOK_SHA = "a3a60a5210d8e6ae5af9ffac5adcdf43be8481b382b3ae7f7ebda93b823face1"
CAP = 100


def identity():
    meta = prior.identity()
    if set(meta["threads"].values()) != {"1"} or not __debug__:
        raise ValueError("single-threaded settings and assertions required")
    for k in ("base", "numerical", "proof"):
        del meta[k]
    meta.update(
        probes=[asdict(a) for a in fixtures.CASES],
        dense_cap=CAP,
        tolerance="1/10000 per short probe or per hour for T >= 24",
        prior_sha=lab.digest(BOOK),
    )
    if meta["prior_sha"] != BOOK_SHA:
        raise ValueError("prior witness identity")
    for p in HERE.glob("*.py"):
        meta["sources"][str(p.relative_to(lab.ROOT))] = lab.digest(p)
    meta["local_transfer"] = subprocess.check_output(
        ["git", "status", "--short", "--", str(HERE)], cwd=lab.ROOT, text=True
    ).strip()
    return meta


def measured(fn, stats, phase):
    if stats is None:
        return fn()
    tic = perf_counter()
    result = fn()
    seconds = perf_counter() - tic
    tracemalloc.start()
    try:
        second = fn()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert result == second
    stats[phase] = dict(seconds=seconds, peak_traced_bytes=peak)
    return result


def graph(a):
    h, w = transfer.native(a)
    K = transfer.extract(h, w)
    if a.name in fixtures.OLD:
        saved = next(row for row in lab.read(BOOK)["records"] if row["name"] == a.name)
        if saved["lift_hash"] != transfer.fingerprint(cones.lift(h, w)):
            raise ValueError("prior graph drift")
    return h, w, K


def propose(a, model):
    h, w, K = model
    tic = perf_counter()
    problem, eta = cones.witness_problem(h, w, K)
    status = prior.solve(problem, -1)
    data = dict(
        name=a.name,
        graph=transfer.fingerprint(K),
        solve=status,
        proposal_seconds=perf_counter() - tic,
    )
    if eta.value is not None and np.isfinite(eta.value).all():
        data["eta"] = eta.value.tolist()
    return data


def evaluate(a, model, record, stats=None):
    h, w, K = model
    if record["name"] != a.name or record["graph"] != transfer.fingerprint(K):
        raise ValueError("wrong proposal")
    mapping = measured(lambda: transfer.align(a, K), stats, "mapping")
    ref = measured(lambda: fixtures.reference(a), stats, "reference")
    n = len(a.p)
    tol = F(n if n >= 24 else 1, 10000)
    out = dict(
        name=a.name,
        intervals=n,
        shape=K["shape"],
        nnz=len(K["data"]),
        reference=str(ref),
        coefficients=mapping[3],
        tolerance=str(tol),
        status=record["solve"]["status"],
        qualified=False,
    )
    if "eta" not in record:
        return dict(out, failure="no finite proposal")
    values = record["eta"]

    def sparse():
        y = transfer.make_feasible(K, values)
        correction = max(abs(x - F(v)) for x, v in zip(y, values, strict=True))
        return dict(transfer.bound(K, mapping, y), projection=float(correction))

    def score(result):
        gap = ref - F(result["lower"])
        return dict(result, gap=float(gap), passed=0 <= gap <= tol)

    out["sparse"] = score(measured(sparse, stats, "sparse"))
    out["qualified"] = out["sparse"]["passed"]
    if K["shape"][1] <= CAP:
        try:
            out["dense"] = score(
                measured(
                    lambda: transfer.repaired(h, w, K, mapping, values), stats, "dense"
                )
            )
        except ValueError as e:
            out["dense"] = dict(failure=str(e))
    else:
        out["dense"] = dict(skipped="column cap")
    return out


def process(root, mode):
    header = identity()
    setup = root / "setup.json"
    if mode == "run":
        root.mkdir()
        lab.publish(setup, header)
    else:
        before = lab.read(setup)
        for k in ("revision", "start", "local", "local_transfer"):
            header[k] = before[k]
        if lab.raw(header) != lab.raw(before):
            raise ValueError("changed inputs, settings or execution sources")
    checks = []
    setup_hash = lab.digest(setup)
    for a in fixtures.CASES:
        tic = perf_counter()
        model = graph(a)
        build = perf_counter() - tic
        path = root / (a.name + ".json.gz")
        proof = root / (a.name + ".check.json")
        if not path.exists() and mode != "verify":
            print("propose", a.name, flush=True)
            lab.publish(
                path,
                dict(
                    propose(a, model),
                    setup=setup_hash,
                    build_seconds=build,
                    published=lab.utc(),
                ),
            )
        row = lab.read(path)
        if row["setup"] != setup_hash:
            raise ValueError("wrong proposal batch")
        new = not proof.exists() and mode != "verify"
        timing = {} if new else None
        info = evaluate(a, model, row, timing)
        payload = dict(proposal=lab.digest(path), result=info)
        if new:
            lab.publish(proof, dict(payload, timing=timing))
        saved = lab.read(proof)
        saved.pop("timing")
        if saved != payload:
            raise ValueError("proof replay mismatch")
        checks.append(dict(info, check=lab.digest(proof)))
        print(
            a.name,
            info["status"],
            info.get("sparse", {}).get("gap"),
            f"{sum(v['qualified'] for v in checks)}/{len(checks)} qualified",
            flush=True,
        )
    result = root / "summary.json"
    payload = dict(setup=setup_hash, rows=checks)
    if not result.exists() and mode != "verify":
        lab.publish(result, payload)
    if lab.read(result) != payload:
        raise ValueError("batch summary mismatch")
    return all(r["qualified"] for r in checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "resume", "verify"])
    parser.add_argument("batch", type=int)
    args = parser.parse_args()
    if args.batch < 1:
        parser.error("positive batch number required")
    folder = lab.LAB / "results" / f"device_transfer_{args.batch:03d}"
    raise SystemExit(0 if process(folder, args.mode) else 1)
