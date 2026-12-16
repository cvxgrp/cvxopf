"""One priced CVXPY support set for the entire case, plus a verifier-only map."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction as F

import cvxpy as cp
import numpy as np

from ..device_substitution import devices
from ..device_transfer import transfer


@dataclass
class Part:
    block: devices.Block
    graph: dict
    mapping: tuple
    offset: F
    fee: F
    exports: tuple
    rows: tuple = ()


def build(hours):
    """Join *expressions* before compiling. No matrix concatenation in the proposal."""
    parts, constraints, costs = [], [], []
    groups = {}
    exports = defaultdict(list)
    for t, hour in enumerate(hours):
        for block in hour.blocks:
            (h, w, K), mapping, offset, fee = devices.model(block)
            assert len(w) == 3 and w[2] == -1 and h.x.shape == (3,)
            idx = []
            for j in (0, 1):
                key = (t, block.unit.bus, j, F(w[j]))
                k = groups.setdefault(key, len(groups))
                exports[k].append(h.x[j])
                idx.append(k)
            constraints.extend(h.constraints)
            costs.append(h.x[2])
            parts.append(Part(block, K, mapping, offset, fee, tuple(idx)))

    z = cp.Variable(len(groups) + 1)
    constraints += [
        z[:-1] == cp.hstack([sum(xs) for xs in exports.values()]),
        cp.sum(cp.hstack(costs)) <= z[-1],
    ]
    w = np.array([float(key[-1]) for key in groups] + [-1.0])
    graph = transfer.extract(cp.suppfunc(z, constraints), w)
    align(graph, parts)
    return graph, parts


def columns(K, rows):
    """Sparse column signatures after a proposed row identification."""
    cols = [[] for _ in range(K["shape"][1])]
    for i, r in zip(rows, transfer.rows(K), strict=True):
        for j, coeff in r.items():
            if j != -1:
                cols[j].append((i, coeff))
    return cols


def align(graph, parts):
    """Prove the joint lift is the isolated lifts plus exactly the priced interfaces.

    Candidate row order is CVXPY's equality, orthant, SOC packing. Check
    every coefficient up to one column permutation, including multiplicity.
    No mapping is passed to the decomposition algorithm.
    """

    def counts(K):
        m = K["shape"][0]
        p = len(K["nonneg"])
        q = sum(map(len, K["soc"]))
        e = m - p - q
        assert K["nonneg"] == list(range(e, e + p))
        assert K["soc"] == [list(range(i, i + 3)) for i in range(e + p, m, 3)]
        return e, p, q

    e, p, q = counts(graph)
    local = [counts(a.graph) for a in parts]
    g = e - sum(v[0] for v in local)
    assert g > 0 and p == 1 + sum(v[1] for v in local) and q == sum(v[2] for v in local)
    cost = e + p - 1
    # Reconstruct the intended groups independently from local canonical directions.
    prices = {}
    expected = Counter()
    starts = [0, e, e + p]
    for a, sizes in zip(parts, local, strict=True):
        K = a.graph
        a.rows = tuple(
            i for lo, n in zip(starts, sizes, strict=True) for i in range(lo, lo + n)
        )
        starts = [s + n for s, n in zip(starts, sizes, strict=True)]
        assert [graph["b"][i] for i in a.rows] == K["b"]
        cols = columns(K, a.rows)
        assert K["direction"][2:] == [-1] + [0] * (len(cols) - 3)
        for j in (0, 1):
            key = (
                int(a.block.key.split("/")[0]),
                a.block.unit.bus,
                j,
                F(K["direction"][j]),
            )
            k = prices.setdefault(key, len(prices))
            assert a.exports[j] == k
            cols[j].append((e - g + k, 1))
        cols[2].append((cost, -1))
        expected.update((tuple(sorted(c)), 0) for c in cols)
    assert len(prices) == g
    for k, key in enumerate(prices):
        assert graph["b"][e - g + k] == 0
        expected[(((e - g + k, -1),), key[-1])] += 1
    assert graph["b"][cost] == 0
    expected[(((cost, 1),), -1)] += 1
    actual = Counter(
        (tuple(c), F(w))
        for c, w in zip(
            columns(graph, range(graph["shape"][0])), graph["direction"], strict=True
        )
    )
    if actual != expected:
        raise ValueError("joint graph is not the priced product of the original lifts")
