"""Per-interval power and energy limits for both battery models."""

from dataclasses import replace

import cvxpy as cp
import numpy as np
import pytest

from cvxopf import (
    NumericalPreparation, OPFOptions, StorageUnitIdeal, StorageUnitLossy,
    build_opf_multistep, extract_results, gen_from_matpower,
)
from cvxopf.load import loads_from_matpower
from cvxopf.testcases import case9


def _unit(kind, **changes):
    fields = dict(bus=1, apparent_power_rating=10., capacity=10., initial_soc=0.)
    fields.update(changes)
    if kind == "ideal":
        return StorageUnitIdeal(**fields)
    return StorageUnitLossy(charge_efficiency=1., discharge_efficiency=1.,
                            self_discharge_per_month=0., **fields)


def _build(kind, units, formulation="singlenode_dc", assembly="vectorized"):
    case = case9()
    generators = gen_from_matpower(case["gen"], case["gencost"])
    for generator in generators:
        generator.cost_coeffs = (0., (10., 20., 50.))
    return build_opf_multistep(
        case, T=3, delta=.5, formulation=formulation, temporal_assembly=assembly,
        loads=loads_from_matpower(case["bus"]), generators=generators,
        options=OPFOptions(numerical_preparation=NumericalPreparation(
            normalize_device_limits=formulation in ("ac", "socp"),
        )),
        **{"storage" if kind == "ideal" else "lossy_storage": units},
    )


@pytest.mark.parametrize("kind", ["ideal", "lossy"])
@pytest.mark.parametrize("formulation, assembly", [
    ("ac", "stepwise"), ("socp", "vectorized"), ("lossy_dc", "stepwise"), ("singlenode_dc", "vectorized"),
])
@pytest.mark.parametrize("rating, capacity, expected", [
    ((8., 0., 8.), (2., 2., 0.), [-4., 0., 4.]),  # Energy limits charging.
    ((3., 0., 8.), 4., [-3., 0., 3.]),            # Power limits charging.
])
def test_battery_dispatch_obeys_each_limit(kind, formulation, assembly, rating, capacity, expected):
    unit = _unit(kind, apparent_power_rating=rating, capacity=capacity)
    build = _build(kind, [unit], formulation, assembly)
    build.solve(**({} if formulation == "ac" else {"tol_gap_rel": 1e-10, "tol_gap_abs": 1e-10}))
    result = extract_results(build)
    assert result["status"] in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)
    key = "" if kind == "ideal" else "ls_"
    power, energy = result[key + "b"][:, 0], result[key + "soc"][:, 0]
    np.testing.assert_allclose(power, expected, atol=2e-4)
    np.testing.assert_allclose(energy, unit.initial_soc - .5 * np.cumsum(power), atol=1e-5)
    assert np.all(energy <= np.asarray(capacity) + 1e-5)
    if formulation in ("ac", "socp"):
        assert np.all(np.hypot(power, result[key + "b_q"][:, 0]) <= np.asarray(rating) + 2e-4)


@pytest.mark.parametrize("kind", ["ideal", "lossy"])
def test_only_varying_battery_limits_create_profiles(kind):
    zero = _unit(kind, capacity=[0.] * 3, apparent_power_rating=[0.] * 3)
    source = np.array([4., 1., 3.])
    other = _unit(kind, capacity=source)
    prefix = "storage" if kind == "ideal" else "ls"
    data = _build(kind, [zero, other]).data
    source[:] = 99.
    assert f"{prefix}_apparent_power_rating_series" not in data
    np.testing.assert_array_equal(data[f"{prefix}_apparent_power_rating"], [0., 10.])
    np.testing.assert_array_equal(data[f"{prefix}_capacity_series"], [[0., 4.], [0., 1.], [0., 3.]])


@pytest.mark.parametrize("fields, message", [
    ({"capacity": [1., 1.]}, "exactly 3"),
    ({"apparent_power_rating": [1., -1., 1.]}, ">= 0"),
    ({"initial_soc": 2.}, "initial_soc.*first step"),
    ({"terminal_soc": 2., "terminal_constraint": "equality"}, "terminal_soc.*final step"),
])
def test_storage_validates_interval_and_boundary_limits(fields, message):
    unit = replace(_unit("ideal", capacity=(1., 3., 1.)), **fields)
    with pytest.raises(ValueError, match=message):
        _build("ideal", [unit])
