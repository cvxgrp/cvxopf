"""Free per-battery energy boundaries, independent of network formulation."""

from dataclasses import replace

import cvxpy as cp
import numpy as np
import pandas as pd
import pytest

from cvxopf import (
    DispatchableGenerator, NumericalPreparation, OPFOptions, SimultaneousOperationError,
    StorageUnitIdeal, StorageUnitLossy, audit_socp_relaxation, build_opf,
    build_opf_multistep, extract_results, recover_socp_voltage,
)
from cvxopf._hierarchical_solver import _complete_start
from cvxopf._socp_initialization import _assign_primal
from cvxopf.testcases import make_singlenode_case
from tests.socp_reference_cases import two_bus


IDEAL = StorageUnitIdeal(1, 10, 4, None, terminal_constraint="cyclic", device_id="ideal")
LOSSY = StorageUnitLossy(1, 10, 4, None, .9, .8, .02,
                         terminal_constraint="cyclic", device_id="lossy")


def _fleet(unit):
    return [
        replace(unit, device_id="hard", initial_soc=1., terminal_constraint="equality",
                terminal_soc=1.),
        unit,
        replace(unit, device_id="soft", initial_soc=3., terminal_constraint=None,
                terminal_soc=2., terminal_cost="quadratic", terminal_weight=5.),
    ]


def _build(formulation, layout="vectorized", steps=2, **kwargs):
    case = two_bus()
    if layout == "single":
        return build_opf(case, formulation=formulation, **kwargs)
    p = pd.DataFrame([case["bus"][:, 2]] * steps)
    q = p * 0 if formulation in {"ac", "socp"} else None
    return build_opf_multistep(case, p, q, T=steps, formulation=formulation,
                               temporal_assembly=layout, **kwargs)


@pytest.mark.parametrize("family, unit", [("storage", IDEAL), ("lossy_storage", LOSSY)])
@pytest.mark.parametrize("changes, field", [
    ({"terminal_constraint": None}, "initial_soc"),
    ({"terminal_constraint": "equality", "terminal_soc": 1.}, "initial_soc"),
    ({"terminal_constraint": "shortfall", "terminal_soc": 1.}, "initial_soc"),
    ({"terminal_constraint": None, "terminal_soc": 1., "terminal_cost": "linear",
      "terminal_weight": 2.}, "initial_soc"),
    ({"initial_soc": 0.}, "initial_soc"),
    ({"terminal_soc": 0.}, "terminal_soc"),
    ({"terminal_cost": "linear"}, "terminal_cost"),
    ({"terminal_weight": 0.}, "terminal_weight"),
])
def test_cyclic_policy_conflicts_name_device_and_field(family, unit, changes, field):
    with pytest.raises(ValueError, match=f"{unit.device_id}.*{field}"):
        build_opf(two_bus(), **{family: [replace(unit, **changes)]})


@pytest.mark.parametrize("formulation", ["singlenode_dc", "lossy_dc", "socp", "ac"])
@pytest.mark.parametrize("layout, steps", [
    ("single", 1), ("stepwise", 1), ("vectorized", 1), ("stepwise", 2), ("vectorized", 2),
])
@pytest.mark.parametrize("families", [("storage",), ("ls",), ("storage", "ls")])
def test_cyclic_builds_have_finite_graphs_and_conditional_results(
    formulation, layout, steps, families
):
    build = _build(formulation, layout, steps,
                   storage=_fleet(IDEAL) if "storage" in families else None,
                   lossy_storage=_fleet(LOSSY)[::-1] if "ls" in families else None)
    assert build.prob.is_dnlp() if formulation == "ac" else build.prob.is_dcp()
    for constant in build.prob.constants():
        value = constant.value
        assert np.isfinite(value.toarray() if hasattr(value, "toarray") else value).all()
    results = extract_results(build)
    for prefix in ("storage", "ls"):
        key = f"{prefix}_initial_soc"
        if prefix not in families:
            assert key not in build.data and key not in results
            continue
        expected = [1., np.nan, 3.] if prefix == "storage" else [3., np.nan, 1.]
        np.testing.assert_equal(build.data[key], expected)
        assert results[key] is None
        assert build.expressions[f"{prefix}_terminal_cost"].is_dcp()


