"""One serial batch of independent CVXPY support-dual proposals and checks."""

import argparse
from collections import Counter, defaultdict
import fcntl
from fractions import Fraction as F
import importlib.metadata as md
import os
from pathlib import Path
import subprocess
from time import perf_counter
from types import SimpleNamespace

from ..az_certificate import run as lab
from ..device_dual import run as dual
from ..device_transfer import run as previous, transfer
from . import devices, fixed

HERE = Path(__file__).resolve().parent


def identity():
    meta = dual.identity()
    if set(meta["threads"].values()) != {"1"} or not __debug__:
        raise ValueError("single-thread settings and assertions required")
    for key in ("probes", "base", "proof", "numerical"):
        del meta[key]
    meta["versions"]["pandas"] = md.version("pandas")
    meta.update(
        inputs=fixed.PINS,
        cases=list(fixed.CASES),
        leaf_prices=fixed.LEAF,
        split="one-hour, gamma priced once; leaf Q chord",
        grid=fixed.GRID,
    )
    # Pin this lab's numerical dependencies, excluding downstream analysis.
    paths = [HERE / name for name in ("devices.py", "fixed.py", "run.py")]
    paths += [
        lab.LAB / "oracle.py",
        lab.ROOT / "tests/socp_matched.py",
        lab.ROOT / "experiments/numerical_preparation/fixture.py",
    ]
    for folder in (
        "device_transfer",
        "networks",
        "certificate",
        "trust",
        "correction",
        "adaptive",
        "az_certificate",
    ):
        paths.extend(
            p for p in (lab.LAB / folder).glob("*.py") if not p.name.startswith("test_")
        )
    for path in paths:
        meta["sources"][str(path.relative_to(lab.ROOT))] = lab.digest(path)
    meta["local"] = subprocess.check_output(
        [
            "git",
            "status",
            "--short",
            "--",
            "src/cvxopf",
            str(lab.LAB),
            "tests/socp_matched.py",
            "experiments/numerical_preparation/fixture.py",
        ],
        cwd=lab.ROOT,
        text=True,
    ).strip()
    return meta


def checked(b, problem, ref, record):
    (_, _, K), mapping, offset, charge = problem
    if record["graph"] != transfer.fingerprint(K) or record["name"] != b.key:
        raise ValueError("wrong graph or price")
    out = dict(
        name=b.key,
        family=b.family,
        status=record["solve"]["status"],
        reference=str(ref),
        offset=str(offset),
        conversion=str(charge),
        coefficients=mapping[3],
    )
    if "eta" not in record or out["status"] not in ("optimal", "optimal_inaccurate"):
        return dict(out, failure="unsuccessful proposal")
    y = transfer.make_feasible(K, record["eta"])
    result = transfer.bound(K, mapping, y)
    delta = max(abs(i - F(j)) for i, j in zip(y, record["eta"], strict=True))
    value = F(result["lower"]) + offset - charge
    if value > ref:
        return dict(out, failure="analytical cross-check", support=result)
    return dict(
        out,
        support=result,
        projection=float(delta),
        value=str(value),
        loss=str(ref - value),
    )


def proposal(path, setup, name, b, write):
    tic = perf_counter()
    problem = devices.model(b)
    build = perf_counter() - tic
    if write and not path.exists():
        raw = previous.propose(SimpleNamespace(name=b.key), problem[0])
        lab.publish(
            path,
            dict(raw, setup=setup, case=name, build_seconds=build, published=lab.utc()),
        )
    raw = lab.read(path)
    if raw["case"] != name or raw["setup"] != setup:
        raise ValueError("wrong batch or fixture")
    return problem, raw


