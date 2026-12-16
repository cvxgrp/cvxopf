"""Priced single-device supports at fixed archive prices, with physical checks."""

from dataclasses import dataclass, replace
from fractions import Fraction as F

import cvxpy as cp
import numpy as np
from cvxpy.reductions.eval_params import EvalParams

from cvxopf._component_adapter import (
    ACNetworkState,
    PreparationContext,
    VectorizedContext,
)
from cvxopf._component_adapters import (
    LoadInputs,
    NondispatchableInputs,
    component_requests,
)
from cvxopf._component_assembly import assemble_component_vectorized, prepare_components
from cvxopf.generator import DispatchableGenerator
from cvxopf.load import Load
from cvxopf.nondispatchable import NondispatchableUnit
from cvxopf.storage import StorageUnitIdeal

from ..device_transfer import fixtures, physical, transfer


@dataclass(frozen=True)
class Block:
    key: str
    family: str
    unit: DispatchableGenerator | StorageUnitIdeal | NondispatchableUnit | Load
    p: F
    q: F
    values: tuple = ()
    gamma: F = F(0)
    leaf: F = F(0)


def blocks(kw, idx, w, t, k):
    """One-hour problem, dispatched by external ID before any local relabeling."""
    assert kw["delta"] == 1 and kw["case"]["baseMVA"] == 100 and kw["T"] == 3
    for family in ("generators", "storage", "nondispatchable", "loads"):
        for i, u in enumerate(kw[family]):
            j = idx[u.bus]
            identity = f"{i}" if family == "generators" else u.device_id
            args = (
                f"{t}/{family}/{identity}@{u.bus}",
                family,
                u,
                F(float(w["p"][t, j])),
                F(float(w["q"][t, j])),
            )
            if family == "generators":
                assert (
                    u.status == 1
                    and u.cost_type == "polynomial"
                    and len(u.cost_coeffs) == 3
                )
                yield Block(*args, leaf=k if u.bus == 8 else F(0))
            elif family == "storage":
                assert (
                    len(kw[family]) == 1
                    and u.terminal_constraint == "equality"
                    and u.terminal_cost is None
                    and u.terminal_soc is not None
                )
                yield Block(*args, gamma=F(float(w["gamma"])))
            else:
                keys = (
                    ("df_nd",)
                    if family == "nondispatchable"
                    else ("df_load_p", "df_load_q")
                )
                yield Block(
                    *args,
                    values=tuple(float(kw[key][u.device_id].iloc[t]) for key in keys),
                )


def endpoint(kw, w):
    (u,) = kw["storage"]
    return F(float(w["gamma"])) * (F(u.terminal_soc) - F(u.initial_soc))


def priced(b):
    """Reuse the exact one-bus checker (local bus 7); pay for price conversion."""
    u = b.unit
    p, q = b.p, b.q
    offset = charge = F(0)
    if isinstance(u, DispatchableGenerator):
        c0, c1, c2 = u.cost_coeffs
        k = b.leaf
        lo, hi = F(u.q_min_mvar), F(u.q_max_mvar)
        a = F(c2) - k
        assert a > 0 and k >= 0
        # -k Q² >= -k(lo+hi) Q + k lo hi, exact at either endpoint.
        q += k * (lo + hi)
        offset = k * lo * hi
        charge = max(F(0), F(float(a)) - a) * max(
            F(u.p_min_mw) ** 2, F(u.p_max_mw) ** 2
        )
        charge += abs(F(float(q)) - q) * max(abs(lo), abs(hi))
        fields = dict(gen=replace(u, bus=7, cost_coeffs=(c0, c1, float(a))))
    else:
        assert isinstance(u, StorageUnitIdeal)
        S = F(u.apparent_power_rating)
        # The one-hour box is redundant for every independent disk in this
        # Lagrangian: the original initial state can move by +/- the rating.
        assert S <= F(u.initial_soc) <= F(u.capacity) - S
        p -= b.gamma
        charge = S * abs(F(float(p)) - p)
        fields = dict(
            ideal=replace(u, bus=7, terminal_constraint=None, terminal_soc=None)
        )
    return (
        fixtures.Case(b.key, (float(p),), (float(q),), 1.0, 100, **fields),
        offset,
        charge,
    )


