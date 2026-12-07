"""Time-dependent battery limits through the shared component bindings."""

from dataclasses import replace
import warnings

import cvxpy as cp
import numpy as np
import pandas as pd
import pytest

from cvxopf import (
    NumericalPreparation, OPFOptions, StorageUnitIdeal, StorageUnitLossy,
    audit_socp_relaxation, build_opf, build_opf_multistep, extract_results,
    gen_from_matpower,
)
from cvxopf import storage, storage_lossy
from cvxopf.testcases import case9


FORMULATIONS = ("ac", "socp", "lossy_dc", "singlenode_dc")
FIELDS = ("apparent_power_rating", "capacity")


def _unit(kind, **fields):
    values = dict(bus=1, apparent_power_rating=10., capacity=10., initial_soc=0.,
                  device_id="battery")
    values.update(fields)
    if kind == "ideal":
        return StorageUnitIdeal(**values)
    return StorageUnitLossy(charge_efficiency=1., discharge_efficiency=1.,
                            self_discharge_per_month=0., **values)


def _build(kind, formulation, assembly, units, *, T=3, prepared=False):
    case = case9()
    generators = gen_from_matpower(case["gen"], case["gencost"])
    for generator in generators:
        generator.cost_coeffs = (0., 10. if assembly == "single" else (10., 20., 50.)[:T])
    policy = NumericalPreparation(
        exact_fixed_boxes=prepared,
        normalize_device_limits=prepared and formulation in ("ac", "socp"),
        canonical_scaling="joint5" if prepared and formulation != "ac" else "none",
        cost_coordinates=prepared and formulation == "ac",
        objective_assembly=("component_first" if prepared and formulation == "ac"
                            and assembly == "vectorized" else "hourly"),
    )
    kwargs = dict(formulation=formulation, generators=generators, delta=.5,
                  options=OPFOptions(numerical_preparation=policy),
                  **{"storage" if kind == "ideal" else "lossy_storage": units})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        if assembly == "single":
            return build_opf(case, **kwargs)
        p = pd.DataFrame(np.tile(case["bus"][:, 2], (T, 1)))
        q = pd.DataFrame(np.tile(case["bus"][:, 3], (T, 1))) if formulation in ("ac", "socp") else None
        return build_opf_multistep(case, p, q, T=T, temporal_assembly=assembly, **kwargs)


def _solve(build):
    # Resolve the small throughput term against the much larger generator cost
    # before applying the unchanged physical split-operation diagnostic.
    kwargs = {} if build.formulation == "ac" else dict(tol_gap_rel=1e-10, tol_gap_abs=1e-10)
    build.solve(**kwargs)


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("bad", [True, None, (), (1.,), (1., 2., 3., 4.),
                                   ((1.,), (2.,), (3.,)), (1., np.nan, 2.),
                                   (1., np.inf, 2.), (True, False, True),
                                   ("1", "2", "3"), (1j, 2j, 3j), (1., -1., 2.)])
