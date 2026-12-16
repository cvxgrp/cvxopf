"""Synthetic price probes and analytical controls. No cone data or solver."""

from dataclasses import dataclass
from fractions import Fraction as F
from types import SimpleNamespace

import numpy as np

from cvxopf.generator import DispatchableGenerator
from cvxopf.storage import StorageUnitIdeal
from cvxopf.storage_lossy import StorageUnitLossy

from ..az_certificate import support

BASE = 64
GEN = DispatchableGenerator(
    bus=7, p_min_mw=2, p_max_mw=12, q_min_mvar=-3, q_max_mvar=4, cost_coeffs=(7, 4, 0.5)
)


@dataclass(frozen=True)
class Probe:
    name: str
    p: tuple
    q: tuple
    delta: float = 0.5
    generator: bool = False
    store: str = ""
    hourly: bool = False

    def units(self):
        units = dict(generators=[GEN] if self.generator else [])
        for kind in self.store:
            fixed = self.hourly or self.name.endswith("fixed") or self.name == "mixed"
            ideal = kind == "I"
            cap = (5 if ideal else 4.5) if fixed and not self.hourly else 20
            start = 3 if cap < 20 else 10
            end = (3.5 if ideal else 1.5) if not self.hourly else 10
            kwargs = dict(
                bus=7,
                device_id=kind,
                apparent_power_rating=5,
                capacity=cap,
                initial_soc=start,
                aging_weight=0.01 if self.hourly else 1,
                terminal_constraint="equality" if fixed else None,
                terminal_soc=end if fixed else None,
            )
            if ideal:
                units["storage_units"] = [StorageUnitIdeal(**kwargs)]
            else:
                units["lossy_storage_units"] = [
                    StorageUnitLossy(
                        **kwargs,
                        charge_efficiency=0.95 if self.hourly else 0.75,
                        discharge_efficiency=0.95 if self.hourly else 0.5,
                        self_discharge_per_month=0.02 if self.hourly else 0,
                    )
                ]
        return units


PROBES = (
    Probe("gen_min", (-2,), (-3,), generator=True),
    Probe("gen_interior", (9,), (2,), generator=True),
    Probe("gen_max", (24,), (0,), generator=True),
    Probe("ideal_fixed", (3, 14), (3, -4), store="I"),
    Probe("lossy_fixed", (1, 24), (3, -4), store="L"),
    Probe("ideal_free", (-5, 0, 4), (-3, 0, 4), store="I"),
    Probe("lossy_free", (-5, 0, 4), (-3, 0, 4), store="L"),
    Probe("mixed", (1, 24), (3, -4), generator=True, store="IL"),
    Probe("hourly_ideal", (5, 40), (0, 0), 1.0, store="I", hourly=True),
    Probe("hourly_lossy", (5, 40), (0, 0), 1.0, store="L", hourly=True),
)


def hourly_control(lossy, p):
    """Arizona's independent box support is tight for these zero-Q prices."""
    d = SimpleNamespace(
        M=BASE,
        T=2,
        bat=[0],
        buses=[0],
        caps=[20],
        cost=[[0, 0, 0]],
        pmax=np.full((2, 1), 5 / BASE),
        pmin=np.full((2, 1), -5 / BASE),
        study=SimpleNamespace(lossy=lossy, throughput=True, cyclic=False),
    )
    rho, alpha, beta = support.factors(d)
    w = F(0.01)
    # Charge at rating, then return exactly to half-full with a partial discharge.
    e1 = rho * 10 + 5 * alpha
    discharge = (rho * e1 - 10) / beta
    assert 0 <= e1 <= 20 and 0 <= discharge <= 5
    feasible = (w + p[0]) * 5 + (w - p[1]) * discharge
    g = (p[1] - w) / beta
    assert alpha * rho * g >= p[0] + w and g >= 0
    # gamma = (rho*g, g) zeros the interior state and final discharge
    # coefficients. The legacy function accepts binary64 price proposals.
    lower, _ = support.storage(d, np.array(p)[:, None], [[rho * g, g]])
    assert 0 <= feasible - lower < F(1, 10**10)
    return feasible, lower


def battery_control(probe, unit):
    """Prove the candidate attains its adjusted-cost bound on both disks."""
    fixed = unit.terminal_soc is not None
    alpha = F(getattr(unit, "charge_efficiency", 1))
    beta = 1 / F(getattr(unit, "discharge_efficiency", 1))
    dt, w = F(probe.delta), F(unit.aging_weight)
    gamma = (
        (F(probe.p[0] + 5) / alpha, F(probe.p[1] - 4) / beta) if fixed else (F(0),) * 3
    )
    b = (-4, 3) if fixed else (-4, 0, 3)
    e = F(unit.initial_soc)
    cost = F(0)
    lower = -gamma[0] * e
    for t, (v, p, q, g) in enumerate(zip(b, probe.p, probe.q, gamma, strict=True)):
        assert g >= 0 and v * v + q * q <= 25
        e -= dt * v * (beta if v > 0 else alpha)
        assert 0 <= e <= unit.capacity
        cost += dt * (w * abs(v) - p * v - q * q)
        # On each half-disk minimize the linear adjusted cost by Cauchy-Schwarz.
        a = max(F(0), p - beta * g - w, alpha * g - p - w)
        assert a * a + q * q == (25 if v else 0)
        lower -= dt * 5 * (5 if v else 0)
        if t + 1 < len(gamma):
            lower += F(unit.capacity) * min(0, g - gamma[t + 1])
    if fixed:
        assert e == unit.terminal_soc
        lower += gamma[-1] * e
    assert lower == cost
    return cost


def reference(probe):
    units = probe.units()
    if probe.hourly:
        return hourly_control(probe.store == "L", probe.p)
    total = F(0)
    if probe.generator:
        for p, q in zip(probe.p, probe.q, strict=True):
            total += F(probe.delta) * (
                support.quadratic(F(1, 2), 4 - p, 7, 2, 12) - max(-3 * q, 4 * q)
            )
    for key in ("storage_units", "lossy_storage_units"):
        for unit in units.get(key, []):
            total += battery_control(probe, unit)
    return total, total