def extra_native(b):
    """Native load or ND graph, including time-varying data at the correct bus."""
    u = b.unit
    if isinstance(u, Load):
        P, Q = b.values
        assert P > 0 and u.max_shed_fraction == 1 and u.shedding_cost_per_mwh > 0
        channels = LoadInputs(
            np.array([[P]]), np.array([[Q]]), vectorized_assembly=True
        )
        opts = dict(load_units=[u], load_inputs=channels)
    else:
        assert isinstance(u, NondispatchableUnit)
        (avail,) = b.values
        channels = NondispatchableInputs(np.array([[avail]]), vectorized_assembly=True)
        opts = dict(nondispatchable_units=[u], nondispatchable_inputs=channels)
    prep = PreparationContext(100, 1, {u.bus: 0}, frozenset([u.bus]), 1, 1.0, True)
    parts = prepare_components(
        component_requests("ac", generators=[], **opts), "ac", prep
    )
    ctx = VectorizedContext(
        "ac",
        1,
        1.0,
        100,
        prep.ext_to_int,
        ACNetworkState(cp.Variable((1, 1)), (), False),
    )
    (contribution,) = assemble_component_vectorized(parts, ctx).values()
    m = contribution.model
    assert (
        not m.network_constraints
        and not m.horizon.constraints
        and m.horizon.terminal_cost is None
    )
    assert not m.exact_boxes
    if m.stage_cost_rate is None:
        assert isinstance(u, NondispatchableUnit)
        cost = cp.Constant(0.0)
    else:
        cost = m.stage_cost_rate[0]
    z = cp.Variable(3)
    exports = 100 * cp.hstack([m.injection.p_pu[0, 0], m.injection.q_pu[0, 0]])
    graph = cp.Problem(
        cp.Minimize(0), [*m.operating_constraints, z[:2] == exports, cost <= z[2]]
    )
    assert graph.is_dcp()
    frozen, _ = EvalParams().apply(graph)
    return cp.suppfunc(z, frozen.constraints), np.array([float(b.p), float(b.q), -1.0])


def extra_align(b, K):
    """Prove a bounded representative for each physical dispatch, in pinned order."""
    L = physical.Lift()
    L.block(3, 0, 0)
    if isinstance(b.unit, Load):
        P, Q = map(F, b.values)
        (f,) = L.block(1, 0, 1)
        L.define(0, {-1: -P, f: P})
        L.define(1, {-1: -Q, f: Q})
        L.ge.extend([{f: 1}, {f: -1, -1: 1}])
        L.define(2, {f: F(b.unit.shedding_cost_per_mwh) * P}, False)
    else:
        assert isinstance(b.unit, NondispatchableUnit)
        R = F(b.unit.apparent_power_rating)
        cap = F(b.values[0])
        (p,) = L.block(1, 0, min(R, cap))
        x, y = L.block(2, 0, R**2)
        (q,) = L.block(1, -R, R)  # reactive is available even if cap == 0
        L.define(0, {p: 1})
        L.define(1, {q: 1})
        L.ge.extend([{p: 1}, {p: -1, -1: cap}, {x: -1, y: -1, -1: R**2}])
        L.define(2, {}, False)
        L.square(x, {p: 1})
        L.square(y, {q: 1})
    L.direction = [b.p, b.q, F(-1)] + [F(0)] * (len(L.bounds) - 3)
    actual = transfer.rows(K)
    exact = L.eq + L.ge + [r for soc in L.soc for r in soc]
    end = len(L.eq) + len(L.ge)
    if (
        K["shape"] != [len(exact), len(L.bounds)]
        or K["nonneg"] != list(range(len(L.eq), end))
        or K["soc"] != [list(range(i, i + 3)) for i in range(end, len(exact), 3)]
        or transfer.signature(actual) != transfer.signature(exact)
        or list(map(F, K["direction"])) != L.direction
    ):
        raise ValueError("wrong device lift or price")
    diffs = [
        abs(row.get(k, 0) - F(v))
        for row, truth in zip(actual, exact, strict=True)
        for k, v in truth.items()
    ]
    if max(diffs) > F(1, 10**10):
        raise ValueError("physical coefficients disagree")
    return (
        actual,
        exact,
        L,
        dict(changed=sum(d != 0 for d in diffs), worst=float(max(diffs))),
    )


def model(b):
    if b.family in ("generators", "storage"):
        a, offset, charge = priced(b)
        h, w = transfer.native(a)
        K = transfer.extract(h, w)
        mapping = transfer.align(a, K)
    else:
        offset = charge = F(0)
        h, w = extra_native(b)
        K = transfer.extract(h, w)
        mapping = extra_align(b, K)
    return (h, w, K), mapping, offset, charge
