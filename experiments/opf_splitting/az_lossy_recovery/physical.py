"""Independent checks of lossy active battery support at fixed Arizona prices."""

from dataclasses import dataclass, asdict
from fractions import Fraction as F

import cvxpy as cp
import numpy as np

from ..az_certificate import support
from ..az_recovery import physical as ideal
from ..block_recovery import split
from ..device_transfer import transfer


@dataclass(frozen=True)
class Input(ideal.Input):
    rho: float
    alpha: float
    beta: float
    cyclic: bool


def fleet(data, prices):
    rho, alpha, beta = map(float, support.factors(data))
    for a in ideal.fleet(data, prices):
        yield Input(
            **asdict(a), rho=rho, alpha=alpha, beta=beta, cyclic=data.study.cyclic
        )


def graph(a):
    """P in pu, C,D in MW, E in MWh. C=100*(D_pu-P); D=100*D_pu."""
    t = a.T
    p, c, d = cp.Variable(t), cp.Variable(t), cp.Variable(t)
    e, out = cp.Variable(t + 1), cp.Variable(t + 1)
    seam = (
        [e[0] == e[-1]]
        if a.cyclic
        else [e[0] == a.capacity / 2, e[-1] == a.capacity / 2]
    )
    rows = [
        p >= -a.rating_pu,
        p <= a.rating_pu,
        e >= 0,
        e <= a.capacity,
        *seam,
        e[1:] == a.rho * e[:-1] + a.alpha * c - a.beta * d,
        c >= 0,
        d >= 0,
        100 * p == d - c,
        out[:-1] == 100 * p,
        cp.sum(c + d) <= out[-1],
    ]
    return transfer.extract(cp.suppfunc(out, rows), np.r_[a.prices, -0.01])


def lower(a, gamma):
    """Minimize the priced original device, including arbitrary gross overlap."""
    cap, limit = F(a.capacity), 100 * F(a.rating_pu)
    rho, alpha, beta, fee = map(F, (a.rho, a.alpha, a.beta, 0.01))
    assert len(gamma) == a.T and all(type(g) is F and g >= 0 for g in gamma)
    assert beta > alpha > 0 and 0 < rho < 1
    wrap = gamma[-1] - rho * gamma[0]
    inventory = min(0, wrap) if a.cyclic else wrap / 2
    inventory += sum(min(0, u - rho * v) for u, v in zip(gamma, gamma[1:]))
    # Each simultaneous MW adds 2*fee + (beta-alpha)*g > 0 at fixed net power.
    power = sum(
        min(0, F(p) + fee - alpha * g, fee + beta * g - F(p))
        for p, g in zip(a.prices, gamma, strict=True)
    )
    return cap * inventory + limit * power


def audit(a, K, proof):
    """Evaluate every conic row, the original physical prices and the AC device bid."""
    eta, gamma, energy = [list(map(F, proof[k])) for k in ("eta", "gamma", "energy")]
    assert len(energy) == a.T + 1 and len(gamma) == a.T
    assert energy[0] == energy[-1] and (a.cyclic or 2 * energy[0] == F(a.capacity))
    assert all(0 <= v <= F(a.capacity) for v in energy)
    rho, alpha, beta = map(F, (a.rho, a.alpha, a.beta))
    x = [rho * u - v for u, v in zip(energy, energy[1:])]
    d = [max(F(0), v / beta) for v in x]
    c = [max(F(0), -v / alpha) for v in x]
    net = [u - v for u, v in zip(d, c, strict=True)]
    pu = [v / 100 for v in net]
    assert all(abs(v) <= F(a.rating_pu) for v in pu)
    throughput = sum(c) + sum(d)
    physical = F(0.01) * throughput - sum(
        F(p) * v for p, v in zip(a.prices, net, strict=True)
    )

    # The checker knows the unpermuted lift; the recovery procedure does not.
    first = 1 if a.cyclic else 2
    assert K["shape"] == [9 * a.T + first + 3, 5 * a.T + 2] and not K["soc"]
    lifted = [*net, throughput, *pu, *energy, *c, *d]
    assert (
        -sum(F(w) * v for w, v in zip(K["direction"], lifted, strict=True)) == physical
    )
    orthant = set(K["nonneg"])
    for i, row in enumerate(transfer.rows(K)):
        slack = row.pop(-1) + sum(z * lifted[j] for j, z in row.items())
        assert slack >= 0 if i in orthant else slack == 0
    assert eta[first : first + a.T] == gamma
    assert split.check(K, eta) == lower(a, gamma) == physical
    jumps = [
        k for k in range(0 if a.cyclic else 1, a.T) if rho * gamma[k] != gamma[k - 1]
    ]
    for k in jumps:
        assert energy[k] == (F(a.capacity) if rho * gamma[k] > gamma[k - 1] else 0)
    return physical, dict(
        full=sum(v == a.capacity for v in energy[1:-1]),
        empty=sum(not v for v in energy[1:-1]),
        jumps=len(jumps),
        up=sum(rho * gamma[k] > gamma[k - 1] for k in jumps),
        initial_mwh=float(energy[0]),
        wrap=float(gamma[-1] - rho * gamma[0]),
        trials=len(proof["trace"]),
        splits=len(proof["trace"][-1]["cuts"]),
        throughput_mwh=float(throughput),
    )
