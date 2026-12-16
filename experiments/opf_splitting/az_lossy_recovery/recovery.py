"""Exact price recovery for the lossy throughput-chain family; input: unlabeled CSR only."""

from dataclasses import dataclass
from fractions import Fraction as F

from ..block_recovery import split


@dataclass(frozen=True)
class Step:
    balance: int
    link: int
    p: int
    c: int
    d: int
    price: F
    fee: F
    rating: F


def require(ok):
    if not ok:
        raise split.Unsupported("not a supported lossy price chain")


def chain(K):
    """Recognize net links and walk directed inventory edges after pricing exports."""
    A, cones, w, fixed, blocks, _ = split.separate(K)
    require(not cones and len(blocks) == 1)
    b = list(map(F, K["b"]))
    orthant = set(K["nonneg"])
    boxes, links, edges, seam = {}, {}, {}, []
    for i in blocks[0][0]:
        r = A[i]
        if i in orthant:
            require(len(r) == 1)
            ((j, sign),) = r.items()
            require(abs(sign) == 1 and (j, sign) not in boxes)
            boxes[j, sign] = i
        elif len(r) == 3:
            # Net link D - C - M p = 0 identifies both flow columns.
            require(not b[i] and set(r.values()) == {-100, -1, 1})
            p, c, d = sorted(r, key=r.get)
            require(c not in links)
            links[c] = (i, p, d)
        elif len(r) == 4:
            edges[i] = r
        else:
            require(len(r) in (1, 2))
            seam.append(i)
    require(len(edges) == len(links) > 0)
    nxt = {}
    factors = set()
    for i, r in edges.items():
        cs = links.keys() & r.keys()
        require(len(cs) == 1 and not b[i])
        (c,) = cs
        j, p, d = links[c]
        require(d in r and p not in r)
        u, v = sorted(r.keys() - {c, d}, key=r.get, reverse=True)
        require(u not in nxt and r[v] == -1 and not w[u] and not w[v])
        factors.add((r[u], r[c], -r[d]))
        require(
            (c, 1) in boxes and (d, 1) in boxes and (p, 1) in boxes and (p, -1) in boxes
        )
        require(not b[boxes[c, 1]] and not b[boxes[d, 1]])
        limit = b[boxes[p, 1]]
        require(limit == b[boxes[p, -1]] > 0 and w[c] == w[d] < 0)
        nxt[u] = (v, Step(i, j, p, c, d, w[p] / 100, -w[c], 100 * limit))
    require(len(factors) == 1)
    ((rho, alpha, beta),) = factors
    require(0 < rho < 1 and 0 < alpha < beta)
    starts = nxt.keys() - {v for v, _ in nxt.values()}
    require(len(starts) == 1)
    states, steps = list(starts), []
    while states[-1] in nxt:
        v, step = nxt.pop(states[-1])
        require(v not in states and step.price > step.fee)
        steps.append(step)
        states.append(v)
    require(not nxt and len(links) == len({s.link for s in steps}))
    require(len(boxes) == 2 * len(states) + 4 * len(steps))
    caps = set()
    for j in states:
        require((j, 1) in boxes and (j, -1) in boxes and not b[boxes[j, 1]])
        caps.add(b[boxes[j, -1]])
    require(len(caps) == 1)
    (cap,) = caps
    require(cap > 0)
    if len(seam) == 1:
        require(A[seam[0]] == {states[0]: -1, states[-1]: 1} and not b[seam[0]])
    else:
        require(len(seam) == 2)
        seam.sort(key=lambda i: states[0] not in A[i])
        for i, j in zip(seam, (states[0], states[-1]), strict=True):
            require(A[i] == {j: -1} and 2 * b[i] == cap)
    return fixed, boxes, seam, states, steps, rho, alpha, beta, cap