@pytest.mark.parametrize("layout", ["stepwise", "vectorized"])
@pytest.mark.parametrize("demand, cyclic, start, cost", [
    ([4., 0.], True, 1., 10.02), ([0., 4.], True, 0., 10.02),
    ([4., 0.], False, .5, 12.51),
])
def test_two_hour_load_leveling(layout, demand, cyclic, start, cost):
    generator = DispatchableGenerator(bus=1, p_max_mw=4., cost_coeffs=(0., 0., 1.))
    unit = replace(IDEAL, capacity=1., apparent_power_rating=1.)
    if not cyclic:
        unit = replace(unit, initial_soc=start, terminal_soc=start, terminal_constraint="equality")
    build = build_opf_multistep(
        make_singlenode_case(4., [generator]), pd.DataFrame(demand), T=2,
        formulation="singlenode_dc", temporal_assembly=layout, storage=[unit],
    )
    build.solve()
    result = extract_results(build)
    assert result["status"] == cp.OPTIMAL
    assert result["objective"] == pytest.approx(cost, abs=1e-6)
    if cyclic:
        np.testing.assert_allclose(result["storage_initial_soc"], [start], atol=1e-6)
        assert "storage_terminal_deviation" not in result
    else:
        assert "storage_initial_soc" not in result
    np.testing.assert_allclose(result["soc"][:, 0], [0. if start else 1., start], atol=1e-6)
    power = np.array([1., -1.]) * (start if start else -1.)
    np.testing.assert_allclose(result["b"][:, 0], power, atol=1e-6)
    np.testing.assert_allclose(result["Pg"][:, 0], demand - power, atol=1e-6)


@pytest.mark.parametrize("unit", [IDEAL, LOSSY])
@pytest.mark.parametrize("layout", ["single", "stepwise", "vectorized"])
def test_mixed_boundaries_and_losses(unit, layout):
    """Assigned states at non-unit delta, including a one-step leakage refill."""
    delta = .5
    fleet = _fleet(unit)
    lossy = isinstance(unit, StorageUnitLossy)
    r = (1 - unit.self_discharge_per_month) ** (delta / 730) if lossy else 1.
    energy = np.array([[1., 4., 3.], [1., 4., 3.]])
    if layout != "single":
        energy = np.insert(energy, 1, [1., 0., 3.], axis=0)
    change = (energy[1:] - r * energy[:-1]) / delta
    build = _build("socp", layout, delta=delta,
                   **{"lossy_storage" if lossy else "storage": fleet})
    prefix, state = ("ls", "ls_soc") if lossy else ("storage", "soc")

    def assign(key, values):
        variable = build.variables[key]
        if layout == "single":
            variable.value = values[0]
        elif layout == "stepwise":
            for leaf, row in zip(variable, values, strict=True):
                leaf.value = row
        else:
            variable.value = values.T

    assign(state, energy if layout == "vectorized" else energy[1:])
    if lossy:
        assign("ls_p_ch", np.maximum(change, 0) / unit.charge_efficiency)
        assign("ls_p_dis", np.maximum(-change, 0) * unit.discharge_efficiency)
    else:
        assign("b", -change)
    # Only the energy constraints involve the SoC leaves in this build.
    leaves = build.variables[state]
    ids = {leaf.id for leaf in (leaves if isinstance(leaves, list) else [leaves])}
    constraints = [c for c in build.prob.constraints if ids.intersection(v.id for v in c.variables())]
    assert constraints and all(c.is_dcp() for c in constraints)
    assert max(np.max(c.violation()) for c in constraints) < 1e-12
    result = extract_results(build)
    np.testing.assert_equal(result[f"{prefix}_initial_soc"], energy[0])
    np.testing.assert_equal(result[f"{prefix}_terminal_deviation"], [0., np.nan, 1.])
    assert result[f"{prefix}_terminal_cost"] == pytest.approx(5.)
    if lossy:
        losses = result["ls_self_discharge"] + result["ls_conversion_loss"]
        np.testing.assert_allclose(np.atleast_2d(result["ls_self_discharge"]),
                                   (1 - r) * energy[:-1], atol=1e-12)
        np.testing.assert_allclose(-delta * np.atleast_2d(result["ls_b"]).sum(axis=0),
                                   np.atleast_2d(losses).sum(axis=0), atol=1e-12)
    # With only one state the ideal starting level is arbitrary, but net
    # discharge still violates the transition, even for a full battery.
    if layout == "single":
        assign("ls_p_dis" if lossy else "b", np.array([[0., 1., 0.]]))
        expected = delta / unit.discharge_efficiency if lossy else delta
    else:
        changed = energy.copy()
        changed[-1, 1] -= 1.
        assign(state, changed if layout == "vectorized" else changed[1:])
        expected = 1.
    assert max(np.max(c.violation()) for c in constraints) == pytest.approx(expected)


