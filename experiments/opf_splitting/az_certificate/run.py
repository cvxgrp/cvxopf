"""Serial, restartable postprocessing of a single archived Arizona trajectory."""

import argparse
from datetime import datetime, timezone
from fractions import Fraction as F
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import sys
from time import perf_counter
from uuid import uuid4
import numpy as np
import scipy

from . import inputs, prices, support, upper, voltage

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
ROOT = LAB.parents[1]


def utc():
    return datetime.now(timezone.utc).isoformat()


def raw(obj):
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def publish(path, obj):
    blob = raw(obj)
    if path.suffix == ".gz":
        blob = gzip.compress(blob, compresslevel=1, mtime=0)
    part = path.with_name(path.name + "." + uuid4().hex + ".part")
    with part.open("xb") as stream:
        stream.write(blob)
        stream.flush()
        os.fsync(stream.fileno())
    os.link(part, path)
    part.unlink()


def read(path):
    blob = path.read_bytes()
    return json.loads(gzip.decompress(blob) if path.suffix == ".gz" else blob)


def identity(a):
    variables = (
        "OPENBLAS_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "OMP_NUM_THREADS",
        "RAYON_NUM_THREADS",
    )
    threads = {k: os.environ.get(k) for k in variables}
    if set(threads.values()) != {"1"} or not __debug__:
        raise ValueError("Require single-threaded run with assertions enabled")
    source = [
        HERE / k
        for k in (
            "inputs.py",
            "prices.py",
            "support.py",
            "voltage.py",
            "upper.py",
            "run.py",
        )
    ]
    source += [LAB / "certificate" / k for k in ("az_gram.py", "arizona.py")]
    source += list((ROOT / "experiments/gridsfm_arizona").glob("*.py"))
    source += [ROOT / "src/cvxopf" / k for k in ("network.py", "storage_lossy.py")]
    folder = a.study.root / a.arm
    return dict(
        name=a.name,
        arm=a.arm,
        hours=a.hours,
        arrays=a.arrays,
        artifacts=a.artifacts,
        prior={k: digest(folder / k) for k in ("result.json", "supervision.json")},
        model=a.request["identity"]["models"]["16h"],
        obj=a.obj,
        network_sha256=sha256(a.Y.tobytes()).hexdigest(),
        capacities=a.caps.tolist(),
        throughput=a.study.throughput,
        lossy=a.study.lossy,
        cyclic=a.study.cyclic,
        source={str(p.relative_to(ROOT)): digest(p) for p in source},
        python=sys.version,
        platform=platform.platform(),
        threads=threads,
        numpy=np.__version__,
        scipy=scipy.__version__,
    )


def prove(a, t, xs):
    p, q, d, residual = prices.fit(a, t)
    gram = voltage.check(a, p, q, d)
    base = support.conventional(a, t, p, q)
    try:
        proof = upper.hour(a, t, xs[t])
    except (ValueError, RuntimeError) as exc:
        proof = dict(failure=repr(exc))
    return dict(
        p=p.tolist(),
        q=q.tolist(),
        d=d.tolist(),
        residual=residual,
        conventional=str(base),
        gram=gram,
        proof=proof,
    )


