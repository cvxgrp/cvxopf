"""Pool high-level exports and compile one support function per three-hour case."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction as F

import cvxpy as cp
import numpy as np

from ..block_recovery.combined import columns
from ..device_substitution import devices
from ..device_transfer import fixtures, transfer


@dataclass
class Lift:
    blocks: tuple
    graph: dict
    mapping: tuple
    offset: F
    fee: F
    rows: tuple = ()


def unpriced(hours):
    """Strip comparator-only fields upstream of assembly, including all old γ data."""
    return tuple(tuple(replace(b, gamma=F(0)) for b in h.blocks) for h in hours)


def models(periods):
    storage = []
    for period in periods:
        (b,) = [x for x in period if x.family == "storage"]
        storage.append(b)
        for a in period:
            if a.family != "storage":
                (h, _, K), mapping, offset, fee = devices.model(a)
                yield h, Lift((a,), K, mapping, offset, fee)
    unit = storage[0].unit
    assert len(storage) == 3 and all(b.unit == unit and not b.gamma for b in storage)
    assert unit.terminal_constraint == "equality" and unit.terminal_soc is not None
    prices = fixtures.Case(
        "horizon",
        tuple(float(b.p) for b in storage),
        tuple(float(b.q) for b in storage),
        1.0,
        100,
        ideal=replace(unit, bus=7),
    )
    h, w = transfer.native(prices)
    K = transfer.extract(h, w)
    yield h, Lift(tuple(storage), K, transfer.align(prices, K), F(0), F(0))


def channels(part):
    for component in (0, 1):
        for b in part.blocks:
            t = int(b.key.split("/")[0])
            yield t, b.unit.bus, component


def build(periods):
    pieces, cons, costs = [], [], []
    exports = defaultdict(list)
    for h, a in models(periods):
        cons.extend(h.constraints)
        costs.append(h.x[-1])
        for j, channel in enumerate(channels(a)):
            exports[(*channel, a.graph["direction"][j])].append(h.x[j])
        pieces.append(a)
    z = cp.Variable(len(exports) + 1)
    cons += [
        z[:-1] == cp.hstack([sum(v) for v in exports.values()]),
        cp.sum(cp.hstack(costs)) <= z[-1],
    ]
    K = transfer.extract(
        cp.suppfunc(z, cons), np.array([k[-1] for k in exports] + [-1.0])
    )
    align(K, pieces)
    return K, pieces


def align(K, pieces):
    """Verify cone packing and full column multiset, including exposure and cost rows."""

    def counts(g):
        m = g["shape"][0]
        p = len(g["nonneg"])
        q = 3 * len(g["soc"])
        e = m - p - q
        assert g["nonneg"] == list(range(e, e + p))
        assert g["soc"] == [list(range(i, i + 3)) for i in range(e + p, m, 3)]
        return e, p, q

    e, p, q = counts(K)
    start = [0, e, e + p]
    groups = {}
    cost = e + p - 1
    expected = Counter()
    interface = sum(counts(a.graph)[0] for a in pieces)
    for a in pieces:
        g = a.graph
        sizes = counts(g)
        a.rows = tuple(
            i for lo, n in zip(start, sizes, strict=True) for i in range(lo, lo + n)
        )
        start = [s + n for s, n in zip(start, sizes, strict=True)]
        assert [K["b"][i] for i in a.rows] == g["b"]
        cols = columns(g, a.rows)
        n = len(a.blocks)
        for j in range(2 * n):
            b = a.blocks[j % n]
            t = int(b.key.partition("/")[0])
            price = F(g["direction"][j])
            if n > 1:
                assert price == (b.p if j < n else b.q)
            key = t, b.unit.bus, j // n, price
            i = groups.setdefault(key, interface + len(groups))
            cols[j].append((i, 1))
        assert g["direction"][2 * n :] == [-1] + [0] * (len(cols) - 2 * n - 1)
        cols[2 * n].append((cost, -1))
        expected.update((tuple(sorted(v)), 0) for v in cols)
    assert start == [e - len(groups), cost, e + p + q] and not K["b"][cost]
    for key, i in groups.items():
        assert not K["b"][i]
        expected[(((i, -1),), key[-1])] += 1
    expected[(((cost, 1),), -1)] += 1
    actual = Counter(
        (tuple(v), F(w))
        for v, w in zip(columns(K, range(K["shape"][0])), K["direction"], strict=True)
    )
    if expected != actual:
        raise ValueError("combined support lift does not match separate lifts")
