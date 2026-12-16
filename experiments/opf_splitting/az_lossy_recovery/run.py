"""Matched Week004/005 device comparison. One serial, immutable receipt per battery."""

import argparse
from dataclasses import asdict
from fractions import Fraction as F
from pathlib import Path
import subprocess
import os
from time import perf_counter_ns

import cvxpy as cp

from ..az_certificate import run as lab, support
from ..block_recovery import split
from ..canonical_recovery import compare
from ..device_substitution.run import compare_or_publish
from ..device_transfer import transfer
from ..az_recovery import physical as ideal, run as baseline
from . import archive, physical, recovery

ARMS = baseline.ARMS
SEED = baseline.SEED
control = baseline.control


def config(proof_hash):
    paths = [
        Path(p)
        for p in (
            __file__,
            ideal.__file__,
            baseline.__file__,
            physical.__file__,
            recovery.__file__,
            archive.__file__,
            split.__file__,
            compare.__file__,
            transfer.__file__,
            support.__file__,
            lab.__file__,
        )
    ]
    return dict(
        proof_sha=proof_hash,
        cvxpy=cp.__version__,
        seed=SEED,
        lp="scipy.optimize.linprog highs, threads=1, other defaults",
        algorithm="discounted greatest violation (earliest); empty seam enumeration for cycles; least prices",
        mkl_threads=os.environ.get("MKL_NUM_THREADS"),
        versions=lab.digest(lab.ROOT / "uv.lock"),
        sources={str(p.relative_to(lab.ROOT)): lab.digest(p) for p in paths},
    )


def calculate(a, fresh):
    clock = perf_counter_ns
    start = clock()
    K = physical.graph(a)
    build = clock()
    y, g, e, trace = recovery.recover(K)
    recovered = clock()
    G, rows = compare.shuffle(K, SEED + a.unit)
    z, gg, ee, decisions = recovery.recover(G)
    assert ([z[rows[i]] for i in range(len(y))], gg, ee, decisions) == (y, g, e, trace)
    shuffled = clock()
    # No analytical gamma, network primal, or LP result reaches recover().
    fit = fresh()
    end = clock()
    return dict(
        graph=transfer.fingerprint(K),
        permuted=transfer.fingerprint(G),
        proof=dict(
            eta=list(map(str, y)),
            gamma=list(map(str, g)),
            energy=list(map(str, e)),
            trace=trace,
        ),
        fresh_lp=fit,
        ns=dict(
            build=build - start,
            recovery=recovered - build,
            shuffle_control=shuffled - recovered,
            fresh_lp=end - shuffled,
        ),
    )


def verify(a, archived, r):
    K = physical.graph(a)
    assert transfer.fingerprint(K) == r["graph"]
    G, idx = compare.shuffle(K, SEED + a.unit)
    assert transfer.fingerprint(G) == r["permuted"]
    proof = r["proof"]
    optimum, diagnostic = physical.audit(a, K, proof)
    y = list(map(F, proof["eta"]))
    permuted = [None] * len(y)
    for i, v in enumerate(y):
        permuted[idx[i]] = v
    assert split.check(G, permuted) == optimum
    prices = [list(map(F, g)) for g in (archived, r["fresh_lp"], proof["gamma"])]
    values = [physical.lower(a, g) for g in prices]
    assert max(values) == values[-1] == optimum
    return dict(
        unit=a.unit,
        bus_index=a.bus_index,
        **diagnostic,
        support=dict(zip(ARMS, map(str, values), strict=True)),
        shortfall_usd=dict(
            zip(ARMS, [float(optimum - v) for v in values], strict=True)
        ),
        ns=r["ns"],
    )


