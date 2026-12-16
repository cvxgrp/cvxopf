"""Exact physical representatives for a small, closed family of support lifts.

Rows are sparse affine forms, with column -1 for the constant. For every
admissible dispatch choose minimal-cost epigraph, abs and square variables.
No bounds on *all* feasible epigraph coordinates are needed.
"""

from dataclasses import dataclass, field
from fractions import Fraction as F

from .fixtures import factors


def gross_box(rho, alpha, beta, K, dt, S):
    # n=D-C, s=alpha*C-beta*D. |n|<=S, s >= -rho*K/dt.
    if not (0 < alpha < beta and 0 < rho <= 1 and dt > 0):
        raise ValueError("unsupported gross power domain")
    return tuple((rho * K / dt + k * S) / (beta - alpha) for k in (beta, alpha))


@dataclass
class Lift:
    bounds: list = field(default_factory=list)
    eq: list = field(default_factory=list)
    ge: list = field(default_factory=list)
    soc: list = field(default_factory=list)
    direction: list = field(default_factory=list)

    def block(self, n, lo, hi):
        assert lo <= hi
        start = len(self.bounds)
        self.bounds.extend([(F(lo), F(hi))] * n)
        return range(start, start + n)

    def square(self, u, x):
        # (u+1,u-1,2*x) is on the Lorentz boundary when u=x^2.
        self.soc.append(
            ({u: 1, -1: 1}, {u: 1, -1: -1}, {j: 2 * v for j, v in x.items()})
        )

    def define(self, j, terms, equality=True):
        # Choose the tight representative of z_j = f or z_j >= f.
        lo = hi = F(0)
        for i, v in terms.items():
            left, right = (1, 1) if i == -1 else self.bounds[i]
            lo += min(v * left, v * right)
            hi += max(v * left, v * right)
        self.bounds[j] = (lo, hi)
        if equality:
            self.eq.append({j: -1, **terms})
        else:
            self.ge.append({j: 1, **{i: -v for i, v in terms.items()}})


def representatives(a):
    """Derive exact rows and boxes independently of all canonical data.

    Column order follows the pinned native support transform. Match every
    row and cone block to the emitted graph separately, or reject.
    """
    T, M, dt = len(a.p), F(a.base), F(a.delta)
    assert T == len(a.q) and T > 0 and M > 0 and dt > 0
    L = Lift()
    L.block(2 * T + 1, 0, 0)  # export vector and cost, filled below
    p, q, cost = [{} for _ in a.p], [{} for _ in a.p], {}
    if g := a.gen:
        lo, hi, ql, qh = map(F, (g.p_min_mw, g.p_max_mw, g.q_min_mvar, g.q_max_mvar))
        pg, qg = L.block(T, lo / M, hi / M), L.block(T, ql / M, qh / M)
        for xs, u, v in ((pg, lo, hi), (qg, ql, qh)):
            for j in xs:
                L.ge.extend([{j: 1, -1: -u / M}, {j: -1, -1: v / M}])
        for t in range(T):
            p[t][pg[t]] = q[t][qg[t]] = M
    for unit, lossy in ((a.ideal, False), (a.lossy, True)):
        if not unit:
            continue
        S, K, E, w = map(
            F,
            (
                unit.apparent_power_rating,
                unit.capacity,
                unit.initial_soc,
                unit.aging_weight,
            ),
        )
        assert 0 <= E <= K and w > 0 and S > 0 and unit.terminal_cost is None
        rho, alpha, beta = factors(unit, a.delta)
        if lossy:
            C, D = gross_box(rho, alpha, beta, K, dt, S)
            ch, dis = L.block(T, 0, C), L.block(T, 0, D)
            energy = L.block(T + 1, 0, K)
            u, v = L.block(T, 0, S * S), L.block(T, 0, S * S)
            reactive = L.block(T, -S, S)
        else:
            u, real = L.block(T, 0, S * S), L.block(T, -S, S)
            v, reactive = L.block(T, 0, S * S), L.block(T, -S, S)
            energy = L.block(T + 1, 0, K)
        L.eq.append({energy[0]: -1, -1: E})
        for t in range(T):
            if lossy:
                net = {ch[t]: -1, dis[t]: 1}
                change = {ch[t]: dt * alpha, dis[t]: -dt * beta}
                L.ge.extend([{ch[t]: 1}, {dis[t]: 1}])
                cost[ch[t]] = cost[dis[t]] = dt * w
            else:
                net = {real[t]: 1}
                change = {real[t]: -dt}
            p[t].update(net)
            q[t][reactive[t]] = 1
            L.square(u[t], net)
            L.square(v[t], {reactive[t]: 1})
            L.ge.append({u[t]: -1, v[t]: -1, -1: S * S})
            j = energy[t + 1]
            L.eq.append({j: -1, energy[t]: rho, **change})
            L.ge.extend([{j: 1}, {j: -1, -1: K}])
        if unit.terminal_constraint == "equality":
            assert unit.terminal_soc is not None
            L.eq.append({energy[-1]: -1, -1: F(unit.terminal_soc)})
        elif unit.terminal_constraint is not None or unit.terminal_soc is not None:
            raise ValueError("unsupported terminal rule")
    if a.gen:
        c0, c1, c2 = map(F, a.gen.cost_coeffs)
        assert c2 > 0
        squares = L.block(T, 0, max(lo**2, hi**2))
        cost[-1] = dt * T * c0
        for x, z in zip(pg, squares, strict=True):
            L.square(z, {x: M})
            cost[x], cost[z] = dt * M * c1, dt * c2
    if a.ideal:
        mag = L.block(T, 0, a.ideal.apparent_power_rating)
        for x, z in zip(real, mag, strict=True):
            L.ge.extend([{z: 1, x: -1}, {z: 1, x: 1}])
            cost[z] = dt * F(a.ideal.aging_weight)
    for j, row in enumerate(p + q):
        L.define(j, row)
    L.define(2 * T, cost, False)
    L.direction = (
        [dt * F(x) for x in a.p + a.q] + [F(-1)] + [F(0)] * (len(L.bounds) - 2 * T - 1)
    )
    return L
