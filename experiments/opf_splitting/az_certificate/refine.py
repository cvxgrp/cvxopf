"""One additional voltage-face proposal for the three throughput variants."""

import argparse
from fractions import Fraction as F
from pathlib import Path

from . import inputs, run, support, prices, voltage, overview


def replace(a, base, folder):
    t = 160
    p, q, d, r = prices.fit(a, t, 1.0e-7)
    v = voltage.check(a, p, q, d)
    if v["lower"] != voltage.verify(a, p, q, d, v["columns"])["lower"]:
        raise ValueError("Gram mismatch")
    row = dict(
        t=t,
        p=p.tolist(),
        q=q.tolist(),
        d=d.tolist(),
        residual=r,
        gram=v,
        conventional=str(support.conventional(a, t, p, q)),
    )
    entries = [run.read(folder / f"hour-{i:03}.json.gz") for i in range(a.T)]
    entries[t].update(row)
    _, bill, shift = support.schedule(a)
    alt = run.summarize(a, entries, bill, shift, base["gamma"])
    if base["upper"] != alt["upper"]:
        raise ValueError("upper changed")
    return dict(
        parent=run.digest(folder / "summary.json"),
        program=run.digest(Path(__file__)),
        proposal=row,
        lower=alt["lower"],
        storage_lower=alt["storage_lower"],
        upper=alt["upper"],
        lower_usd=alt["lower_usd"],
        gap_usd=alt["gap_usd"],
        gap_ppm=alt["gap_ppm"],
        prefer_alternate=F(alt["lower"]) > F(base["lower"]),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", default="001")
    args = parser.parse_args()
    best = []
    for name in ("week003", "week004", "week005"):
        a = inputs.load(name, "short")
        folder = run.LAB / "results" / f"az_{args.batch}_{name}_short"
        base = overview.inspect(folder, True)
        updated = replace(a, base, folder)
        record = folder.with_name(folder.name + "_refit160.json.gz")
        if not record.exists():
            run.publish(record, updated)
        if run.read(record) != updated:
            raise ValueError("replay mismatch")
        best.append(updated if updated["prefer_alternate"] else base)
        print(
            name,
            updated["prefer_alternate"],
            updated["lower_usd"],
            updated["gap_usd"],
            updated["gap_ppm"],
            run.digest(record),
            flush=True,
        )
    for j in (0, 2):
        low, high = overview.compare(best[1], best[j])
        print(
            "loss premium" if not j else "cyclic savings",
            run.bound_display(low, False),
            run.bound_display(high),
        )


if __name__ == "__main__":
    main()
