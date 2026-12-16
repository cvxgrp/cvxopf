"""Exact, solver-free Arizona battery checks. The network bound and upper are inputs."""

import gzip
import json
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path

SUMMARY = {
    4: "2c130cb0bf01fa82685aca85199a47a86ae84716b47d1dc0cd20d5bceaf637ae",
    5: "6999172b3a25a39ecd068ab33aebf475ed3f6c285575650325c360830bdb6078",
}
SHA = {
    4: "b86645f47231e7f05d8799693ade4ff862e12bc08b0db4a13cb029b625983c24",
    5: "7b76e10e122b784bef5944eb68bd7217686409fcb4e98e222ad9ed0ce61a7a90",
}
ARMS = ("archived", "fresh_lp", "automatic")
FEE = F(0.01)  # Preserve the exact binary64 coefficient.


def pinned_states(slopes, unique, cyclic):
    """Sufficient uniqueness test using the automatic witness's minimizing faces."""
    n = len(unique)
    # The two endpoint coordinates represent one state in either study.
    pinned = {t for t, slope in enumerate(slopes) if slope}
    if not cyclic or all(unique):
        # With all powers fixed, cyclic closure pins E0 since rho**n < 1.
        pinned.add(0)
    # Unique power transmits a known state in either direction (rho > 0).
    todo = list(pinned)
    while todo:
        t = todo.pop()
        for i, neighbor in ((t - 1, (t - 1) % n), (t, (t + 1) % n)):
            if unique[i] and neighbor not in pinned:
                pinned.add(neighbor)
                todo.append(neighbor)
    return len(pinned) + (0 in pinned)  # Include the repeated final coordinate.


def check(unit):
    a, r = unit["inputs"], unit["result"]
    p = list(map(F, a["prices"]))
    proof = r["proof"]
    e = list(map(F, proof["energy"]))
    g = list(map(F, proof["gamma"]))
    old, fresh = list(map(F, unit["archived"])), list(map(F, r["fresh_lp"]))
    cap, rate = F(a["capacity"]), 100 * F(a["rating_pu"])
    rho, alpha, beta = F(a["rho"]), F(a["alpha"]), F(a["beta"])
    assert 0 < rho < 1 and 0 < alpha < beta and min(cap, rate) > 0
    assert len(p) == 168 and len(e) == 169
    assert 0 <= min(e) <= max(e) <= cap
    assert e[0] == e[-1] and (a["cyclic"] or 2 * e[0] == cap)

    # Produce one feasible gross schedule from the energy path, in MW at 1 h.
    charge = discharge = cost = F(0)
    powers = []
    for start, end, price in zip(e[:-1], e[1:], p, strict=True):
        x = rho * start - end
        c, d = max(0, -x / alpha), max(0, x / beta)
        assert end == rho * start + alpha * c - beta * d
        assert abs(d - c) <= rate
        powers.append((c, d))
        charge += c
        discharge += d
        cost += FEE * (c + d) - price * (d - c)

    def support(h):
        """Subtract each exact box's nonnegative Lagrangian slack from primal cost."""
        assert len(h) == len(p) and min(h) >= 0
        loss = F(0)
        unique = []
        for price, z, (c, d) in zip(p, h, powers, strict=True):
            buy, sell = FEE + price - alpha * z, FEE - price + beta * z
            # No gross boxes: overlap can grow without bound at fixed net MW.
            # Strictly positive slope puts every minimizer at zero overlap.
            assert buy + sell == 2 * FEE + (beta - alpha) * z > 0
            vertices = (0, rate * buy, rate * sell)
            least = min(vertices)
            unique.append(vertices.count(least) == 1)
            gap = c * buy + d * sell - least
            assert gap >= 0
            loss += gap
        # E_0=E_T contributes one box, not two. Its slack is identically
        # zero in Week004 because its level is prescribed there.
        slopes = [h[t - 1] - rho * z for t, z in enumerate(h)]
        for t, slope in enumerate(slopes):
            if t or a["cyclic"]:
                gap = e[t] * slope - min(0, cap * slope)
                assert gap >= 0
                loss += gap
        return cost - loss, slopes, unique

    optimum, slopes, unique = support(g)
    assert optimum == cost
    # Look for genuinely different *exact* supporting prices, distinct from
    # floating differences vs HiGHS. The finite cap on full-charge hours is
    # just a choice of witness. Verify it against the same full support.
    ceiling = max(g) + 1
    alt = [
        ceiling if c == rate else (price - FEE) / beta if d else (price + FEE) / alpha
        for price, (c, d) in zip(p, powers, strict=True)
    ]
    boundaries = range(0 if a["cyclic"] else 1, len(p))
    for _ in range(len(p) + 1):
        before = alt.copy()
        for t in boundaries:
            if e[t] < cap:
                alt[t] = min(alt[t], alt[t - 1] / rho)
        for t in reversed(boundaries):
            if e[t] > 0:
                alt[t - 1] = min(alt[t - 1], rho * alt[t])
        if before == alt:
            break
    assert support(alt)[0] == cost
    spans = [z - y for y, z in zip(g, alt, strict=True)]
    assert min(spans) >= 0
    values = dict(archived=support(old)[0], fresh_lp=support(fresh)[0], automatic=cost)
    differences = [abs(u - v) for u, v in zip(g, fresh, strict=True)]
    return values, dict(
        pinned=pinned_states(slopes, unique, a["cyclic"]),
        alternate=sum(v > 0 for v in spans),
        alternate_cent=sum(v >= F(1, 100) for v in spans),
        max_span=float(max(spans)),
        zero_wrap=slopes[0] == 0,
        kinks=unique.count(False),
        changed=sum(u != v for u, v in zip(old, fresh, strict=True)),
        different=sum(bool(v) for v in differences),
        at_least_cent=sum(v >= F(1, 100) for v in differences),
        max_difference=float(max(differences)),
        charge_mwh=float(charge),
        discharge_mwh=float(discharge),
        throughput_mwh=float(charge + discharge),
    )