def bound_display(x, up=True, units=10**6):
    return (-(-x * units // 1) if up else x * units // 1) / units


def summarize(a, rows, bill, shift, gamma=None):
    energy, g = support.storage(a, np.asarray([r["p"] for r in rows]), gamma)
    lower = energy + sum(F(r["conventional"]) + F(r["gram"]["lower"]) for r in rows)
    failed = {
        str(t): r["proof"]["failure"]
        for t, r in enumerate(rows)
        if "failure" in r["proof"]
    }
    out = dict(
        archived=a.obj,
        lower=str(lower),
        lower_usd=bound_display(lower, False),
        storage_lower=str(energy),
        storage_upper=str(bill),
        gamma=g,
        missing=failed,
        max_battery_change_mw=shift,
        repair_usd=sum(r["gram"]["repair_cost"] for r in rows),
        max_fit_residual=max(r["residual"] for r in rows),
        hour_seconds=sum(r["seconds"] for r in rows),
    )
    if not failed:
        high = bill + sum(F(r["proof"]["upper"]) for r in rows)
        if not 0 < lower <= high:
            raise ValueError("inconsistent global bounds")
        keys = (
            "p_change_pu",
            "q_change_pu",
            "voltage_rectangular_change_pu",
            "coordinate_radius",
            "contraction",
            "thermal_squared_ratio",
            "interface_abs_pu",
        )
        out.update(
            upper=str(high),
            upper_usd=bound_display(high),
            gap_usd=bound_display(high - lower),
            gap_ppm=bound_display((high - lower) * 10**6 / lower),
            maxima={k: max(r["proof"][k] for r in rows) for k in keys},
        )
    return out


def hours(path, setup, resume, compute):
    path.mkdir(exist_ok=resume)
    header = path / "setup.json"
    if not header.exists():
        publish(header, setup)
    if read(header) != setup:
        raise ValueError("identity mismatch")
    token = sha256(raw(setup)).hexdigest()
    rows = []
    hashes = {}
    for t, h in enumerate(setup["hours"]):
        name = f"hour-{t:03}"
        target = path / (name + ".json.gz")
        if not target.exists():
            k = len(list(path.glob(name + ".*.start")))
            prefix = name + f".{k:03}"
            start = perf_counter()
            publish(path / (prefix + ".start"), dict(utc=utc(), setup=token, t=t))
            try:
                info = compute(t)
                publish(
                    target,
                    dict(
                        t=t,
                        utc=h,
                        setup=token,
                        attempt=k,
                        seconds=perf_counter() - start,
                        **info,
                    ),
                )
            except BaseException as exc:
                publish(
                    path / (prefix + ".failure"),
                    dict(error=repr(exc), seconds=perf_counter() - start),
                )
                raise
        row = read(target)
        if (row["t"], row["utc"], row["setup"]) != (t, h, token):
            raise ValueError("invalid hour binding")
        rows.append(row)
        hashes[target.name] = digest(target)
        if t % 12 == 11 or "failure" in row["proof"]:
            print(
                t + 1,
                "/",
                len(setup["hours"]),
                "hours;",
                sum("failure" in r["proof"] for r in rows),
                "unverified",
                flush=True,
            )
    return rows, hashes


def execute(a, path, resume=False, verify=False):
    setup = identity(a)
    xs, bill, shift = support.schedule(a)
    result = path / "summary.json"
    if verify and not result.is_file():
        raise ValueError("verification needs a completed record")

    def compute(t):
        if verify:
            raise ValueError("missing verification record")
        return prove(a, t, xs)

    rows, hashes = hours(path, setup, resume or verify, compute)
    gamma = None
    if verify:
        gamma = read(result)["gamma"]
        for t, r in enumerate(rows):
            p, q, d = [np.array(r[k]) for k in ("p", "q", "d")]
            gr = voltage.verify(a, p, q, d, r["gram"]["columns"])
            if (
                gr["lower"] != r["gram"]["lower"]
                or str(support.conventional(a, t, p, q)) != r["conventional"]
            ):
                raise ValueError("lower replay failed")
            if "failure" in r["proof"] or upper.hour(a, t, xs[t]) != r["proof"]:
                raise ValueError("upper replay failed")
    summary = summarize(a, rows, bill, shift, gamma)
    summary.update(hours=hashes, setup=sha256(raw(setup)).hexdigest())
    if setup != identity(a):
        raise ValueError("changed inputs")
    if result.exists():
        if read(result) != summary:
            raise ValueError("mismatched summary")
    else:
        publish(result, summary)
    print(
        a.name,
        a.arm,
        {
            k: v
            for k, v in summary.items()
            if k
            not in (
                "gamma",
                "hours",
                "lower",
                "upper",
                "storage_lower",
                "storage_upper",
            )
        },
        flush=True,
    )
    if summary["missing"]:
        raise ValueError("partial record; no total upper")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("batch")
    cli.add_argument("study", choices=inputs.STUDIES)
    cli.add_argument("arm")
    cli.add_argument("--resume", action="store_true")
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not re.fullmatch("[a-z0-9_]+", args.batch):
        cli.error("use a local batch label")
    data = inputs.load(args.study, args.arm)
    execute(
        data,
        LAB / "results" / f"az_{args.batch}_{data.name}_{data.arm}",
        args.resume,
        args.verify,
    )