def collect(root, mode, settings, fleet, old, fresh):
    setup = root / "setup.json"
    if mode == "run":
        root.mkdir(parents=True)
    if not setup.exists() and mode != "verify":

        def git(*args):
            return subprocess.check_output(
                ["git", *args], cwd=lab.ROOT, text=True
            ).strip()

        lab.publish(
            setup,
            dict(
                config=settings,
                start=lab.utc(),
                revision=git("rev-parse", "HEAD"),
                local=git("status", "--short"),
            ),
        )
    if lab.read(setup)["config"] != settings:
        raise ValueError("changed settings or sources")
    pin = lab.digest(setup)
    records = []
    for k, (a, prior) in enumerate(zip(fleet, old, strict=True)):
        path = root / f"unit-{a.unit:03d}.json.gz"
        binding = dict(
            unit=a.unit,
            setup=pin,
            inputs=transfer.fingerprint(asdict(a)),
            archived=transfer.fingerprint(prior),
        )
        if not path.exists() and mode != "verify":
            print("start", a.unit, flush=True)
            count = len(list(root.glob(f"unit-{a.unit:03d}-*.start")))
            prefix = f"unit-{a.unit:03d}-{count:03d}"
            lab.publish(
                root / (prefix + ".start"), dict(binding=binding, utc=lab.utc())
            )
            start = perf_counter_ns()
            try:
                result = calculate(a, lambda: fresh(k, a))
                verify(a, prior, r=result)
            except BaseException as exc:
                lab.publish(
                    root / (prefix + ".stop"),
                    dict(
                        binding=binding,
                        error=repr(exc),
                        elapsed_ns=perf_counter_ns() - start,
                    ),
                )
                raise
            lab.publish(
                path,
                dict(
                    binding=binding,
                    attempt=count,
                    result=result,
                    sha256=transfer.fingerprint(result),
                ),
            )
        r = lab.read(path)
        if r["binding"] != binding or r["sha256"] != transfer.fingerprint(r["result"]):
            raise ValueError("wrong unit or altered proposal")
        report = verify(a, prior, r["result"])
        records.append((r["result"], dict(report, receipt=lab.digest(path))))
        print(
            f"{k + 1}/{len(fleet)} verified",
            a.unit,
            report["shortfall_usd"],
            flush=True,
        )
    return pin, records


def comparison(data, prices, old, proof, records):
    fixed, upper = F(proof["fixed_lower"]), F(proof["upper"])
    results, reports = zip(*records, strict=True)
    fleet = list(physical.fleet(data, prices))
    totals = {}
    for arm, proposal in zip(
        ARMS,
        (old, [r["fresh_lp"] for r in results], [r["proof"]["gamma"] for r in results]),
        strict=True,
    ):
        exact = sum(F(r["support"][arm]) for r in reports)
        # Prior API casts every gamma through float. Quantify this projection
        # separately rather than losing the rational graph result.
        projected = [[float(F(v)) for v in g] for g in proposal]
        legacy, _ = support.storage(data, prices, projected)
        assert legacy == sum(
            physical.lower(a, list(map(F, g)))
            for a, g in zip(fleet, projected, strict=True)
        )
        if arm != "automatic":
            assert legacy == exact
        lower = fixed + exact
        assert 0 < lower <= upper
        if arm == "archived":
            assert lower == F(proof["archived"])
        totals[arm] = dict(
            storage=str(exact),
            lower=str(lower),
            upper=str(upper),
            lower_usd=lab.bound_display(lower, False),
            upper_usd=lab.bound_display(upper),
            width_usd=lab.bound_display(upper - lower),
            gain_usd=float(lower - F(proof["archived"])),
            binary64_projection_loss_usd=float(exact - legacy),
        )
    return dict(
        arms=totals,
        units=list(reports),
        ns={k: sum(r["ns"][k] for r in reports) for k in reports[0]["ns"]},
    )


def process(mode, week, batch, proof_batch):
    root = lab.LAB / "results" / f"az_lossy_{week}_{batch:03d}"
    if mode == "verify" and not (root / "summary.json").exists():
        raise ValueError("need completed batch")
    data, p, old, proof, source = archive.replay(week, proof_batch, "verify")
    fleet = list(physical.fleet(data, p))
    assert tuple(a.unit for a in fleet) == archive.inputs.dm.BATTERY_IDS
    settings = config(source)
    pin, records = collect(
        root, mode, settings, fleet, old, lambda k, a: control(data, k, a)
    )
    summary = dict(setup=pin, **comparison(data, p, old, proof, records))
    assert config(source) == settings
    print(
        "summary", compare_or_publish(root / "summary.json", summary, mode != "verify")
    )
    for arm, r in summary["arms"].items():
        print(arm, {k: v for k, v in r.items() if k.endswith("usd")})
    print("phase ns", summary["ns"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "resume", "verify"])
    parser.add_argument("week", type=int, choices=archive.PINS)
    parser.add_argument("batch", type=int)
    parser.add_argument("--proof-batch", type=int, default=1)
    args = parser.parse_args()
    process(args.mode, args.week, args.batch, args.proof_batch)
