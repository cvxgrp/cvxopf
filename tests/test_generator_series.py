"""Time-dependent generator offers and bounds through the public OPF builders."""

from dataclasses import replace

import cvxpy as cp
import numpy as np
import pytest

from cvxopf import DispatchableGenerator, build_opf, build_opf_multistep, extract_results, gen_from_matpower
from cvxopf.generator import _prepare_data, prepared_cost_rate
from cvxopf.load import loads_from_matpower
from cvxopf.testcases import case9


@pytest.mark.parametrize("formulation", ["ac", "socp", "lossy_dc", "singlenode_dc"])
@pytest.mark.parametrize("assembly", ["stepwise", "vectorized"])
def test_hourly_offers_and_limits_match_independent_static_solves(formulation, assembly):
    case = case9()
    first, second, third = gen_from_matpower(case["gen"], case["gencost"])
    caps = (100., 55.)
    coefficients = ((3., 5.), (1., 2.), (.002, .004))
    curves = (((0, 0), (100, 200)), ((0, 5), (40, 85), (200, 3285)))
    first = replace(first, p_max_mw=caps, cost_coeffs=coefficients)
    second = replace(second, cost_type="piecewise_linear", cost_coeffs=None, cost_points=curves)
    build = build_opf_multistep(
        case, T=2, delta=.5, formulation=formulation, temporal_assembly=assembly,
        loads=loads_from_matpower(case["bus"]), generators=[first, second, third],
    )
    build.solve()
    result = extract_results(build)
    assert result["status"] == cp.OPTIMAL
    np.testing.assert_allclose(result["Pg"][:, 0], caps, atol=2e-3)

    total_cost = 0.
    for t in range(2):
        units = [replace(first, p_max_mw=caps[t], cost_coeffs=tuple(c[t] for c in coefficients)),
                 replace(second, cost_points=curves[t]), third]
        reference = build_opf(case, formulation=formulation, delta=.5, generators=units)
        reference.solve()
        single = extract_results(reference)
        assert single["status"] == cp.OPTIMAL
        np.testing.assert_allclose(result["Pg"][t], single["Pg"], atol=2e-3)
        total_cost += reference.expressions["generator_cost"].value
    assert build.expressions["generator_cost"].value == pytest.approx(total_cost, rel=1e-7)


def _prepare(generators, steps):
    return _prepare_data(generators, 1., 1, {1: 0}, {1}, horizon_steps=steps)


def test_only_effective_changes_create_profiles():
    fixed_curve = ((0., 0.), (50., 100.))
    fixed = DispatchableGenerator(1, [50.] * 3, cost_type="piecewise_linear",
                                  cost_points=np.tile(fixed_curve, (3, 1, 1)))
    offline = DispatchableGenerator(1, [30., 10., 30.], status=0, cost_coeffs=(0., [1.] * 3))
    assert not any(k.endswith("_series") for k in _prepare([fixed, offline], 3))

    higher = np.nextafter(2., 3.)
    price = np.array([2., higher, 2.])
    varying = DispatchableGenerator(1, [50., 40., 50.], p_min_mw=[1.] * 3,
                                    cost_coeffs=([0.] * 3, price, .5))
    data = _prepare([fixed, varying, offline], 3)
    price[:] = 0.
    assert {k for k in data if k.endswith("_series")} == {"Pgmax_series", "_generator_cost_series"}
    np.testing.assert_array_equal(data["Pgmax_series"], [[50, 50, 0], [50, 40, 0], [50, 50, 0]])
    costs = data["_generator_cost_series"]
    assert set(costs) == {1} and set(costs[1]) == {1}
    np.testing.assert_array_equal(costs[1][1], [2., higher, 2.])


def test_pwl_only_varies_the_changed_slope():
    cheap, dear = ((0, 0), (40, 80), (80, 160)), ((0, 0), (40, 80), (80, 240))
    offers = np.array([cheap, dear, cheap, dear])
    unit = DispatchableGenerator(1, 80., cost_type="piecewise_linear", cost_points=offers)
    data = _prepare([unit], 4)
    offers[:] = 0
    power = cp.Variable((1, 4))
    rate = prepared_cost_rate(data, power)
    time_constants = [c.value for c in rate.constants() if c.shape == (4,)]
    assert len(time_constants) == 1
    np.testing.assert_array_equal(time_constants[0], [2., 4., 2., 4.])
    power.value = np.full((1, 4), 60.)
    np.testing.assert_allclose(rate.value, [120., 160., 120., 160.])


def test_scheduled_curves_use_their_own_convex_hull_and_endpoint_slopes():
    curves = (((0, 0), (10, 100), (20, 40)), ((0, 5), (10, -5), (20, 15)), ((0, 3), (10, 33)))
    unit = DispatchableGenerator(1, 80., cost_type="piecewise_linear", cost_points=curves)
    with pytest.warns(UserWarning, match="lower convex hull"):
        data = _prepare([unit], 3)
    power = cp.Constant(np.array([[10., 25., -4.]]))
    np.testing.assert_allclose(prepared_cost_rate(data, power).value, [20., 25., -9.])


def test_one_interval_schedule_uses_static_case_tables():
    case = case9()
    units = gen_from_matpower(case["gen"], case["gencost"])
    curve = ((0., 0.), (100., 200.))
    units[0] = replace(units[0], p_max_mw=[70.], cost_type="piecewise_linear",
                       cost_coeffs=None, cost_points=[curve])
    data = build_opf(case, formulation="lossy_dc", generators=units).data
    assert "Pgmax_series" not in data
    assert data["Pgmax"][0] == pytest.approx(70. / case["baseMVA"])
    np.testing.assert_array_equal(data["gencost"][0, 3:8], [2, 0, 0, 100, 200])


@pytest.mark.parametrize("fields, message", [
    ({"p_max_mw": [10.]}, "exactly 2"),
    ({"p_max_mw": [[10.], [10.]]}, "one-dimensional"),
    ({"p_min_mw": 15., "p_max_mw": [20., 10.]}, "p_min_mw"),
    ({"cost_coeffs": (0., [2., np.nan])}, "finite"),
    ({"cost_coeffs": (0., 2., [.01, -.01])}, "c2"),
    ({"cost_type": "piecewise_linear", "cost_points": [[(0, 0), (10, 10)]]}, "exactly 2 curves"),
    ({"cost_type": "piecewise_linear", "cost_points":
      [[(0, 0), (10, 10)], [(0, 0), (0, 10)]]}, "strictly increasing"),
])
def test_invalid_schedule_fails_before_solve(fields, message):
    unit = replace(DispatchableGenerator(1, 100.), **fields)
    with pytest.raises(ValueError, match=message):
        _prepare([unit], 2)
