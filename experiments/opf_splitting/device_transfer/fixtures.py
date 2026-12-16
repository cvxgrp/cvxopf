"""Physical inputs and independent optima. No generated cone coefficients."""

from dataclasses import dataclass, replace
from fractions import Fraction as F

from cvxopf import storage_lossy
from cvxopf.generator import DispatchableGenerator
from cvxopf.storage import StorageUnitIdeal
from cvxopf.storage_lossy import StorageUnitLossy

from ..az_certificate.support import quadratic
from ..device_dual import cases


@dataclass(frozen=True)
class Case:
    name: str
    p: tuple
    q: tuple
    delta: float
    base: int
    gen: DispatchableGenerator | None = None
    ideal: StorageUnitIdeal | None = None
    lossy: StorageUnitLossy | None = None

    def units(self):
        devices = dict(
            generators=self.gen,
            storage_units=self.ideal,
            lossy_storage_units=self.lossy,
        )
        return {
            "generators": [],
            **{k: [v] for k, v in devices.items() if v is not None},
        }


def original(a):
    d = a.units()
    gen, ideal, lossy = (
        d[key][0] if d.get(key) else None
        for key in ("generators", "storage_units", "lossy_storage_units")
    )
    return Case(a.name, a.p, a.q, a.delta, cases.BASE, gen, ideal, lossy)


BID = replace(
    cases.GEN,
    p_min_mw=1.17,
    p_max_mw=11.13,
    q_min_mvar=-3.3,
    q_max_mvar=4.7,
    cost_coeffs=(3.71, 2.93, 0.127),
)
IDEAL = StorageUnitIdeal(
    bus=7,
    device_id="I",
    apparent_power_rating=5.1,
    capacity=20,
    initial_soc=10,
    aging_weight=0.01,
)
LOSSY = StorageUnitLossy(
    bus=7,
    device_id="L",
    apparent_power_rating=5.1,
    capacity=20,
    initial_soc=10,
    aging_weight=0.01,
    charge_efficiency=0.93,
    discharge_efficiency=0.96,
    self_discharge_per_month=0.02,
)


def cycling(T, mixed=False):
    dt = 0.375 if mixed else 1.0

    def fixed(unit, K):
        return replace(
            unit,
            capacity=K,
            initial_soc=K / 2,
            terminal_constraint="equality",
            terminal_soc=K / 2,
            apparent_power_rating=5,
        )

    return Case(
        "mixed100" if mixed else f"lossy_{T}h",
        (5.1, 40.3) * (T // 2),
        (0, 0) + (3, 0) * (T // 2 - 1),
        dt,
        100,
        BID if mixed else None,
        fixed(IDEAL, 4 * dt) if mixed else None,
        fixed(replace(LOSSY, charge_efficiency=0.9375), 3.75 * dt),
    )


OLD = {a.name: a for a in cases.PROBES}
CASES = (
    *map(original, cases.PROBES),
    Case("bid100", (4.55, 18.1, -1.7), (0.22, -7.3, 2.1), 0.3, 100, BID),
    Case("ideal100", (-5.1, 23.7), (0, 0), 0.3, 100, ideal=IDEAL),
    Case("lossy100", (-5.1, 23.7), (0, 0), 0.3, 100, lossy=LOSSY),
    cycling(4, True),
    cycling(24),
    cycling(168),
)


def factors(unit, dt):
    if isinstance(unit, StorageUnitIdeal):
        return F(1), F(1), F(1)
    return (
        F(float(storage_lossy._retention([unit], dt)[0])),
        F(unit.charge_efficiency),
        F(1.0 / unit.discharge_efficiency),
    )


def storage_value(a, unit):
    """Attain a lower bound via energy prices and a disk minimizer at each t."""
    dt, S, K, w = map(
        F, (a.delta, unit.apparent_power_rating, unit.capacity, unit.aging_weight)
    )
    rho, alpha, beta = factors(unit, a.delta)
    E = F(unit.initial_soc)
    primal = lower = prev = F(0)
    free = unit.terminal_soc is None
    for t, (p, q) in enumerate(zip(map(F, a.p), map(F, a.q), strict=True)):
        if free:
            g = F(0)
            b = S if t else -S
            end = rho * E - dt * b * (beta if b > 0 else alpha)
        else:
            end = F(unit.terminal_soc) if t + 1 == len(a.p) else (F(0) if t % 2 else K)
            g = (p - w) / beta if t % 2 else (p + w + (4 if q else 0)) / alpha
            b = (rho * E - end) / (dt * (beta if t % 2 else alpha))
        assert 0 <= end <= K and b * b + q * q <= S * S and g >= 0
        assert end == rho * E - dt * b * (beta if b > 0 else alpha)
        # Nonnegative g and throughput cost exclude any advantage from overlap.
        slope = max(F(0), p - w - beta * g, alpha * g - p - w)
        # q is both the price and chosen MVAr here. Prove exact support contact.
        adjusted = (w * abs(b) - p * b - q * q) + g * b * (beta if b > 0 else alpha)
        assert adjusted <= 0 and adjusted**2 == S * S * (slope**2 + q * q)
        lower += (min(F(0), prev - rho * g) * K if t else -rho * g * E) + dt * adjusted
        primal += dt * (w * abs(b) - p * b - q * q)
        prev, E = g, end
    assert free or E == unit.terminal_soc
    assert (not free or prev == 0) and primal == lower + prev * E
    return primal


def reference(a):
    if a.name in OLD:
        assert original(OLD[a.name]) == a
        return cases.reference(OLD[a.name])[0]
    total = sum((storage_value(a, u) for u in (a.ideal, a.lossy) if u), F(0))
    if a.gen:
        g = a.gen
        c0, c1, c2 = map(F, g.cost_coeffs)
        for p, q in zip(map(F, a.p), map(F, a.q), strict=True):
            total += F(a.delta) * (
                quadratic(c2, c1 - p, c0, F(g.p_min_mw), F(g.p_max_mw))
                - max(q * F(g.q_min_mvar), q * F(g.q_max_mvar))
            )
    return total
