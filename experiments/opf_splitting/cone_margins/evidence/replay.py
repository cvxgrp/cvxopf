"""Portable generator witnesses. Check physical bounds with no solve or repair."""

import argparse
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
from statistics import median

from ...az_certificate import run as lab
from ...device_substitution import devices, fixed
from ...device_substitution.evidence import diagnose
from .. import run

BOOK = Path(__file__).with_name("witnesses.json")


def compact(root):
    cases = []
    for receipt in run.batch(root, "verify"):
        name = receipt["case"]
        checks = lab.read(root / f"{name}.json")
        assert lab.digest(root / f"{name}.json") == receipt["sha"]
        arms = {}
        for arm in run.ARMS:
            records = []
            for i, row in enumerate(checks["records"][arm]):
                path = root / f"{name}-{i:03d}-{arm}.json.gz"
                raw = lab.read(path)
                assert lab.digest(path) == row["sha"]
                # Only changed entries need a second (pre-projection) coordinate.
                changed = {
                    str(j): v
                    for j, (v, y) in enumerate(zip(raw["eta"], row["eta"], strict=True))
                    if F(v) != F(y)
                }
                records.append(
                    dict(
                        name=row["name"],
                        eta=row["eta"],
                        raw=changed,
                        status=row["status"],
                        margin=row["margin"],
                        graph=row["graph"],
                        lower=row["value"],
                    )
                )
            arms[arm] = dict(lower=checks["scores"][arm]["lower"], records=records)
        cases.append(dict(case=name, arms=arms))
    setup = lab.read(root / "setup.json")
    assert run.transfer.fingerprint(setup) == lab.read(root / "summary.json")["setup"]
    return dict(execution=setup, summary=lab.digest(root / "summary.json"), cases=cases)


def audit_generator(b, control, row, mu, counts, costs):
    assert row["margin"] == mu
    # The analytical point is used only in this decomposition.
    # components also calls base.direct to verify the lower bound on
    # the entire physical box, independently of the runner charge.
    terms, _ = diagnose.components(b, control, row)
    costs.update(terms)
    (_, _, K), (emitted, _, lift, _), _, _ = devices.model(b)
    (indices,) = K["soc"]
    i, *tail = indices
    assert set(row["raw"]) <= {str(i)}
    y = list(map(F, row["eta"]))
    old = F(row["raw"].get(str(i), row["eta"][i]))
    norm2 = sum(y[j] ** 2 for j in tail)

    def meets(gap):
        a = old - F(gap)
        return a >= 0 and a * a >= norm2

    if row["raw"]:
        assert not meets(0) and y[i] > old
        # Stored projected head is the first outward step on the 80-bit grid.
        scale = 1 << 80
        assert (scale * y[i]).denominator == 1 and (y[i] - F(1, scale)) ** 2 <= norm2
    counts.update(
        total=1,
        projected=int(not meets(0)),
        met=int(meets(mu)),
        inaccurate=int(row["status"] == "optimal_inaccurate"),
    )
    # Diagnostic only: which coordinate dominates the stationarity charge?
    _, r = run.transfer.residual(emitted, K["direction"], y)
    charges = [max(lo * v, hi * v) for v, (lo, hi) in zip(r, lift.bounds, strict=True)]
    col = charges.index(max(charges))
    return F(row["lower"]), (col, float(r[col]), float(charges[col]))


def verify(book):
    _, cases, mean = run.reference()
    setup = book["execution"]
    assert setup["reference"] == run.PIN and setup["mean"] == mean
    assert setup["arms"] == list(run.ARMS) and setup["orthant"] == 1e-7
    stats = {arm: Counter() for arm in run.ARMS}
    costs = {arm: Counter() for arm in run.ARMS}
    contributions = {arm: [] for arm in run.ARMS}
    widths = {arm: [] for arm in ("reference", *run.ARMS)}
    for (name, (c, hours)), test in zip(cases.items(), book["cases"], strict=True):
        assert name == test["case"] and set(test["arms"]) == set(run.ARMS)
        upper = F(c["upper"])

        def ppm(lower):
            return 10**6 * (upper - lower) / lower

        widths["reference"].append(ppm(F(c["lower"])))
        for arm in run.ARMS:
            gens = test["arms"][arm]
            j = k = 0
            new = F(0)
            for hour in hours:
                value = hour.network + hour.endpoint
                for block, control in zip(hour.blocks, hour.controls, strict=True):
                    old = c["records"][j]
                    assert old["name"] == block.key
                    j += 1
                    if block.family != "generators":
                        value += F(old["lower"])  # verified in run.reference
                        continue
                    r = gens["records"][k]
                    assert r["graph"] == old["graph"]
                    mu = {"scaled": run.scaled(block), "uniform": mean, "zero": 0.0}[
                        arm
                    ]
                    lower, detail = audit_generator(
                        block, control, r, mu, stats[arm], costs[arm]
                    )
                    stats[arm]["improved"] += int(lower > F(old["lower"]))
                    contributions[arm].append(
                        (float(control - lower), name, block.key, detail)
                    )
                    value += lower
                    k += 1
                new += F((value * fixed.GRID).__floor__(), fixed.GRID)
            assert len(gens["records"]) == k and len(c["records"]) == j
            assert 0 < new == F(gens["lower"]) <= F(c["old"]) <= upper
            widths[arm].append(ppm(new))
        print(name, *[fixed.original.digits(w[-1], 6) for w in widths.values()])
    for arm, v in widths.items():
        print(arm, "median", float(median(v)), "max", float(max(v)))
        if arm in stats:
            print(
                "Largest losses: value, case, block, (column, residual, charge)",
                sorted(contributions[arm], reverse=True)[:2],
            )
            print(
                stats[arm],
                "loss",
                float(costs[arm].total()),
                {k: float(w) for k, w in costs[arm].items()},
            )
    return widths, stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-batch", type=int)
    args = parser.parse_args()
    data = (
        lab.read(BOOK)
        if args.export_batch is None
        else compact(run.folder(args.export_batch))
    )
    verify(data)
    if args.export_batch is not None:
        lab.publish(BOOK, data)