def test_invalid_limits_rejected_before_solve(kind, field, bad):
    with pytest.raises(ValueError, match=field):
        _build(kind, "singlenode_dc", "vectorized", [_unit(kind, **{field: bad})])


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("field", FIELDS)
def test_single_step_requires_one_element(kind, field):
    with pytest.raises(ValueError, match=field):
        _build(kind, "singlenode_dc", "single", [_unit(kind, **{field: (1., 2.)})])


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("formulation", FORMULATIONS)
@pytest.mark.parametrize("assembly", ("stepwise", "vectorized"))
@pytest.mark.parametrize("prepared", (False, True))
@pytest.mark.parametrize("rating,capacity,expected", [
    ((8., 0., 8.), (2., 2., 0.), (-4., 0., 4.)),  # Energy limits charging.
    ((3., 0., 8.), (4., 4., 0.), (-3., 0., 3.)),  # Power limits charging.
])
def test_dispatch_obeys_power_and_energy_trajectories(
    kind, formulation, assembly, prepared, rating, capacity, expected,
):
    unit = _unit(kind, apparent_power_rating=rating, capacity=capacity)
    build = _build(kind, formulation, assembly, [unit], prepared=prepared)
    assert build.expressions["generator_cost"].is_convex()
    cycling = build.expressions["storage_cost" if kind == "ideal" else "ls_cost"]
    assert cycling.is_convex() and cycling.is_dcp()
    if formulation != "ac":
        assert build.prob.is_dcp()
    _solve(build)
    result = extract_results(build)
    assert result["status"] in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)
    power_key, soc_key = ("b", "soc") if kind == "ideal" else ("ls_b", "ls_soc")
    b, soc = result[power_key][:, 0], result[soc_key][:, 0]
    np.testing.assert_allclose(b, expected, atol=2e-4)
    assert np.all(soc <= np.array(capacity) + 1e-5)
    assert np.min(soc) >= -1e-5
    previous = np.r_[unit.initial_soc, soc[:-1]]
    np.testing.assert_allclose(soc, previous - .5 * b, atol=1e-5)
    if formulation in ("ac", "socp"):
        bq = result["b_q" if kind == "ideal" else "ls_b_q"][:, 0]
        assert np.all(np.hypot(b, bq) <= np.array(rating) + 2e-4)
    generation_cost = .5 * np.sum(result["Pg"] * np.array([10., 20., 50.])[:, None])
    assert build.expressions["generator_cost"].value == pytest.approx(generation_cost, rel=1e-8)
    throughput = abs(b) if kind == "ideal" else result["ls_p_ch"][:, 0] + result["ls_p_dis"][:, 0]
    assert cycling.value == pytest.approx(.5 * unit.aging_weight * throughput.sum(), abs=1e-8)
    if formulation == "singlenode_dc":
        assert result["objective"] == pytest.approx(generation_cost + cycling.value, rel=1e-7)
    if formulation == "socp":
        audit = audit_socp_relaxation(build)
        prefix = "storage" if kind == "ideal" else "lossy_storage"
        for channel in ("capability", "energy", "transition"):
            assert audit["residuals"][f"{prefix}_{channel}"]["passed"]
        # A forged result must fail the scheduled limit in the affected interval.
        for key, channel in ((power_key, "capability"), (soc_key, "energy")):
            wrong = dict(result)
            if kind == "lossy" and key == power_key:
                wrong["ls_p_dis"] = result["ls_p_dis"].copy()
                wrong["ls_p_dis"][1, 0] = 1.
            else:
                wrong[key] = result[key].copy()
                wrong[key][1 if channel == "capability" else 2, 0] = 1.
            assert not audit_socp_relaxation(build, results=wrong)["residuals"][f"{prefix}_{channel}"]["passed"]


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("formulation", FORMULATIONS)
@pytest.mark.parametrize("assembly", ("single", "stepwise", "vectorized"))
def test_t1_schedule_bounds_both_energy_boundaries(kind, formulation, assembly):
    unit = _unit(kind, initial_soc=1.,
                 apparent_power_rating=(2.,), capacity=(1.,))
    build = _build(kind, formulation, assembly, [unit], T=1, prepared=True)
    _solve(build)
    result = extract_results(build)
    assert result["status"] in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)
    power_key, soc_key = ("b", "soc") if kind == "ideal" else ("ls_b", "ls_soc")
    np.testing.assert_allclose(result[power_key], 2., atol=2e-4)
    np.testing.assert_allclose(result[soc_key], 0., atol=1e-5)


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("formulation", FORMULATIONS)
@pytest.mark.parametrize("assembly", ("single", "stepwise", "vectorized"))
def test_initial_soc_must_fit_first_capacity_entry(kind, formulation, assembly):
    T = 1 if assembly == "single" else 3
    unit = _unit(kind, initial_soc=1.5, capacity=(1., 2., 3.)[:T])
    with pytest.raises(ValueError, match="initial_soc.*capacity.*first step"):
        _build(kind, formulation, assembly, [unit], T=T)


