"""Upper proof controls, including one optional owner-data hour."""

from fractions import Fraction as F
from types import SimpleNamespace

import numpy as np
import pytest

from experiments.opf_splitting.az_certificate import upper as u


def test_integer_defect_dominates_fraction_reference():
    # Include a repeated coordinate, negative digits and off-grid entries.
    d2 = u.D**2
    nums = [3 * d2, -d2 + 1, -d2 // 3, -2 * d2 + 13, 5 * d2]
    i, j = [0, 0, 0, 1, 1], [0, 0, 1, 0, 1]
    A = np.zeros((2, 2), object)
    for row, col, v in zip(i, j, nums, strict=True):
        A[row, col] += F(v, d2)
    proposal = np.linalg.inv(np.array(A, float))
    beta, defect = u._inverse((i, j, nums), proposal)
    B = np.vectorize(lambda v: F(round(v * 2**31), 2**31), otypes=[object])(proposal)
    assert beta == max(abs(B).sum(axis=1))
    assert max(abs(np.eye(2, dtype=int) - A @ B).sum(axis=1)) <= defect < F(1, 1000)
    assert u._inverse((i, j, nums), np.zeros((2, 2)))[1] >= 1
    with pytest.raises(ValueError, match="Invalid inverse"):
        u._inverse((i, j, nums), proposal * 2**30)


def test_exact_balance_and_jacobian():
    D = u.D
    # Active and reactive power, reference imaginary voltage and |V|².
    net = ([[(0, 2 * D, 3 * D)]], 5 * D, [F(1, 7), F(0)])
    f, trip = u._system(net, 0, [D, D // 2], [0, 1], [F(1, 9), F(-1)], [0, 1], [(0, D)])
    assert f == [F(5, 2) + F(1, 7) - F(1, 9), F(-11, 4), F(1, 2), F(1, 4)]
    np.testing.assert_array_equal(
        u._jac(trip).toarray(),
        [[4, 2, -1, 0], [-6, -3, 0, -1], [0, 1, 0, 0], [2, 1, 0, 0]],
    )


def test_thermal_angle_interface_and_voltage_controls():
    # A deliberately asymmetric branch: from power 1/4, to magnitude >1.
    buses = np.zeros((2, 13))
    buses[:, 11:13] = [1.2, 0.8]
    adm = SimpleNamespace(
        from_bus=[0], to_bus=[1], yff=[0.25], yft=[0], ytt=[1], ytf=[0]
    )
    d = SimpleNamespace(
        case={"bus": buses},
        adm=adm,
        iface=np.array([0]),
        limit=0.3,
        rate=[1.5],
        angmin=[-0.5],
        angmax=[0.5],
    )
    v = [u.D, u.D, 0, u.D // 8]
    r = u._network_bounds(d, v, 0)
    assert r["interface_abs_pu"] == 0.25
    for key, value, error in (
        ("rate", [1], "Thermal"),
        ("limit", 0.2, "Interface"),
        ("angmin", [-0.1], "Angle"),
    ):
        bad = SimpleNamespace(**(vars(d) | {key: value}))
        with pytest.raises(ValueError, match=error):
            u._network_bounds(bad, v, 0)
    with pytest.raises(ValueError, match="Voltage"):
        u._network_bounds(d, v, u.D // 4)


def test_day_short_hour_zero():
    from experiments.opf_splitting.az_certificate import inputs, support

    if not (inputs.dr.DAY.root / "short/point.json.gz").exists():
        pytest.skip("Arizona day001 archive not present")
    d = inputs.load("day001", "short")
    powers, _, _ = support.schedule(d)
    assert any(p.denominator & (p.denominator - 1) for p in powers[0])
    r = u.hour(d, 0, powers[0])
    assert 0 < r["contraction"] < 1
    assert r["coordinate_radius"] < 1e-12
    assert r["voltage_squared_margin"] > 0
    assert r["angle_margin_rad"] > 0
    assert r["thermal_squared_ratio"] < 1
    assert r["interface_abs_pu"] < d.limit
    assert r["balancing_generator"] not in d.bat
    nongrid = np.setdiff1d(np.arange(len(d.cost)), d.bat)
    cost = sum(np.polyval(d.cost[k], d.p[0, k]) for k in nongrid)
    assert abs(float(F(r["upper"])) - cost) < 0.01
    with pytest.raises(ValueError, match="Fixed battery"):
        u.hour(d, 0, [F(100)] + powers[0][1:])
