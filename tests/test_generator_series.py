"""Chronological generator costs and capacity across shared device bindings."""

from dataclasses import replace

import cvxpy as cp
import numpy as np
import pandas as pd
import pytest

from cvxopf import (
    DispatchableGenerator, Load, NumericalPreparation, OPFOptions,
    build_opf, build_opf_multistep, extract_results, gen_from_matpower,
)
from cvxopf.generator import _prepare_data, max_generation_marginal_cost, prepared_cost_rate
from cvxopf.testcases import case9


FORMULATIONS = ("ac", "socp", "lossy_dc", "singlenode_dc")
FIELDS = (
    "constant_cost_series", "linear_cost_series", "quadratic_cost_series",
    "p_min_mw_series", "p_max_mw_series", "q_min_mvar_series", "q_max_mvar_series",
)


def _build(formulation, assembly, generators, *, T=3, delta=1., preparation=None):
    case = case9()
    kwargs = dict(formulation=formulation, generators=generators, delta=delta,
                  options=OPFOptions(numerical_preparation=preparation or NumericalPreparation()))
    if assembly == "single":
        return build_opf(case, **kwargs)
    p = pd.DataFrame(np.tile(case["bus"][:, 2], (T, 1)))
    q = pd.DataFrame(np.tile(case["bus"][:, 3], (T, 1))) if formulation in ("ac", "socp") else None
    return build_opf_multistep(case, p, q, T=T, temporal_assembly=assembly, **kwargs)


def _fleet(T):
    generators = gen_from_matpower(case9()["gen"], case9()["gencost"])
    generators[0].constant_cost_series = tuple(3. + np.arange(T))
    generators[0].linear_cost_series = tuple(7. - 10 * np.arange(T))
    # Include a curvature below the static coefficient to catch non-DCP
    # replacement-by-subtraction, and zero curvature in some intervals.
    generators[0].quadratic_cost_series = tuple(.01 * np.arange(T))
    return generators


@pytest.mark.parametrize("formulation", FORMULATIONS)
@pytest.mark.parametrize("assembly,T", [("single", 1), ("stepwise", 1),
                                         ("vectorized", 1), ("stepwise", 3), ("vectorized", 3)])
@pytest.mark.parametrize("delta", [.25, 1., 2.])
def test_cost_replacement_and_dcp_at_prescribed_signed_dispatch(formulation, assembly, T, delta):
    generators = _fleet(T)
    generators[1].cost_type = "piecewise_linear"
    generators[1].cost_coeffs = None
    generators[1].cost_points = ((-200., -400.), (300., 600.))
    generators[2].status = 0
    build = _build(formulation, assembly, generators, T=T, delta=delta)
    mw = np.vstack([np.array([-10., 20., 0.]) + [t, 0, 0] for t in range(T)])
    leaves = build.variables.get("Pg_matrix", build.variables.get("Pg"))
    if assembly == "single":
        leaves.value = mw[0] / 100.
    elif assembly == "vectorized":
        # Public multistep Pg is a list of result views; the owner is matrix.
        matrix = next(v for v in build.prob.variables() if v.shape == (3, T)
                      and v.name().startswith("Pg"))
        matrix.save_value(mw.T / 100.)
    else:
        for leaf, values in zip(leaves, mw, strict=True):
            leaf.value = values / 100.
    expected = 0.
    for t, power in enumerate(mw):
        expected += (generators[0].constant_cost_series[t]
                     + generators[0].linear_cost_series[t] * power[0]
                     + generators[0].quadratic_cost_series[t] * power[0] ** 2
                     + 2 * power[1] + generators[2].cost_coeffs[0])
    cost = build.expressions["generator_cost"]
    assert cost.is_dcp() and cost.is_convex()
    assert cost.value == pytest.approx(delta * expected)
    if formulation != "ac":
        assert build.prob.is_dcp()


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("bad", [1., (), (1.,), (1., 2., 3., 4.),
                                   ((1.,), (2.,), (3.,)), (1., np.nan, 2.),
                                   (1., np.inf, 2.), (True, False, True),
                                   ("1", "2", "3"), (1j, 2j, 3j)])
def test_invalid_series_rejected_before_solve(field, bad):
    generators = _fleet(3)
    setattr(generators[0], field, bad)
    with pytest.raises(ValueError, match=field):
        _build("singlenode_dc", "vectorized", generators)


@pytest.mark.parametrize("field", FIELDS)
def test_single_step_requires_one_element(field):
    generators = _fleet(1)
    setattr(generators[0], field, (1., 2.))
    with pytest.raises(ValueError, match=field):
        _build("singlenode_dc", "single", generators, T=1)


def test_nonconvex_and_pwl_coefficient_series_rejected():
    generators = _fleet(3)
    generators[0].quadratic_cost_series = (0., -.1, .2)
    with pytest.raises(ValueError, match="quadratic_cost_series must be >= 0"):
        _build("singlenode_dc", "vectorized", generators)
    for field in FIELDS[:3]:
        generators = gen_from_matpower(case9()["gen"], case9()["gencost"])
        generators[0] = DispatchableGenerator(bus=1, p_max_mw=300., cost_type="piecewise_linear",
                                             cost_points=((0., 0.), (300., 300.)))
        setattr(generators[0], field, (1., 2., 3.))
        with pytest.raises(ValueError, match="requires polynomial"):
            _build("singlenode_dc", "vectorized", generators)


