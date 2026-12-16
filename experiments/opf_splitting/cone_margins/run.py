"""Generator proposal-only margin comparison at fixed network certificates."""

import argparse
from collections import Counter
import fcntl
from fractions import Fraction as F
from math import fsum
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import cvxpy as cp
import numpy as np

from ..az_certificate import run as lab
from ..device_dual import cones, run as dual
from ..device_substitution import devices, fixed, run as old
from ..device_substitution.evidence import replay as base
from ..device_transfer import transfer

HERE = Path(__file__).resolve().parent
PIN = "e011c94dc448e3fcc66ed26c13984ae9180b7b8344e6ead7c818efe59b3a9a89"
ARMS = ("scaled", "uniform", "zero")


def scaled(block):
    assert block.family == "generators"
    u = block.unit
    return cones.MARGIN / (1 + max(float(u.p_min_mw) ** 2, float(u.p_max_mw) ** 2))


def reference():
    """Recheck the published physical brackets before using any stored support."""
    if lab.digest(base.BOOK) != PIN or not __debug__:
        raise ValueError("need pinned substitution and assertions")
    book = lab.read(base.BOOK)
    base.replay(book)
    archive = fixed.archive()
    cases = {}
    margins = []
    for case in book["cases"]:
        name = case["case"]
        _, _, hours = fixed.frozen(name, archive[name])
        cases[name] = (case, hours)
        margins.extend(
            scaled(b) for h in hours for b in h.blocks if b.family == "generators"
        )
    assert len(margins) == 102
    return book["execution"], cases, fsum(margins) / len(margins)


def identity(prior, mean):
    meta = old.identity()
    varying = {"revision", "start", "local"}
    for k in meta.keys() - varying:
        if lab.raw(meta[k]) != lab.raw(prior[k]):
            raise ValueError(f"baseline differs: {k}")
    meta.update(
        reference=PIN,
        arms=list(ARMS),
        mean=mean,
        orthant=meta.pop("margin"),
        rule="generator SOC margin = orthant / (1 + max(Pmin^2, Pmax^2)) or mean or zero",
    )
    meta["sources"][str(Path(__file__).resolve().relative_to(lab.ROOT))] = lab.digest(
        Path(__file__)
    )
    meta["sources"][str(Path(base.__file__).relative_to(lab.ROOT))] = lab.digest(
        Path(base.__file__)
    )
    return meta


def witness(model, margin):
    h, w, K = model
    ((head, *tail),) = K["soc"]
    # The canonicalizer reads the original cone from h, not from the
    # margin index list. Append one shifted cone, just as in the baseline.
    problem, eta = cones.witness_problem(h, w, {**K, "soc": []})
    extra = cp.SOC(eta[head] - margin, eta[tail])
    return cp.Problem(problem.objective, [*problem.constraints, extra]), eta


def propose(model, margin):
    start = perf_counter()
    problem, eta = witness(model, margin)
    stats = dual.solve(problem, -1)
    out = dict(
        solve=stats, proposal_seconds=perf_counter() - start, published=lab.utc()
    )
    if eta.value is not None and np.isfinite(eta.value).all():
        out["eta"] = eta.value.tolist()
    return out


def contains(K, y, mu):
    ((i, *tail),) = K["soc"]
    a = y[i] - F(mu)
    return a >= 0 and a * a >= sum(y[j] ** 2 for j in tail)


def trial(path, bindings, problem, write):
    if write and not path.exists():
        lab.publish(path, dict(**bindings, **propose(problem[0], bindings["margin"])))
    record = lab.read(path)
    if any(record[k] != v for k, v in bindings.items()):
        raise ValueError("proposal identity drift")
    return record


def grade(b, ref, problem, raw):
    result = old.checked(b, problem, ref, raw)
    if "failure" in result:
        return result
    K = problem[0][2]
    y = list(map(F, raw["eta"]))
    projected = transfer.make_feasible(K, y)
    eta = [
        val if F(val) == u else str(u)
        for val, u in zip(raw["eta"], projected, strict=True)
    ]
    return dict(
        result,
        graph=raw["graph"],
        margin=raw["margin"],
        eta=eta,
        meets_margin=contains(K, y, raw["margin"]),
        raw_soc=contains(K, y, 0),
        raw_orthant=all(y[i] >= 0 for i in K["nonneg"]),
    )