@pytest.mark.parametrize("formulation", FORMULATIONS)
@pytest.mark.parametrize("assembly", ("stepwise", "vectorized"))
def test_lossy_dynamics_with_scheduled_limits(formulation, assembly):
    unit = replace(
        _unit("lossy", apparent_power_rating=(8., 0., 8.), capacity=(2., 2., 0.)),
        charge_efficiency=.8, discharge_efficiency=.9, self_discharge_per_month=.01,
    )
    build = _build("lossy", formulation, assembly, [unit], prepared=True)
    _solve(build)
    result = extract_results(build)
    assert result["status"] in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)
    retention = (1 - .01) ** (.5 / 730.)
    soc = result["ls_soc"][:, 0]
    expected_soc = retention * np.r_[0., soc[:-1]] + .5 * (
        .8 * result["ls_p_ch"][:, 0] - result["ls_p_dis"][:, 0] / .9
    )
    np.testing.assert_allclose(soc, expected_soc, atol=1e-5)
    np.testing.assert_allclose(soc, [2., 2. * retention, 0.], atol=2e-4)
    np.testing.assert_allclose(result["ls_b"][:, 0], [-5., 0., 3.6 * retention**2], atol=2e-4)


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("assembly", ("stepwise", "vectorized"))
@pytest.mark.parametrize("field,series,expected", [
    ("capacity", (2., 2., 0.), [-4., 0., 4.]),
    ("apparent_power_rating", (3., 0., 8.), [-3., 0., 3.]),
])
def test_one_scheduled_limit_preserves_other_scalar_limit(kind, assembly, field, series, expected):
    build = _build(kind, "singlenode_dc", assembly, [_unit(kind, **{field: series})])
    _solve(build)
    result = extract_results(build)
    np.testing.assert_allclose(result["b" if kind == "ideal" else "ls_b"][:, 0], expected, atol=2e-4)


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("vectorized", (False, True))
@pytest.mark.parametrize("use_soc", (False, True))
@pytest.mark.parametrize("rating", ((0., 0.), (0., 3.)))
def test_zero_rating_normalization_and_device_dcp(kind, vectorized, use_soc, rating):
    units = [_unit(kind), _unit(kind, device_id="other")]
    shape = (2, 3) if vectorized else (2,)
    rating = np.array(rating)[:, None] if vectorized else np.array(rating)
    b, bq, soc = (cp.Variable(shape) for _ in range(3))
    if kind == "ideal":
        constraints = storage.ac_operating_constraints(
            units, b, bq, soc, normalize_limits=True, use_soc=use_soc,
            rating=rating, capacity=np.ones(shape),
        )
        b.value = np.ones(shape)
    else:
        discharge = cp.Variable(shape)
        constraints = storage_lossy.operating_constraints(
            units, b, discharge, soc, bq, normalize_limits=True, use_soc=use_soc,
            rating=rating, capacity=np.ones(shape),
        )
        b.value = np.zeros(shape)
        discharge.value = np.ones(shape)
    bq.value, soc.value = np.zeros(shape), np.zeros(shape)
    assert all(constraint.is_dcp() for constraint in constraints)
    assert max(np.max(constraint.violation()) for constraint in constraints) >= 1.


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("assembly", ("single", "stepwise", "vectorized"))
def test_mixed_fleet_static_fallback_and_input_snapshot(kind, assembly):
    T = 1 if assembly == "single" else 3
    rating, capacity = np.arange(T, dtype=float), np.arange(T, dtype=float)
    dynamic = _unit(kind, apparent_power_rating=rating, capacity=capacity)
    fixed = _unit(kind, apparent_power_rating=7., capacity=9., device_id="fixed")
    build = _build(kind, "singlenode_dc", assembly, [dynamic, fixed], T=T)
    prefix = "storage" if kind == "ideal" else "ls"
    for field in ("apparent_power_rating", "capacity"):
        source = rating if field == "apparent_power_rating" else capacity
        expected = np.column_stack([source.copy(), np.full(T, getattr(fixed, field))])
        source[:] = 999.
        np.testing.assert_array_equal(build.data[f"{prefix}_{field}_series"], expected)
        np.testing.assert_array_equal(build.data[f"{prefix}_{field}"], expected[0])
    _solve(build)
    result = extract_results(build)
    power = np.asarray(result["b" if kind == "ideal" else "ls_b"]).reshape(T, 2)
    soc = np.asarray(result["soc" if kind == "ideal" else "ls_soc"]).reshape(T, 2)
    # The solved graph must retain its original limits after source mutation.
    assert np.all(abs(power[:, 0]) <= np.arange(T) + 1e-5)
    assert np.all(soc[:, 0] <= np.arange(T) + 1e-5)


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("formulation", FORMULATIONS)
@pytest.mark.parametrize("assembly", ("stepwise", "vectorized"))
def test_boundary_conditions_use_first_and_last_capacity_entries(kind, formulation, assembly):
    unit = _unit(kind, initial_soc=2., capacity=(2., 3., 4.),
                 terminal_soc=4., terminal_constraint="equality")
    build = _build(kind, formulation, assembly, [unit])
    _solve(build)
    result = extract_results(build)
    assert result["status"] in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)
    np.testing.assert_allclose(result["soc" if kind == "ideal" else "ls_soc"][-1], 4., atol=1e-5)
    with pytest.raises(ValueError, match="terminal_soc.*capacity at the final step"):
        _build(kind, formulation, assembly, [replace(unit, terminal_soc=5.)])


@pytest.mark.parametrize("kind", ("ideal", "lossy"))
@pytest.mark.parametrize("assembly", ("stepwise", "vectorized"))
def test_capacity_reduction_does_not_remove_stored_energy(kind, assembly):
    unit = _unit(kind, initial_soc=1., capacity=(1., 0.),
                 apparent_power_rating=(0., 0.))
    build = _build(kind, "singlenode_dc", assembly, [unit], T=2)
    build.solve()
    assert build.prob.status == cp.INFEASIBLE


@pytest.mark.parametrize("field", FIELDS)
def test_hierarchy_rejects_storage_series_before_solving(field):
    from tests.test_hierarchical_solver import _inputs
    inputs = _inputs()
    units = list(inputs.storage)
    units[0] = replace(units[0], **{field: (1., 2.)})
    with pytest.raises(ValueError, match="hierarchical control does not yet support storage time series"):
        replace(inputs, storage=tuple(units))


@pytest.mark.parametrize("field", FIELDS)
def test_storage_input_fingerprint_records_each_interval(field):
    from experiments.case118_annual_hierarchy.streaming_runner import _fingerprint_value
    unit = _unit("ideal")
    static = _fingerprint_value(unit)
    assert static[field] == 10.
    setattr(unit, field, (1., 2.))
    assert _fingerprint_value(unit) == dict(static, **{field: [1., 2.]})
