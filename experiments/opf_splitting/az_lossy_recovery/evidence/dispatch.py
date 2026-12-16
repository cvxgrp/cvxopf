"""Compare priced-device witnesses to the feasible AC upper's batteries. No solves."""

from dataclasses import asdict
from fractions import Fraction as F
from math import fsum

import numpy as np

from .. import archive, physical
from . import replay


def pair(x, y):
    assert (x.study.cyclic, y.study.cyclic) == (False, True)
    for key in ("arm", "M", "T", "hours", "arrays", "limit", "ref"):
        assert getattr(x, key) == getattr(y, key), key
    for key in (
        "Y",
        "bat",
        "buses",
        "pmin",
        "pmax",
        "qmin",
        "qmax",
        "pd",
        "qd",
        "iface",
        "angmin",
        "angmax",
        "cost",
        "rate",
        "caps",
    ):
        assert np.array_equal(getattr(x, key), getattr(y, key)), key
    for k in ("models", "ids", "reactors", "fleet", "battery_losses"):
        assert x.request["identity"][k] == y.request["identity"][k]
    assert archive.support.factors(x) == archive.support.factors(y)


def check(data, prices, proof, week):
    book = replay.read_book(week)
    assert (
        book["fixed_lower"] == proof["fixed_lower"] and book["upper"] == proof["upper"]
    )
    pu, bill, _ = archive.support.schedule(data)
    diffs, states, losses = [], [], []
    value = bill
    for k, (a, row) in enumerate(
        zip(physical.fleet(data, prices), book["fleet"], strict=True)
    ):
        assert archive.lab.raw(asdict(a)) == archive.lab.raw(row["inputs"])
        y = list(map(F, row["result"]["proof"]["energy"]))
        original = [100 * x[k] for x in pu]
        rho, alpha, beta = map(F, (a.rho, a.alpha, a.beta))
        cap = F(a.capacity)
        half = cap / 2
        # Re-enter the contracted upper schedule at the same initial state.
        # The cyclic upper is not presumed to start at exactly zero.
        start = min(cap, max(F(0), F(float(data.energy[0, k]))))
        e0 = half + (start - half) * F(999999999, 10**9) if a.cyclic else half
        e = e0
        margin = F(0)
        for t, (price, v) in enumerate(zip(a.prices, original, strict=True)):
            x = rho * y[t] - y[t + 1]
            u = x / (beta if x > 0 else alpha)
            diffs.append((abs(v - u), a.unit, t, v, u))
            states.append((abs(e - y[t]), a.unit, t, e, y[t]))
            margin += F(0.01) * (abs(v) - abs(u)) - F(price) * (v - u)
            value -= F(price) * v
            e = rho * e - v * (beta if v > 0 else alpha)
            assert 0 <= e <= cap
        assert e == e0 and margin >= 0
        losses.append(margin)
    arm = book["summary"]["arms"]["automatic"]
    assert sum(losses) == value - F(arm["storage"]) <= F(arm["upper"]) - F(arm["lower"])
    print("week", week, "priced shortfall ($)", float(sum(losses)))
    for name, rows in (("MW interval", diffs), ("MWh boundary (unique times)", states)):
        peak, u, t, ac, local = max(rows)
        print(
            name,
            "max",
            float(peak),
            "unit",
            u,
            "index",
            t,
            "AC upper",
            float(ac),
            "local",
            float(local),
            "mean abs",
            fsum(float(d[0]) for d in rows) / len(rows),
            "count >1",
            sum(d[0] > 1 for d in rows),
        )
    print(
        "maximum aggregate net deviation (MW)",
        max(
            abs(fsum(float(v - u) for _, _, _, v, u in diffs[t :: data.T]))
            for t in range(data.T)
        ),
    )


if __name__ == "__main__":
    records = [archive.replay(week, 1, "verify") for week in (4, 5)]
    pair(records[0][0], records[1][0])
    for week, (data, prices, _, proof, _) in enumerate(records, 4):
        check(data, prices, proof, week)
