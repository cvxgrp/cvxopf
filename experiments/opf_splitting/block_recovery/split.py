"""Label-free elimination and factorization of sparse dual stationarity."""

from collections import Counter
from fractions import Fraction as F

from ..canonical_recovery import canonical
from ..device_transfer import transfer

Unsupported = canonical.Unsupported


def unpack(K):
    m, n = K["shape"]
    ptr = K["ptr"]
    ids = [*K["nonneg"], *(i for cone in K["soc"] for i in cone)]
    if (
        len(ptr) != m + 1
        or ptr[0] != 0
        or ptr[-1] != len(K["cols"])
        or len(K["data"]) != ptr[-1]
        or any(i > j for i, j in zip(ptr, ptr[1:]))
        or len(K["b"]) != m
        or len(K["direction"]) != n
        or len(set(ids)) != len(ids)
        or not set(ids) <= set(range(m))
        or any(len(g) != 3 for g in K["soc"])
        or any(j < 0 or j >= n for j in K["cols"])
    ):
        raise Unsupported("invalid sparse square-cone graph")
    rows = transfer.rows(K)
    incidence = [set() for _ in range(n)]
    for i, r in enumerate(rows):
        r.pop(-1)
        if len(r) != ptr[i + 1] - ptr[i] or not all(r.values()):
            raise Unsupported("expected coalesced nonzero CSR entries")
        for j in r:
            incidence[j].add(i)
    return rows, incidence, {i: cone for cone in K["soc"] for i in cone}


def components(rows, incidence, cones, active):
    """Connected rows via common unfixed columns or common cone factor."""
    unseen = set(active)
    blocks = []
    for start in sorted(active):
        if start not in unseen:
            continue
        pending = [start]
        block, cols = [], set()
        while pending:
            i = pending.pop()
            if i not in unseen:
                continue
            unseen.remove(i)
            block.append(i)
            pending.extend(cones.get(i, ()))
            for j in rows[i]:
                if j not in cols:
                    cols.add(j)
                    pending.extend(incidence[j])
        blocks.append((sorted(block), sorted(cols)))
    return blocks


def separate(K):
    """Price scalar rows from singleton columns without dropping any constraints."""
    rows, incidence, cones = unpack(K)
    orthant = set(K["nonneg"])
    direction = list(map(F, K["direction"]))
    active = set(range(len(rows)))
    fixed = {}
    stages = []
    while True:
        blocks = components(rows, incidence, cones, active)
        forced = {}
        for j, neighbors in enumerate(incidence):
            if not neighbors and direction[j]:
                raise Unsupported("unbalanced free column")
            if len(neighbors) != 1:
                continue
            i = next(iter(neighbors))
            if i in cones:
                continue
            value = -direction[j] / rows[i][j]
            if (i in orthant and value < 0) or forced.setdefault(i, value) != value:
                raise Unsupported("inconsistent forced multiplier")
        stages.append(
            dict(
                blocks=len(blocks),
                largest_rows=max((len(r) for r, _ in blocks), default=0),
                fixed=len(forced),
            )
        )
        if not forced:
            return rows, cones, direction, fixed, blocks, stages
        for i, y in forced.items():
            for j, a in rows[i].items():
                direction[j] += a * y
                incidence[j].remove(i)
        active.difference_update(forced)
        fixed.update(forced)


def restrict(K, rows, cones, direction, orthant, indices, cols):
    iloc = {i: t for t, i in enumerate(indices)}
    jloc = {j: t for t, j in enumerate(cols)}
    sub = dict(
        shape=[len(indices), len(cols)],
        ptr=[0],
        cols=[],
        data=[],
        b=[K["b"][i] for i in indices],
        direction=[direction[j] for j in cols],
        nonneg=[iloc[i] for i in indices if i in orthant],
        soc=[],
    )
    for i in indices:
        if i in cones and i == cones[i][0]:
            sub["soc"].append([iloc[k] for k in cones[i]])
        for j, a in rows[i].items():
            sub["cols"].append(jloc[j])
            sub["data"].append(a)
        sub["ptr"].append(len(sub["cols"]))
    return sub


def check(K, y):
    transfer.check_cone(K, y)
    cost, residual = transfer.residual(transfer.rows(K), K["direction"], y)
    if any(residual):
        raise ValueError("inexact global stationarity")
    return -cost


def recover(K):
    rows, cones, direction, fixed, blocks, stages = separate(K)
    orthant = set(K["nonneg"])
    multipliers = dict(fixed)
    cost = sum((F(K["b"][i]) * v for i, v in fixed.items()), F(0))
    sizes = Counter()
    faces = 0
    for indices, cols in blocks:
        sub = restrict(K, rows, cones, direction, orthant, indices, cols)
        if not cols:
            # A feasible constant constraint has no support contribution.
            b = list(map(F, sub["b"]))
            if not sub["soc"] and not sub["nonneg"] and any(b):
                raise Unsupported("infeasible constant equality")
            transfer.check_cone(sub, b)
            y = [F(0)] * len(indices)
        else:
            y, work = canonical.recover(sub)
            faces += work["faces"]
        sizes[f"{len(indices)}x{len(cols)}"] += 1
        cost -= check(sub, y)
        multipliers.update(zip(indices, y, strict=True))
    y = [multipliers[i] for i in range(len(rows))]
    if check(K, y) != -cost:
        raise ArithmeticError("inconsistent intercept accounting")
    return y, dict(stages=stages, sizes=dict(sizes), faces=faces)
