"""Week003 active battery model and exact, common physical bound checks."""

from dataclasses import dataclass
from fractions import Fraction as F

import cvxpy as cp
import numpy as np

from ..block_recovery import split
from ..device_transfer import transfer


@dataclass(frozen=True)
class Input:
    unit: int
    bus_index: int
    capacity: float
    rating_pu: float
    prices: tuple[float, ...]

    @property
    def T(self):
        return len(self.prices)


def fleet(data, prices):
    for k, i in enumerate(data.bat):
        bus = int(data.buses[i])
        assert (data.pmax[:, i] == data.pmax[0, i]).all()
        assert (data.pmin[:, i] == -data.pmax[:, i]).all()
        yield Input(
            int(data.request["identity"]["ids"]["gen"][i]),
            bus,
            float(data.caps[k]),
            float(data.pmax[0, i]),
            tuple(map(float, prices[:, bus])),
        )


def graph(a):
    """Mirror day_model's ideal P/D/E graph with throughput in MWh, not dollars."""
    t = a.T
    p, d = cp.Variable(t), cp.Variable(t)
    e = cp.Variable(t + 1)
    out = cp.Variable(t + 1)
    rows = [
        p >= -a.rating_pu,
        p <= a.rating_pu,
        e >= 0,
        e <= a.capacity,
        e[0] == a.capacity / 2,
        e[-1] == a.capacity / 2,
        e[1:] == e[:-1] - 100 * p,
        d >= 0,
        d >= p,
        out[:-1] == 100 * p,
        100 * cp.sum(2 * d - p) <= out[-1],
    ]
    assert all(r.is_dcp() for r in rows)
    return transfer.extract(cp.suppfunc(out, rows), np.r_[a.prices, -0.01])


def lower(a, gamma):
    """Minimum over physical boxes after pricing all recurrences."""
    cap, limit = F(a.capacity), 100 * F(a.rating_pu)
    assert len(gamma) == a.T and all(type(v) is F for v in gamma)
    endpoints = cap * (gamma[-1] - gamma[0]) / 2
    inventory = cap * sum(min(0, u - v) for u, v in zip(gamma, gamma[1:]))
    hourly = sum(
        limit * max(0, abs(F(p) - g) - F(0.01))
        for p, g in zip(a.prices, gamma, strict=True)
    )
    return endpoints + inventory - hourly


def audit(a, K, proof):
    """Check the entire conic witness and a separate physical primal/dual pair."""
    eta, gamma, energy = [list(map(F, proof[k])) for k in ("eta", "gamma", "energy")]
    assert len(energy) == a.T + 1 and len(gamma) == a.T
    assert energy[0] == energy[-1] == F(a.capacity) / 2
    assert all(0 <= v <= F(a.capacity) for v in energy)
    x = [u - v for u, v in zip(energy, energy[1:])]
    assert all(abs(v) <= 100 * F(a.rating_pu) for v in x)
    throughput = sum(map(abs, x))
    physical = F(0.01) * throughput - sum(
        F(p) * v for p, v in zip(a.prices, x, strict=True)
    )
    # Check the emitted lift as well as its physical interpretation. The
    # verifier knows the unpermuted layout; the proposer does not.
    assert K["shape"] == [8 * a.T + 5, 4 * a.T + 2] and not K["soc"]
    pu = [v / 100 for v in x]
    lifted = [*x, throughput, *pu, *energy, *(max(F(0), v) for v in pu)]
    assert (
        -sum(F(w) * v for w, v in zip(K["direction"], lifted, strict=True)) == physical
    )
    orthant = set(K["nonneg"])
    for i, row in enumerate(transfer.rows(K)):
        slack = row.pop(-1) + sum(z * lifted[j] for j, z in row.items())
        assert slack >= 0 if i in orthant else slack == 0
    assert eta[2 : a.T + 2] == gamma
    assert split.check(K, eta) == lower(a, gamma) == physical
    jumps = [k for k in range(1, a.T) if gamma[k] != gamma[k - 1]]
    for k in jumps:
        assert energy[k] == (F(a.capacity) if gamma[k] > gamma[k - 1] else 0)
    return physical, dict(
        full=sum(v == a.capacity for v in energy[1:-1]),
        empty=sum(not v for v in energy[1:-1]),
        jumps=len(jumps),
        up=sum(gamma[k] > gamma[k - 1] for k in jumps),
        splits=len(proof["trace"]),
        throughput_mwh=float(throughput),
    )
