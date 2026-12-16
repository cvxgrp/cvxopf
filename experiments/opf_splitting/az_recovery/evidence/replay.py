"""Exact physical proof with the standard library. AC network and upper are inputs."""

import gzip
import json
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path

BOOK = Path(__file__).with_name("witnesses.json.gz")
BOOK_SHA = "16260c3f8fdf0f3deea99b6930edfdd6a7c25ca6171aaaaf52279b9d496240fc"
SUMMARY = "5217c1238e1aad0f1f328edda44f98f6f37ed4a46e187ab2ff3620ebc90fbba6"
FEE = F(0.01)


def check(unit):
    a, r = unit["inputs"], unit["result"]
    proof = r["proof"]
    p = list(map(F, a["prices"]))
    e = list(map(F, proof["energy"]))
    g = list(map(F, proof["gamma"]))
    cap, rate = F(a["capacity"]), 100 * F(a["rating_pu"])
    assert len(p) == len(g) == 168 and len(e) == 169
    assert e[0] == e[-1] == cap / 2 and 0 <= min(e) <= max(e) <= cap
    x = [s - t for s, t in zip(e, e[1:])]
    assert max(map(abs, x)) <= rate
    cost = sum(FEE * abs(v) - price * v for v, price in zip(x, p, strict=True))

    def loss(prices):
        # Difference between realized and least attainable Lagrangian term
        # at each box, using the independent feasible trajectory.
        assert len(prices) == len(p)
        gaps = []
        for price, v, h in zip(p, x, prices, strict=True):

            def term(u):
                return FEE * abs(u) + (h - price) * u

            gaps.append(term(v) - min(term(-rate), term(0), term(rate)))
        for k in range(1, len(p)):
            slope = prices[k - 1] - prices[k]
            gaps.append(e[k] * slope - min(0, cap * slope))
        assert min(gaps) >= 0
        return sum(gaps)

    assert loss(g) == 0
    # An alternative price vector: choose high local supporting slopes
    # then propagate the upper limits through the chain of inequalities.
    ceiling = max(p) + FEE
    other = [
        ceiling if v == -rate else price + FEE if v <= 0 else price - FEE
        for price, v in zip(p, x, strict=True)
    ]
    for k in range(1, len(p)):
        if e[k] < cap:
            other[k] = min(other[k - 1], other[k])
    for k in reversed(range(1, len(p))):
        if e[k] > 0:
            other[k - 1] = min(other[k - 1], other[k])
    assert loss(other) == 0
    # Each optimal path has the same state at any nonzero price jump.
    # Where real power is unique, propagate known states in both directions.
    pinned = {0, len(p)} | {i for i in range(1, len(p)) if g[i] != g[i - 1]}
    unique = [abs(price - h) != FEE for price, h in zip(p, g, strict=True)]
    for k in range(len(p)):
        if unique[k] and k in pinned:
            pinned.add(k + 1)
    for k in reversed(range(len(p))):
        if unique[k] and k + 1 in pinned:
            pinned.add(k)
    fresh = list(map(F, r["fresh_lp"]))
    old = list(map(F, unit["archived"]))
    width = [abs(v - w) for v, w in zip(g, other, strict=True)]
    return dict(
        archived=cost - loss(old), fresh_lp=cost - loss(fresh), automatic=cost
    ), dict(
        different=sum(bool(w) for w in width),
        at_least_cent=sum(w >= F(1, 100) for w in width),
        max_difference=float(max(width)),
        pinned=len(pinned),
        kinks=unique.count(False),
        changed=sum(u != v for u, v in zip(old, fresh, strict=True)),
        fresh_difference=float(max(abs(u - v) for u, v in zip(g, fresh, strict=True))),
    )


def verify(book):
    assert __debug__ and book["summary_sha"] == SUMMARY
    summary = book["summary"]
    assert (
        sha256(
            json.dumps(summary, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        == SUMMARY
    )
    fixed, upper = F(book["fixed_lower"]), F(book["upper"])
    totals = dict.fromkeys(summary["arms"], fixed)
    stats = []
    assert len(book["fleet"]) == 12
    for unit, ref in zip(book["fleet"], summary["units"], strict=True):
        values, s = check(unit)
        a = unit["inputs"]
        assert (a["unit"], a["bus_index"]) == (ref["unit"], ref["bus_index"])
        assert values == {k: F(v) for k, v in ref["support"].items()}
        stats.append(s)
        for k, v in values.items():
            totals[k] += v
    for arm, L in totals.items():
        rec = summary["arms"][arm]
        assert L == F(rec["lower"]) and L <= upper == F(rec["upper"])
        print(arm, "width ($)", float(upper - L))
    for k in stats[0]:
        print(
            k,
            (max if k in {"max_difference", "fresh_difference"} else sum)(
                s[k] for s in stats
            ),
        )
    print("devices with alternative prices", sum(s["different"] > 0 for s in stats))
    return stats


def read_book():
    if not __debug__:
        raise RuntimeError("requires assertions")
    content = BOOK.read_bytes()
    assert sha256(content).hexdigest() == BOOK_SHA
    return json.loads(gzip.decompress(content))


if __name__ == "__main__":
    verify(read_book())