@pytest.mark.parametrize("pair", [("p_min_mw_series", "p_max_mw_series"),
                                  ("q_min_mvar_series", "q_max_mvar_series")])
def test_bounds_must_be_ordered_each_interval(pair):
    generators = _fleet(3)
    setattr(generators[0], pair[0], (0., 30., 0.))
    setattr(generators[0], pair[1], (10., 20., 10.))
    with pytest.raises(ValueError, match="at every step"):
        _build("singlenode_dc", "vectorized", generators)


@pytest.mark.parametrize("field", FIELDS)
def test_static_marginal_diagnostic_rejects_series(field):
    g = DispatchableGenerator(bus=1, p_max_mw=100., cost_coeffs=(0., 2.))
    setattr(g, field, (1.,))
    with pytest.raises(ValueError, match="Static marginal-cost diagnostic"):
        max_generation_marginal_cost([g])


@pytest.mark.parametrize("formulation", ("socp", "lossy_dc", "singlenode_dc"))
@pytest.mark.parametrize("assembly", ("stepwise", "vectorized"))
@pytest.mark.parametrize("preparation", (
    NumericalPreparation(), NumericalPreparation(exact_fixed_boxes=True),
    NumericalPreparation(exact_fixed_boxes=True, canonical_scaling="joint5"),
))
def test_solved_dispatch_obeys_dynamic_capacity_and_price(formulation, assembly, preparation):
    generators = _fleet(3)
    # Generator 0 is cheaper only at t=0, then expensive, then cheapest but
    # unavailable. A fixed positive output at t=1 exercises exact-box logic.
    generators[0].constant_cost_series = (1., 2., 3.)
    generators[0].linear_cost_series = (1., 1000., 1.)
    generators[0].quadratic_cost_series = (0., 0., 0.)
    generators[0].p_min_mw_series = (0., 50., 0.)
    generators[0].p_max_mw_series = (80., 50., 0.)
    generators[0].q_min_mvar_series = (-200., -150., -100.)
    generators[0].q_max_mvar_series = (200., 150., 100.)
    build = _build(formulation, assembly, generators, delta=.25, preparation=preparation)
    build.solve()
    result = extract_results(build)
    assert result["status"] in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)
    np.testing.assert_allclose(result["Pg"][:, 0], [80., 50., 0.], atol=2e-3)
    np.testing.assert_allclose(build.data["Pgmax_series"][:, 0], [.8, .5, 0.])
    pg = result["Pg"]
    rates = np.array([1., 2., 3.]) + np.array([1., 1000., 1.]) * pg[:, 0]
    for k in (1, 2):
        c0, c1, c2 = generators[k].cost_coeffs
        rates += c0 + c1 * pg[:, k] + c2 * pg[:, k] ** 2
    assert build.expressions["generator_cost"].value == pytest.approx(.25 * rates.sum(), rel=1e-8)
    if formulation == "socp":
        from cvxopf import audit_socp_relaxation
        audit = audit_socp_relaxation(build)
        # A forged result inside the static box must still fail the dynamic box.
        wrong = dict(result, Pg=pg.copy())
        wrong["Pg"][2, 0] = 1.
        bad = audit_socp_relaxation(build, results=wrong)
        assert audit["residuals"]["generator_p"]["passed"]
        assert not bad["residuals"]["generator_p"]["passed"]
        wrong = dict(result, Qg=result["Qg"].copy())
        wrong["Qg"][2, 0] = 101.
        bad = audit_socp_relaxation(build, results=wrong)
        assert audit["residuals"]["generator_q"]["passed"]
        assert not bad["residuals"]["generator_q"]["passed"]


@pytest.mark.parametrize("formulation", FORMULATIONS)
@pytest.mark.parametrize("assembly", ("single", "stepwise", "vectorized"))
def test_out_of_service_bounds_stay_zero(formulation, assembly):
    generators = _fleet(1)
    generators[0].status = 0
    generators[0].p_max_mw_series = (100.,)
    generators[0].q_max_mvar_series = (100.,)
    build = _build(formulation, assembly, generators, T=1)
    assert build.data["Pgmax_series"][0, 0] == 0.
    if formulation in ("ac", "socp"):
        assert build.data["Qgmax_series"][0, 0] == 0.
    assert np.all(build.data["Cg"][:, 0] == 0.)


@pytest.mark.parametrize("field", FIELDS)
def test_hierarchy_rejects_series_before_any_solve(field):
    from tests.test_hierarchical_solver import _inputs
    inputs = _inputs()
    generators = list(inputs.generators)
    setattr(generators[0], field, (1., 2.))
    with pytest.raises(ValueError, match="hierarchical control does not yet support generator time series"):
        replace(inputs, generators=tuple(generators))