def dispatch(steps, rho, alpha, beta, cap, endpoint):
    """Split a relaxed span at its largest *discounted* state violation."""
    n = len(steps)
    powers = [F(1)]
    for _ in steps:
        powers.append(powers[-1] * rho)
    # Discount to the last boundary. A local span rescales all slopes
    # equally, so it can reuse the one global descending merit order.
    segments = []
    for t, s in enumerate(steps):
        for eff, shift in ((alpha, s.fee), (beta, -s.fee)):
            segments.append(
                ((s.price + shift) / eff / powers[n - t - 1], t, eff * s.rating)
            )
    segments.sort(key=lambda x: -x[0])
    energy = [None] * (n + 1)
    energy[0] = energy[-1] = endpoint
    pending, cuts = [(0, n)], []
    while pending:
        lft, rgt = pending.pop()
        x = [-alpha * s.rating for s in steps[lft:rgt]]
        # Start fully charging, then allocate discounted inventory withdrawals.
        remaining = (
            powers[rgt - lft] * energy[lft]
            - energy[rgt]
            - sum(powers[rgt - t - 1] * v for t, v in enumerate(x, lft))
        )
        require(remaining >= 0)
        for _, t, size in segments:
            if lft <= t < rgt and remaining:
                f = powers[rgt - t - 1]
                move = min(remaining, size * f)
                x[t - lft] += move / f
                remaining -= move
        require(not remaining)
        end = energy[rgt]
        worst, cut = F(0), None
        for j, y in enumerate(x, lft + 1):
            e = energy[j] = rho * energy[j - 1] - y
            gap = max(-e, e - cap)
            if gap > 0 and gap * powers[rgt - j] > worst:
                worst, cut = gap * powers[rgt - j], j
        assert energy[rgt] == end
        if cut is not None:
            full = energy[cut] > cap
            energy[cut] = cap if full else F(0)
            cuts.append([lft, rgt, cut, "full" if full else "empty"])
            pending.extend([(cut, rgt), (lft, cut)])
    return energy, cuts


def compatible(steps, energy, rho, alpha, beta, cap, cyclic):
    """Least nonnegative inventory prices compatible with the proposed path."""
    lo, hi = [], []
    for t, s in enumerate(steps):
        x = rho * energy[t] - energy[t + 1]
        left, right = (s.price + s.fee) / alpha, (s.price - s.fee) / beta
        assert -alpha * s.rating <= x <= beta * s.rating
        lo.append(left if x < 0 else right if x < beta * s.rating else F(0))
        hi.append(None if x == -alpha * s.rating else left if x <= 0 else right)
    boundaries = range(0 if cyclic else 1, len(steps))
    for _ in range(len(steps) + 1):
        old = lo.copy()
        for k in boundaries:
            if energy[k] > 0:
                lo[k] = max(lo[k], lo[k - 1] / rho)
        for k in reversed(boundaries):
            if energy[k] < cap:
                lo[k - 1] = max(lo[k - 1], rho * lo[k])
        if any(v is not None and u > v for u, v in zip(lo, hi, strict=True)):
            return None
        if lo == old:
            return lo
    return None


def recover(K):
    fixed, boxes, seam, states, steps, rho, alpha, beta, cap = chain(K)
    cyclic = len(seam) == 1
    # An optimum with positive charge cost and rho < 1 touches empty:
    # otherwise decrease inventory after a charge, propagating around
    # the cycle with rho. Only that charge shrinks. Never impose the cut
    # on the proof: test compatibility including the wrap on every trial.
    trace = []
    for k in range(len(steps) if cyclic else 1):
        rotated, cuts = dispatch(
            steps[k:] + steps[:k], rho, alpha, beta, cap, F(0) if cyclic else cap / 2
        )
        e = rotated[:-1]
        e = e[-k:] + e[:-k] if k else e
        e.append(e[0])
        g = compatible(steps, e, rho, alpha, beta, cap, cyclic)
        trace.append(dict(anchor=k, cuts=cuts))
        if g is not None:
            break
    else:
        raise ArithmeticError("no compatible supporting inventory prices")
    y = [F(0)] * K["shape"][0]
    for i, v in fixed.items():
        y[i] = v

    def box(j, residual):
        y[boxes[j, 1]] = max(F(0), -residual)
        y[boxes[j, -1]] = max(F(0), residual)

    for s, value in zip(steps, g, strict=True):
        z = min(max(s.price, alpha * value - s.fee), beta * value + s.fee)
        y[s.balance] = value
        y[s.link] = z
        y[boxes[s.c, 1]] = s.fee + z - alpha * value
        y[boxes[s.d, 1]] = s.fee - z + beta * value
        box(s.p, 100 * (s.price - z))
    if cyclic:
        y[seam[0]] = g[-1]
    else:
        y[seam[0]], y[seam[1]] = rho * g[0], -g[-1]
    for t in range(0 if cyclic else 1, len(steps)):
        box(states[t], rho * g[t] - g[t - 1])
    split.check(K, y)
    return y, g, e, trace
