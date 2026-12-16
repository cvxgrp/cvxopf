"""Solver-free checks of archived prices and exact physical support lifts."""

from fractions import Fraction as F

import pytest

from experiments.opf_splitting.certificate import evidence, verify, witness
from experiments.opf_splitting.device_substitution import devices
from experiments.opf_splitting.device_transfer import transfer


def archive(name):
    kw = evidence.fixture(name)
    _, idx = witness.st.reindex_case_to_consecutive(kw["case"])
    w = witness.unpack(evidence.run.read(evidence.PORTABLE)[name]["prices"])
    return kw, idx, w


def test_storage_endpoint_paid_once():
    kw, idx, w = archive("case9_valley")
    (unit,) = kw["storage"]
    gamma = F(float(w["gamma"]))
    adjusted = devices.endpoint(kw, w)
    assert adjusted == -2 * gamma != 0
    direct = F(0)
    # Discharge, charge, discharge: net 2 MWh from 20 to 18 MWh.
    for t, power in enumerate((3, -2, 1)):
        b = next(
            b for b in devices.blocks(kw, idx, w, t, F(0)) if b.family == "storage"
        )
        case, offset, charge = devices.priced(b)
        p = F(float(w["p"][t, idx[unit.bus]]))
        assert case.ideal.terminal_constraint is None
        assert case.p == (float(p - gamma),)
        assert offset == 0
        assert charge == F(unit.apparent_power_rating) * abs(F(case.p[0]) - (p - gamma))
        direct -= p * power
        adjusted -= (b.p - b.gamma) * power
    assert direct == adjusted


def test_case14_leaf_chord_and_price_rounding():
    kw, idx, w = archive("case14_ramp")
    _, coefficient = verify.eliminate(kw)
    k = 5 * coefficient
    gens = [b for b in devices.blocks(kw, idx, w, 0, k) if b.family == "generators"]
    (b,) = [g for g in gens if g.leaf]
    assert b.unit.bus == 8 and b.leaf == k > 0
    case, offset, charge = devices.priced(b)
    _, _, model_offset, model_charge = devices.model(b)
    assert (model_offset, model_charge) == (offset, charge)
    lo, hi = F(b.unit.q_min_mvar), F(b.unit.q_max_mvar)
    a = F(b.unit.cost_coeffs[2]) - k
    q = b.q + k * (lo + hi)
    a_hat = F(case.gen.cost_coeffs[2])
    q_hat = F(case.q[0])
    assert (F(float(a)), F(float(q))) == (a_hat, q_hat)
    radius = max(abs(F(b.unit.p_min_mw)), abs(F(b.unit.p_max_mw)))
    expected = max(F(0), a_hat - a) * radius**2 + abs(q_hat - q) * max(abs(lo), abs(hi))
    assert charge == expected > 0
    for Q in (lo, (lo + hi) / 2, hi):
        exact = a * radius**2 - b.q * Q - k * Q**2
        chord = a * radius**2 - q * Q + offset
        assert exact - chord == k * (Q - lo) * (hi - Q)
        assert a_hat * radius**2 - q_hat * Q + offset - charge <= chord <= exact


def feasible(lift, x):
    """Check physical rows, not rounded canonical coefficients."""

    def affine(row):
        return sum(v * (x[i] if i != -1 else 1) for i, v in row.items())

    if any(map(affine, lift.eq)) or any(affine(row) < 0 for row in lift.ge):
        return False
    for cone in lift.soc:
        t, a, b = map(affine, cone)
        if t < 0 or t**2 < a**2 + b**2:
            return False
    return True


def test_zero_available_nd_still_has_full_reactive_disk():
    b = next(
        b
        for b in devices.blocks(*archive("case9_ramp"), 2, F(0))
        if b.family == "nondispatchable"
    )
    assert b.values == (0,)
    _, (_, _, lift, _), offset, charge = devices.model(b)
    assert offset == charge == 0
    radius = F(b.unit.apparent_power_rating)
    assert lift.bounds[:3] == [(0, 0), (-radius, radius), (0, 0)]
    for q in (-radius, radius):
        assert feasible(lift, (0, q, 0, 0, 0, q**2, q))
    assert not feasible(lift, (1, 0, 0, 1, 1, 0, 0))
    assert not feasible(lift, (0, radius + 1, 0, 0, 0, (radius + 1) ** 2, radius + 1))


def test_load_exports_negative_served_power_and_charges_shed_mwh():
    b = next(
        b
        for b in devices.blocks(*archive("case14_ramp"), 1, F(0))
        if b.family == "loads" and b.unit.bus == 4
    )
    P, Q = map(F, b.values)
    assert P > 0 > Q
    _, (_, _, lift, _), offset, charge = devices.model(b)
    assert offset == charge == 0
    assert lift.direction == [b.p, b.q, -1, 0]
    for f in (F(0), F(1, 2), F(1)):
        cost = 10000 * P * f
        point = (-(1 - f) * P, -(1 - f) * Q, cost, f)
        assert feasible(lift, point)
        assert not feasible(lift, (*point[:2], cost - 1, f))


@pytest.mark.parametrize("family", ["loads", "nondispatchable"])
def test_extra_align_rejects_corrupted_coefficient(family):
    b = next(
        b for b in devices.blocks(*archive("case9_ramp"), 1, F(0)) if b.family == family
    )
    K = transfer.extract(*devices.extra_native(b))
    devices.extra_align(b, K)
    K["data"][0] *= 2  # Same sparsity and signs, wrong coefficient.
    with pytest.raises(ValueError):
        devices.extra_align(b, K)