@pytest.mark.parametrize("assembly,component_first", (("single", False), ("stepwise", False),
                                                     ("vectorized", False), ("vectorized", True)))
def test_ac_prepared_solve_retains_dynamic_costs_and_capacity(assembly, component_first):
    T = 1 if assembly == "single" else 2
    generators = _fleet(T)
    generators[0].p_min_mw_series = (100.,) + (0.,) * (T - 1)
    generators[0].p_max_mw_series = (100.,) * T
    prep = NumericalPreparation(exact_fixed_boxes=True, normalize_device_limits=True,
                                cost_coordinates=True,
                                objective_assembly="component_first" if component_first else "hourly")
    build = _build("ac", assembly, generators, T=T, delta=.25, preparation=prep)
    build.solve()
    result = extract_results(build)
    assert result["status"] in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)
    pg = np.asarray(result["Pg"]).reshape(T, 3)
    rates = np.zeros(T)
    for t in range(T):
        for k, g in enumerate(generators):
            coeffs = [getattr(g, name)[t] if getattr(g, name) is not None else g.cost_coeffs[i]
                      for i, name in enumerate(FIELDS[:3])]
            rates[t] += sum(c * pg[t, k] ** power for power, c in enumerate(coeffs))
    assert np.max(pg[:, 0]) <= 100. + 1e-4
    assert build.expressions["generator_cost"].value == pytest.approx(.25 * rates.sum(), rel=1e-8)
    assert result["objective"] == pytest.approx(.25 * rates.sum(), rel=1e-6)


@pytest.mark.parametrize("assembly", ("stepwise", "vectorized"))
def test_signed_exchange_and_negative_prices(assembly):
    generators = [DispatchableGenerator(bus=1, p_min_mw=-10., p_max_mw=10.,
                                        cost_coeffs=(2., 999.), linear_cost_series=(5., -3., 0.))]
    build = build_opf_multistep(case9(), T=3, formulation="singlenode_dc",
                               generators=generators, loads=[Load(bus=1, p_load_mw=0., device_id="net")],
                               df_load_p=pd.DataFrame({"net": [2., -4., 1.]}),
                               delta=.25, temporal_assembly=assembly)
    build.solve()
    result = extract_results(build)
    np.testing.assert_allclose(result["Pg"][:, 0], [2., -4., 1.], atol=1e-6)
    assert result["objective"] == pytest.approx(.25 * (6. + 10. + 12.))


@pytest.mark.parametrize("coeffs", (None, (4.,), (4., 3.), (4., 3., .5)))
@pytest.mark.parametrize("field,power", tuple(zip(FIELDS[:3], range(3))))
def test_selective_override_keeps_unspecified_static_terms(coeffs, field, power):
    g = DispatchableGenerator(bus=1, p_max_mw=50., cost_coeffs=coeffs)
    series = (1., 0., 2.)
    setattr(g, field, series)
    prepared = _prepare_data([g], 10., 1, {1: 0}, {1}, horizon_steps=3)
    pg = np.array([[2., -3., 4.]])
    rate = prepared_cost_rate(prepared, cp.Constant(pg))
    expected = np.zeros(3)
    for exponent in range(3):
        c = (series if exponent == power else
             coeffs[exponent] if coeffs is not None and exponent < len(coeffs) else 0.)
        expected += np.asarray(c) * pg[0] ** exponent
    np.testing.assert_allclose(rate.value, expected)
    assert rate.shape == (3,) and rate.is_convex()


@pytest.mark.parametrize("assembly", ("single", "stepwise", "vectorized"))
def test_build_copies_sources_and_preserves_static_metadata(assembly):
    generators = _fleet(1)
    price = np.array([7.])
    generators[0].linear_cost_series = price
    limit = np.array([123.])
    generators[0].p_max_mw_series = limit
    build = _build("singlenode_dc", assembly, generators, T=1)
    cost = build.expressions["generator_cost"]
    owner = next(v for v in build.prob.variables() if v.name().startswith("Pg"))
    owner.save_value(np.ones(owner.shape))
    expected = cost.value
    price[:] = 999.
    limit[:] = 1.
    assert cost.value == expected
    np.testing.assert_allclose(build.data["Pgmax_series"][:, 0], [1.23])
    assert build.data["Pgmax"][0] == 2.5  # Static MATPOWER capacity, 250 MW.


@pytest.mark.parametrize("field", FIELDS)
def test_historical_static_fingerprints_omit_only_absent_new_fields(field):
    from dataclasses import asdict
    from experiments.case118_annual_hierarchy.streaming_runner import _fingerprint_value
    g = DispatchableGenerator(bus=1, p_max_mw=100., cost_coeffs=(0., 5.))
    static = {key: value for key, value in asdict(g).items() if key not in FIELDS}
    assert _fingerprint_value(g) == _fingerprint_value(static)
    setattr(g, field, (1., 2.))
    changed = _fingerprint_value(g)
    assert changed[field] == [1., 2.]
    assert changed != _fingerprint_value(static)