def summarize(case, hours, checks):
    counts = Counter(r["status"] for r in checks)
    good = sum("value" in r for r in checks)
    summary = dict(status=dict(counts), total=len(checks), checked=good)
    if good != len(checks):
        return summary
    updated = {r["name"]: r for r in checks}
    assert len(updated) == len(checks)
    lower = F(0)
    prior = iter(case["records"])
    for h in hours:
        values = []
        for b in h.blocks:
            baseline = next(prior)
            assert b.key == baseline["name"]
            if b.family == "generators":
                row = updated.pop(b.key)
                assert row["graph"] == baseline["graph"]
                values.append(F(row["value"]))
            else:
                values.append(F(baseline["lower"]))
        lower += h.lower(values)
    assert not updated and next(prior, None) is None
    upper = F(case["upper"])
    assert 0 < lower <= F(case["old"]) <= upper
    return dict(
        summary,
        lower=str(lower),
        ppm=float(10**6 * (upper - lower) / lower),
        increase=float(lower - F(case["lower"])),
        met=sum(r["meets_margin"] for r in checks),
        projected=sum(r["projection"] > 0 for r in checks),
    )


def batch(root, mode):
    prior, cases, mean = reference()
    write = mode != "verify"
    setup = root / "setup.json"
    if mode == "run":
        meta = identity(prior, mean)
        root.mkdir()
        lab.publish(setup, meta)
    else:
        before = lab.read(setup)
        if before["reference"] != PIN or before["mean"] != mean:
            raise ValueError("changed reference")
        if write:
            meta = identity(prior, mean)
            for key in ("start", "revision", "local"):
                meta[key] = before[key]
            if lab.raw(meta) != lab.raw(before):
                raise ValueError("execution settings changed")
    digest = lab.digest(setup)
    rows = []
    for name, (case, hours) in cases.items():
        records = {arm: [] for arm in ARMS}
        for hour in hours:
            for b, ref in zip(hour.blocks, hour.controls, strict=True):
                if b.family != "generators":
                    continue
                problem = devices.model(b)
                graph = transfer.fingerprint(problem[0][2])
                for arm, mu in zip(ARMS, (scaled(b), mean, 0.0), strict=True):
                    path = root / f"{name}-{len(records[arm]):03d}-{arm}.json.gz"
                    bindings = dict(
                        case=name,
                        setup=digest,
                        name=b.key,
                        arm=arm,
                        margin=mu,
                        graph=graph,
                    )
                    raw = trial(path, bindings, problem, write)
                    score = grade(b, ref, problem, raw)
                    records[arm].append(dict(score, sha=lab.digest(path)))
        scores = {a: summarize(case, hours, r) for a, r in records.items()}
        receipt = dict(setup=digest, case=name, scores=scores, records=records)
        pin = old.compare_or_publish(root / f"{name}.json", receipt, write)
        rows.append(dict(case=name, sha=pin, scores=scores))
        print(
            name,
            {a: (s["checked"], s.get("ppm")) for a, s in scores.items()},
            flush=True,
        )
    old.compare_or_publish(root / "summary.json", dict(setup=digest, rows=rows), write)
    return rows


def folder(n):
    return lab.LAB / "results" / f"cone_margins_{n:03d}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "resume", "verify"))
    parser.add_argument("batch", type=int)
    args = parser.parse_args()
    root = folder(args.batch)
    root.parent.mkdir(exist_ok=True)
    with (root.parent / (root.name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            rows = batch(root, args.mode)
        except BaseException as error:
            if (
                args.mode != "verify"
                and (root / "setup.json").exists()
                and not isinstance(error, FileExistsError)
            ):
                lab.publish(
                    root / f"stop-{uuid4().hex}.json",
                    dict(at=lab.utc(), reason=repr(error)),
                )
            raise
    if any("lower" not in row for case in rows for row in case["scores"].values()):
        raise SystemExit("Inconclusive case-arm: retained without retry")


if __name__ == "__main__":
    main()
