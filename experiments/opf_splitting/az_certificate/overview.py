"""Audit retained lower witnesses without price fitting. Compare global optima."""

import argparse
import csv
from fractions import Fraction as F
from hashlib import sha256

import numpy as np

from . import inputs, run, support, voltage

PAIRS = {
    "day, longer duration": ("day001_short", "day001_long"),
    "week, longer duration": ("week001_short", "week001_long"),
    "week, longer #75 only": ("week002_short", "week002_long"),
    "week, loss premium": ("week004_short", "week003_short"),
    "week, cyclic savings": ("week004_short", "week005_short"),
}


def compare(x, y):
    """Global optima of x and y differ by an amount in this interval."""
    return (F(x["lower"]) - F(y["upper"]), F(x["upper"]) - F(y["lower"]))


def inspect(folder, verify=False):
    a = run.read(folder / "setup.json")
    rec = run.read(folder / "summary.json")
    if rec["missing"] or rec["setup"] != sha256(run.raw(a)).hexdigest():
        raise ValueError("partial or mismatched certificate")
    if verify:
        data = inputs.load(a["name"], a["arm"])
        if a != run.identity(data):
            raise ValueError("different inputs")
        _, bill, shift = support.schedule(data)
    rows = []
    for t, h in enumerate(a["hours"]):
        path = folder / f"hour-{t:03}.json.gz"
        if rec["hours"][path.name] != run.digest(path):
            raise ValueError("altered receipt")
        row = run.read(path)
        if (row["setup"], row["utc"], row["t"]) != (rec["setup"], h, t):
            raise ValueError("misaligned hour")
        if verify:
            p, q, d = [np.array(row[k]) for k in ("p", "q", "d")]
            gram = voltage.verify(data, p, q, d, row["gram"]["columns"])
            if (
                gram["lower"] != row["gram"]["lower"]
                or str(support.conventional(data, t, p, q)) != row["conventional"]
            ):
                raise ValueError("invalid lower witness")
        rows.append(row)
    if len(rec["hours"]) != len(rows):
        raise ValueError("wrong receipt count")
    if verify:
        saved = {k: v for k, v in rec.items() if k not in ("hours", "setup")}
        if saved != run.summarize(data, rows, bill, shift, rec["gamma"]):
            raise ValueError("summary disagrees with witnesses")
    return rec


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-lower", action="store_true")
    parser.add_argument("--batch", default="001")
    parser.add_argument(
        "--write-csv",
        action="store_true",
        help="exclusively create bounds.csv after lower replay",
    )
    args = parser.parse_args()
    records = {}
    compact = []
    print(
        "case, hours, lower, upper, width ($), ppm, max changes (MW, MVAr), proof seconds, summary SHA256"
    )
    for name, h in inputs.STUDIES.items():
        for arm in ("short", "long") if name == "week001" else h.arms:
            key = f"{name}_{arm}"
            folder = run.LAB / "results" / f"az_{args.batch}_{key}"
            s = inspect(folder, args.verify_lower or args.write_csv)
            a = run.read(folder / "setup.json")
            if (name, arm) != (a["name"], a["arm"]):
                raise ValueError("wrong study")
            records[key] = s
            m = s["maxima"]
            compact.append(
                dict(
                    case=key,
                    hours=len(s["hours"]),
                    archived_usd=s["archived"],
                    **{
                        k: s[k]
                        for k in (
                            "lower_usd",
                            "upper_usd",
                            "gap_usd",
                            "gap_ppm",
                            "repair_usd",
                            "hour_seconds",
                        )
                    },
                    **m,
                    point_sha256=a["artifacts"]["point.json.gz"],
                    request_sha256=a["artifacts"]["request.json"],
                    setup_sha256=s["setup"],
                    summary_sha256=run.digest(folder / "summary.json"),
                )
            )
            print(
                key,
                len(s["hours"]),
                s["lower_usd"],
                s["upper_usd"],
                s["gap_usd"],
                s["gap_ppm"],
                f"{m['p_change_pu'] * 100:.4g}",
                f"{m['q_change_pu'] * 100:.4g}",
                round(s["hour_seconds"], 2),
                run.digest(folder / "summary.json"),
                flush=True,
            )
    for label, (x, y) in PAIRS.items():
        lo, hi = compare(records[x], records[y])
        print(label, run.bound_display(lo, False), run.bound_display(hi))
    if args.write_csv:
        with (run.HERE / "bounds.csv").open("x", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(compact[0]), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(compact)


if __name__ == "__main__":
    main()