def _assigned_donor():
    """Flat two-bus voltages and two opposite closure errors in each fleet."""
    devices = {}
    for key, unit in (("storage", IDEAL), ("lossy_storage", LOSSY)):
        devices[key] = [_fleet(unit)[0], unit, replace(unit, device_id="other")]
    build = _build("socp", **devices)
    for key, leaf in build.variables.items():
        leaf.value = np.full(leaf.shape, 1. if key in {"w", "W_re"} else 0.)
    energy = np.array([[1., 1., 1.], [4., 3., 3.], [0., 1., 1.]])
    build.variables["soc"].value = energy
    build.variables["b"].value = -np.diff(energy)
    build.variables["ls_soc"].value = energy
    r = (1 - LOSSY.self_discharge_per_month) ** (1 / 730)
    change = energy[:, 1:] - r * energy[:, :-1]
    build.variables["ls_p_ch"].value = np.maximum(change, 0) / LOSSY.charge_efficiency
    build.variables["ls_p_dis"].value = np.maximum(-change, 0) * LOSSY.discharge_efficiency
    return build, devices


def test_closure_is_independent_of_transitions_and_fleet_totals():
    build, _ = _assigned_donor()
    result = extract_results(build)
    audit = audit_socp_relaxation(build, result)
    recovery = recover_socp_voltage(build, result)
    for prefix, state, family in (("storage", "soc", "storage"), ("ls", "ls_soc", "lossy_storage")):
        key = f"{prefix}_initial_soc"
        np.testing.assert_equal(result[key], [1., 4., 0.])
        np.testing.assert_equal(result[state][-1], [1., 3., 1.])
        np.testing.assert_equal(recovery["candidate"][key], result[key])
        for report in (audit, recovery["ac_audit"]):
            residuals = report["residuals"]
            assert residuals[f"{family}_transition"]["passed"]
            assert residuals[f"{family}_initial"]["passed"]
            assert residuals[f"{family}_terminal"]["maximum"] == 1.
            assert not residuals[f"{family}_terminal"]["passed"]
    build.variables["ls_p_ch"].value[1, 0] = 1.
    with pytest.raises(SimultaneousOperationError) as exc:
        extract_results(build)
    np.testing.assert_equal(exc.value.results["ls_initial_soc"], [1., 4., 0.])


@pytest.mark.parametrize("prefix, family", [("storage", "storage"), ("ls", "lossy_storage")])
def test_missing_misaligned_and_invalid_initial_energy(prefix, family):
    build, _ = _assigned_donor()
    result = extract_results(build)
    key, ids = f"{prefix}_initial_soc", f"{prefix}_device_ids"
    for update in ({key: None}, {key: [[1., 4., 0.]]}, {key: [1., np.nan, 0.]},
                   {ids: result[ids][::-1]}):
        bad = {**result, **update}
        assert not audit_socp_relaxation(build, bad)["available"]
        assert recover_socp_voltage(build, bad)["candidate"] is None
    for invalid in ([2., 4., 0.], [1., 5., 0.], [1., 4., -1.]):
        audit = audit_socp_relaxation(build, {**result, key: invalid})
        assert audit["residuals"][f"{family}_initial"]["maximum"] == 1.


@pytest.mark.parametrize("prepared", [False, True])
def test_donor_seeds_actual_cyclic_starts_and_only_fixed_rows_are_reset(prepared):
    donor, devices = _assigned_donor()
    recovered = recover_socp_voltage(donor)
    candidate = recovered["candidate"]
    options = OPFOptions(numerical_preparation=NumericalPreparation(
        normalize_device_limits=prepared, exact_fixed_boxes=prepared, cost_coordinates=prepared,
        objective_assembly="component_first" if prepared else "hourly",
    ))
    ac = _build("ac", options=options, ac_initialization="socp", **devices)
    assert all(np.isfinite(v).all() for v in _complete_start(ac).values())
    original = [v.value.copy() for v in ac.prob.variables()]
    for bad in (None, [1., np.nan, 0.], [1., 5., 0.], [2., 4., 0.], [[1., 4., 0.]]):
        with pytest.raises(cp.error.SolverError, match="ls_initial_soc"):
            _assign_primal(ac, {**candidate, "ls_initial_soc": bad}, recovered["ac_audit"])
        for v, saved in zip(ac.prob.variables(), original, strict=True):
            np.testing.assert_equal(v.value, saved)
    _assign_primal(ac, candidate, recovered["ac_audit"])
    for state in ("soc", "ls_soc"):
        np.testing.assert_equal(ac.variables[state].value, donor.variables[state].value)
        ac.variables[state].value[0, 0] = 0.
    _complete_start(ac)
    for state in ("soc", "ls_soc"):
        np.testing.assert_equal(ac.variables[state].value[:, 0], [1., 4., 0.])
