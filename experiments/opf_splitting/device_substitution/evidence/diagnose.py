"""Explain generator shortfalls at the analytical minimizers; no new proposals."""

from collections import Counter
from fractions import Fraction as F

from ...az_certificate import run as lab
from .. import devices, fixed
from . import replay


def components(block, control, record):
    """Exact decomposition of old value minus new lower bound at original P*, Q*."""
    lower = replay.direct(block, record)
    (_, _, K), (_, rows, L, _), offset, charge = devices.model(block)
    u = block.unit
    c0, c1, c2 = map(F, u.cost_coeffs)
    p = min(F(u.p_max_mw), max(F(u.p_min_mw), (block.p - c1) / (2 * (c2 - block.leaf))))
    q = max(
        map(F, (u.q_min_mvar, u.q_max_mvar)),
        key=lambda v: block.q * v + block.leaf * v * v,
    )
    assert control == c0 + (
        c1 - block.p
    ) * p + c2 * p * p - block.q * q - block.leaf * (p * p + q * q)
    priced, _, _ = devices.priced(block)
    cost = c0 + c1 * p + F(priced.gen.cost_coeffs[2]) * p * p
    x = [p, q, cost, p / 100, q / 100, p * p]
    assert all(lo <= v <= hi for v, (lo, hi) in zip(x, L.bounds, strict=True))
    s = [sum(a * (1 if i == -1 else x[i]) for i, a in r.items()) for r in rows]
    assert not any(s[: len(L.eq)]) and all(s[i] >= 0 for i in K["nonneg"])
    ((h, j, k),) = K["soc"]
    assert (s[h], s[j], s[k]) == (1 + p * p, p * p - 1, 2 * p)
    y = list(map(F, record["eta"]))
    soc = y[h] * s[h] + y[j] * s[j] + y[k] * s[k]
    # Downward bound on the strictly interior part of complementarity.
    slack = max(F(0), y[h] - fixed.proof.root(y[j] ** 2 + y[k] ** 2))
    interior = s[h] * slack
    orthant = sum(y[i] * s[i] for i in K["nonneg"])
    priced_cost = cost - L.direction[0] * p - L.direction[1] * q + offset - charge
    terms = dict(
        conversion=control - priced_cost,
        orthant=orthant,
        cone_interior=interior,
        cone_remainder=soc - interior,
        residual=priced_cost - lower - soc - orthant,
    )
    assert min(terms.values()) >= 0 and sum(terms.values()) == control - lower
    return terms, slack


def diagnose(book, slacks=None):
    archive = fixed.archive()
    by_case = {}
    for name, bundle in zip(fixed.CASES, book["cases"], strict=True):
        assert bundle["case"] == name
        _, _, hours = fixed.frozen(name, archive[name])
        totals = Counter()
        pairs = (
            (b, c) for h in hours for b, c in zip(h.blocks, h.controls, strict=True)
        )
        for (b, c), r in zip(pairs, bundle["records"], strict=True):
            if b.family == "generators":
                terms, slack = components(b, c, r)
                totals.update(terms)
                if slacks is not None:
                    slacks.append(float(slack))
        by_case[name] = totals
    return by_case


if __name__ == "__main__":
    from statistics import median

    slacks = []
    by_case = diagnose(lab.read(replay.BOOK), slacks)
    print("SOC slack min/median/max", min(slacks), median(slacks), max(slacks))
    overall = Counter()
    for name, row in by_case.items():
        overall.update(row)
        print(name, {k: float(v) for k, v in row.items()})
    for k, v in overall.items():
        print(k, float(v), float(100 * v / overall.total()), "%")