def verify(book):
    if not __debug__:
        raise RuntimeError("requires assertions")
    week, summary = book["week"], book["summary"]
    raw = json.dumps(summary, sort_keys=True, allow_nan=False, separators=(",", ":"))
    assert sha256(raw.encode()).hexdigest() == book["summary_sha"] == SUMMARY[week]
    fixed, upper = F(book["fixed_lower"]), F(book["upper"])
    totals = dict.fromkeys(ARMS, F(0))
    stats = []
    assert totals.keys() == summary["arms"].keys()
    assert len(book["fleet"]) == len({u["unit"] for u in summary["units"]}) == 12
    for unit, ref in zip(book["fleet"], summary["units"], strict=True):
        a = unit["inputs"]
        assert a["cyclic"] is (week == 5)
        assert (a["unit"], a["bus_index"]) == (ref["unit"], ref["bus_index"])
        values, s = check(unit)
        assert values == {k: F(v) for k, v in ref["support"].items()}
        assert s["throughput_mwh"] == ref["throughput_mwh"]
        stats.append(s)
        for k, v in values.items():
            totals[k] += v
    for arm, storage in totals.items():
        rec = summary["arms"][arm]
        lower = fixed + storage
        assert storage == F(rec["storage"])
        assert 0 < lower == F(rec["lower"]) <= upper == F(rec["upper"])
        assert floor(lower * 10**6) / 10**6 == rec["lower_usd"]
        assert ceil(upper * 10**6) / 10**6 == rec["upper_usd"]
        assert ceil((upper - lower) * 10**6) / 10**6 == rec["width_usd"]
        print(f"Week{week:03d}", arm, "width ($)", float(upper - lower))
    for k in stats[0]:
        print(k, (max if k.startswith("max_") else sum)(s[k] for s in stats))
    print("devices with alternative prices", sum(s["alternate"] > 0 for s in stats))
    return stats


def read_book(week):
    if not __debug__:
        raise RuntimeError("requires assertions")
    content = Path(__file__).with_name(f"week{week:03d}.json.gz").read_bytes()
    assert sha256(content).hexdigest() == SHA[week]
    book = json.loads(gzip.decompress(content))
    assert book["week"] == week
    return book


def difference(fixed, cyclic, arm):
    """Outward bounds, computed before rounding either weekly interval."""
    assert fixed["week"] == 4 and cyclic["week"] == 5
    a, b = (book["summary"]["arms"][arm] for book in (fixed, cyclic))
    lo = F(a["lower"]) - F(b["upper"])
    hi = F(a["upper"]) - F(b["lower"])
    return floor(lo * 10**6) / 10**6, ceil(hi * 10**6) / 10**6


if __name__ == "__main__":
    books = [read_book(w) for w in (4, 5)]
    for item in books:
        verify(item)
    for arm in ARMS:
        print("Week004 - Week005 ($)", arm, difference(*books, arm))