def checked_case(root, setup, name, record, write):
    old, upper, hours = fixed.frozen(name, record)
    rows = []
    proof = []
    by_family = defaultdict(F)
    new = F(0)
    for hour in hours:
        values = []
        for b, ref in zip(hour.blocks, hour.controls, strict=True):
            path = root / f"{name}-{len(rows):03d}.json.gz"
            problem, raw = proposal(path, setup, name, b, write)
            entry = checked(b, problem, ref, raw)
            rows.append(dict(entry, proposal=lab.digest(path)))
            if "value" in entry:
                values.append(F(entry["value"]))
                by_family[b.family] += F(entry["loss"])
        hourly = None
        if len(values) == len(hour.blocks):
            hourly = hour.lower(values)
            new += hourly
        proof.append(
            dict(
                network=str(hour.network),
                endpoint=str(hour.endpoint),
                leaf_price=hour.leaf_price,
                old=str(hour.lower(hour.controls)),
                new=None if hourly is None else str(hourly),
            )
        )
    count = sum("value" in r for r in rows)
    summary = dict(
        case=name,
        source=record["source"],
        identity=record["identity"],
        prices=transfer.fingerprint(record["prices"]),
        total=len(rows),
        checked=count,
        status=dict(Counter(r["status"] for r in rows)),
        old=str(old),
        upper=str(upper),
        original_ppm=float(10**6 * (upper - old) / old),
        complete=count == len(rows),
    )
    if summary["complete"]:
        assert 0 < new <= old <= upper
        summary.update(
            lower=str(new),
            width=float(upper - new),
            ppm=float(10**6 * (upper - new) / new),
            loss=float(old - new),
            family={k: float(v) for k, v in by_family.items()},
        )
        assert abs(old - new - sum(by_family.values())) < F(len(hours), fixed.GRID)
    return dict(summary=summary, setup=setup, hours=proof, rows=rows)


def compare_or_publish(path, payload, write):
    if write and not path.exists():
        lab.publish(path, payload)
    if lab.read(path) != payload:
        raise ValueError(f"nonreproducible {path.name}")
    return lab.digest(path)


def process(root, mode):
    data = fixed.archive()
    header = identity()
    setup = root / "setup.json"
    write = mode != "verify"
    if mode == "run":
        root.mkdir(parents=True)
        lab.publish(setup, header)
    else:
        before = lab.read(setup)
        for key in ("revision", "start", "local"):
            header[key] = before[key]
        if write and lab.raw(header) != lab.raw(before):
            raise ValueError("changed inputs or execution settings")
        if before["inputs"] != fixed.PINS:
            raise ValueError("wrong reference")
    digest = lab.digest(setup)
    cases = []
    for name in fixed.CASES:
        receipt = checked_case(root, digest, name, data[name], write)
        pin = compare_or_publish(root / f"{name}.check.json", receipt, write)
        row = receipt["summary"]
        cases.append(dict(row, check=pin))
        print(
            name,
            f"{row['checked']}/{row['total']} checked",
            row["original_ppm"],
            "->",
            row.get("ppm", "inconclusive"),
            "ppm",
            flush=True,
        )
    summary = dict(setup=digest, rows=cases)
    compare_or_publish(root / "summary.json", summary, write)
    return summary


def folder(batch):
    return lab.LAB / "results" / f"device_substitution_{batch:03d}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "resume", "verify"))
    parser.add_argument("batch", type=int)
    args = parser.parse_args()
    root = folder(args.batch)
    # One short, in-process serial job; lock across run/resume.
    root.parent.mkdir(exist_ok=True)
    with (root.parent / (root.name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            rows = process(root, args.mode)["rows"]
        except BaseException as exc:
            if (
                args.mode != "verify"
                and (root / "setup.json").exists()
                and not isinstance(exc, FileExistsError)
            ):
                lab.publish(
                    root / f"stop-{os.getpid()}-{lab.utc()}.json",
                    dict(reason=repr(exc)),
                )
            raise
        if not all(row["complete"] for row in rows):
            raise SystemExit("inconclusive: see retained failures")


if __name__ == "__main__":
    main()
