"""Standalone opt-in, including the point actually received by IPOPT."""

from dataclasses import replace
from typing import get_type_hints

import cvxpy as cp
import cyipopt
import numpy as np
import pandas as pd
import pytest
from cvxpy.reductions.solvers.nlp_solvers.ipopt_nlpif import IPOPT

from cvxopf import (
    NumericalPreparation, OPFBuild, OPFOptions, SimultaneousOperationError, Storage,
    build_opf, build_opf_multistep, extract_results, recover_socp_voltage,
)
from cvxopf._prepared_rollout import physical_snapshot
from cvxopf.testcases import case9
from tests.socp_matched import fixture
from tests.socp_reference_cases import two_bus


@pytest.mark.parametrize("prepared", [False, True])
def test_opt_in_changes_native_primal_not_ac_model(monkeypatch, prepared):
    donor = build_opf(case9(), formulation="socp", options=OPFOptions(
        numerical_preparation=NumericalPreparation(
            normalize_device_limits=prepared, exact_fixed_boxes=prepared,
        ),
    ))
    donor.solve()
    expected = recover_socp_voltage(donor)["candidate"]
    assert np.max(np.abs(expected["Va_deg"])) > 1

    native_factory = cyipopt.Problem
    native_starts = []
    native_layouts = []
    solve_order = []
    original_solve = OPFBuild.solve
    original_invoke = IPOPT.solve_via_data

    def observe_solve(build, **kwargs):
        solve_order.append(build.formulation)
        return original_solve(build, **kwargs)

    def observe_layout(self, data, *args, **kwargs):
        layout = {}
        offset = 0
        for variable in data["problem"].variables():
            layout[variable.id] = slice(offset, offset + variable.size)
            offset += variable.size
        native_layouts.append(layout)
        return original_invoke(self, data, *args, **kwargs)

    class Native:
        def __init__(self, **kwargs):
            self.problem = native_factory(**kwargs)

        def __getattr__(self, name):
            return getattr(self.problem, name)

        def solve(self, x0, *args, **kwargs):
            native_starts.append(np.array(x0, copy=True))
            return self.problem.solve(x0, *args, **kwargs)

    monkeypatch.setattr(cyipopt, "Problem", Native)
    monkeypatch.setattr(OPFBuild, "solve", observe_solve)
    monkeypatch.setattr(IPOPT, "solve_via_data", observe_layout)
    options = OPFOptions(numerical_preparation=NumericalPreparation(
        normalize_device_limits=prepared, exact_fixed_boxes=prepared, cost_coordinates=prepared,
    ))
    ordinary = build_opf(case9(), options=options)
    seeded = build_opf(case9(), options=options, ac_initialization="socp")
    assert not solve_order  # Even the opt-in builds without solving a donor.
    assert len(seeded.prob.constraints) == len(ordinary.prob.constraints)
    ordinary.solve()
    seeded.solve()
    assert solve_order == ["ac", "ac", "socp"]
    assert len(native_starts) == 2
    assert native_starts[0].shape == native_starts[1].shape
    assert np.isfinite(native_starts[1]).all()
    assert not np.allclose(native_starts[0], native_starts[1])
    full_start = native_starts[1]
    layout = native_layouts[1]
    if prepared:
        evidence = seeded.preparation_evidence
        assert evidence is not None
        full_start = evidence.coordinates.expand(full_start)
        layout = {variable_id: slice(start, stop)
                  for variable_id, _, start, stop in evidence.start_layout}
    for key, expected_values in (
        ("theta", np.deg2rad(expected["Va_deg"])),
        ("Pg", expected["Pg"] / seeded.data["baseMVA"]),
    ):
        np.testing.assert_allclose(full_start[layout[seeded.variables[key].id]],
                                   expected_values, atol=1e-7, rtol=0)
    assert seeded.prob.status == ordinary.prob.status == cp.OPTIMAL
    assert extract_results(seeded)["objective"] == pytest.approx(
        extract_results(ordinary)["objective"], rel=1e-6,
    )


@pytest.mark.parametrize(("assembly", "sparse"), [("vectorized", True), ("vectorized", False), ("stepwise", False)])
def test_multistep_devices_and_layout(assembly, sparse):
    spec = fixture(f"mixed_{assembly}")
    opts = replace(spec["kwargs"]["options"], sparse_pq=sparse)
    kwargs = dict(spec["kwargs"], options=opts, storage=[*spec["kwargs"]["storage"],
        Storage(bus=2, apparent_power_rating=2, capacity=5, initial_soc=2,
                         charge_efficiency=.9, discharge_efficiency=.85, self_discharge_per_month=.02,
                         aging_weight=.5, terminal_soc=2, terminal_constraint="equality"),
    ])
    build = build_opf_multistep(spec["case"], ac_initialization="socp", **kwargs)
    build.solve(tol=1e-8)
    result = extract_results(build)
    assert result["status"] == cp.OPTIMAL
    np.testing.assert_allclose(result["soc"][-1, 0], 6., atol=1e-6)
    np.testing.assert_allclose(result["soc"][-1, -1], 2., atol=1e-6)
    assert result["load_shed_fraction"].shape == (3, 1)
    assert result["p_hvdc_in"].shape == (3, 1)
    assert result["p_nd"].shape == (3, 1)


def test_donor_is_fresh_and_matches_original_inputs(monkeypatch):
    spec = fixture("mixed_vectorized")
    build = build_opf_multistep(spec["case"], ac_initialization="socp", **spec["kwargs"])
    spec["kwargs"]["df_load_p"].iloc[:] = 999.
    spec["case"]["gen"][0, 8] = 1.
    original_solve = OPFBuild.solve
    donors = []

    def track(obj, **kwargs):
        if obj.formulation == "socp":
            donors.append(obj)
            np.testing.assert_allclose(obj.data["load_p_source_mw"][:, 0], [20., 90., 30.])
        return original_solve(obj, **kwargs)

    monkeypatch.setattr(OPFBuild, "solve", track)
    for _ in range(2):
        build.solve(tol=1e-8)
        assert build.prob.status == cp.OPTIMAL
    assert len(donors) == 2 and donors[0] is not donors[1]


def test_no_donor_fails_before_ipopt(monkeypatch):
    build = build_opf(two_bus(), ac_initialization="socp")
    monkeypatch.setattr(cyipopt, "Problem", lambda *_, **__: pytest.fail("IPOPT must not run"))
    monkeypatch.setattr("cvxopf._socp_initialization.recover_socp_voltage",
                        lambda *_: {"available": False, "reason": "test donor rejection"})
    with pytest.raises(cp.error.SolverError, match="no usable donor.*test donor rejection"):
        build.solve()
    assert build.prob.status is None
    assert all(v.value is None for v in build.prob.variables())


@pytest.mark.parametrize("failure", ["solve", "extraction"])
def test_donor_exception_is_wrapped_before_ipopt(monkeypatch, failure):
    from cvxopf import _socp_initialization as init

    build = build_opf(two_bus(), ac_initialization="socp")
    error = (cp.error.SolverError("donor solve failed") if failure == "solve"
             else SimultaneousOperationError("invalid donor storage split", results={}))

    def fake_solve(donor, kwargs):
        assert donor.formulation == "socp", "IPOPT must not run after a donor failure"
        assert kwargs["solver"] == cp.CLARABEL
        if failure == "solve":
            raise error

    def fail_extract(donor):
        assert failure == "extraction" and donor.formulation == "socp"
        raise error

    monkeypatch.setattr(OPFBuild, "_solve", fake_solve)
    monkeypatch.setattr(init, "extract_results", fail_extract)
    with pytest.raises(cp.error.SolverError, match=f"failed before IPOPT: {error}") as caught:
        build.solve()
    assert caught.value.__cause__ is error
    assert extract_results(build)["status"] is None
    assert all(v.value is None for v in build.prob.variables())


def test_start_validation_is_atomic(monkeypatch):
    from cvxopf import _socp_initialization as init

    build = build_opf(case9(), ac_initialization="socp")
    recover = init.recover_socp_voltage
    original = {v.id: None if v.value is None else v.value.copy() for v in build.prob.variables()}

    donor = build_opf(case9(), formulation="socp")
    donor.solve()
    result = recover(donor)
    result["candidate"]["Pg"][0] = np.nan
    with pytest.raises(cp.error.SolverError, match="invalid values for 'Pg'"):
        init._assign_primal(build, result["candidate"], result["ac_audit"])
    for v in build.prob.variables():
        np.testing.assert_array_equal(v.value, original[v.id])


@pytest.mark.parametrize(("malformation", "message"), [
    ("voltage_shape", "incompatible voltage shapes"),
    ("missing_channel", "no donor values for 'Pg'"),
    ("voltage_bounds", "outside the bounds of 'v'"),
    ("wrong_horizon", "wrong horizon for 'Qg'"),
])
def test_malformed_multistep_start_leaves_values_unchanged(malformation, message):
    from cvxopf import _socp_initialization as init

    case = two_bus()
    build = build_opf_multistep(
        case, pd.DataFrame([case["bus"][:, 2]] * 2), pd.DataFrame([case["bus"][:, 3]] * 2),
        T=2, formulation="ac", ac_initialization="socp",
    )
    leaves = build.prob.variables()
    original = [None if v.value is None else v.value.copy() for v in leaves]
    # A synthetic time-first candidate, with voltages distinct from the AC start.
    candidate = dict(Vm=np.full((2, 2), 1.02), Va_deg=np.zeros((2, 2)),
                     Pg=np.full((2, 1), 10.), Qg=np.zeros((2, 1)))
    network = dict(nodal_power_mva=np.zeros((2, 2), dtype=complex),
                   branch_from_mva=np.zeros((2, 1), dtype=complex),
                   branch_to_mva=np.zeros((2, 1), dtype=complex))
    if malformation == "voltage_shape":
        candidate["Va_deg"] = candidate["Va_deg"][:1]
    elif malformation == "missing_channel":
        del candidate["Pg"]
    elif malformation == "voltage_bounds":
        candidate["Vm"][0, 0] = 2.
    else:
        candidate["Qg"] = candidate["Qg"][:1]

    with pytest.raises(cp.error.SolverError, match=message):
        init._assign_primal(build, candidate, network)
    for variable, value in zip(leaves, original, strict=True):
        np.testing.assert_array_equal(variable.value, value)


@pytest.mark.parametrize("formulation", ["socp", "lossy_dc", "singlenode_dc"])
def test_non_ac_rejects_opt_in(formulation):
    with pytest.raises(ValueError, match="standalone AC"):
        build_opf(case9(), formulation=formulation, ac_initialization="socp")


def test_unsupported_build_controls():
    with pytest.raises(ValueError, match="ac_initialization must be"):
        build_opf(case9(), ac_initialization="unknown")
    options = OPFOptions(sparsity_tol=1e-5, enforce_branch_limits=False)
    with pytest.raises(ValueError, match="sparsity_tol=0"):
        build_opf(case9(), options=options, ac_initialization="socp")
    spec = fixture("mixed_vectorized")
    options = replace(options, sparsity_tol=0)
    with pytest.raises(ValueError, match="coupling_constraints"):
        build_opf_multistep(spec["case"], ac_initialization="socp", **dict(spec["kwargs"], options=options),
                            coupling_constraints=[cp.Variable() >= 0])


@pytest.mark.parametrize("kwargs", [{"solver": cp.CLARABEL}, {"nlp": False}, {"warm_start": True},
                                   {"warm_start_init_point": "yes"}, {"solver_path": [cp.IPOPT]}])
def test_conflicting_solve_controls_fail_before_donor(monkeypatch, kwargs):
    build = build_opf(case9(), ac_initialization="socp")
    monkeypatch.setattr(cp.Problem, "solve", lambda *_, **__: pytest.fail("unexpected solve"))
    with pytest.raises(ValueError, match="SOCP initialization"):
        build.solve(**kwargs)


def test_modified_problem_is_not_silently_relaxed():
    build = build_opf(case9(), ac_initialization="socp")
    build.prob = cp.Problem(build.prob.objective, [*build.prob.constraints, build.variables["v"][0, 0] <= 1.])
    with pytest.raises(ValueError, match="original AC build"):
        build.solve()


def test_changed_parameters_are_rejected_before_donor(monkeypatch):
    spec = fixture("mixed_stepwise")
    options = replace(spec["kwargs"]["options"], numerical_preparation=NumericalPreparation(exact_fixed_boxes=True))
    build = build_opf_multistep(spec["case"], ac_initialization="socp", **dict(spec["kwargs"], options=options))
    build.solve()
    assert build.prob.status == cp.OPTIMAL
    assert build.preparation_evidence is not None
    p = build.prob.param_dict["load_q_mvar"]
    p.value = p.value + 1

    def unexpected_solve(*args, **kwargs):
        pytest.fail("parameter mismatch must be handled before either solver")

    monkeypatch.setattr(cp.Problem, "solve", unexpected_solve)
    monkeypatch.setattr(cyipopt, "Problem", unexpected_solve)
    with pytest.raises(ValueError, match="unchanged problem parameters; rebuild"):
        build.solve()
    assert extract_results(build)["status"] is None
    assert build.prob.value is None
    assert build.preparation_evidence is None
    assert all(v.value is None for v in build.prob.variables())


@pytest.mark.parametrize("failure", ["ipopt", "donor"])
def test_failed_repeat_solve_does_not_publish_previous_result(monkeypatch, failure):
    options = OPFOptions(numerical_preparation=NumericalPreparation(
        exact_fixed_boxes=(failure == "donor"),
    ))
    build = build_opf(case9(), options=options, ac_initialization="socp")
    build.solve()
    assert build.prob.status == cp.OPTIMAL
    if failure == "donor":
        assert build.preparation_evidence is not None
        monkeypatch.setattr("cvxopf._socp_initialization.recover_socp_voltage", lambda *_: {
            "available": False, "reason": "missing primal",
        })
    else:
        def fail_ipopt(*args, **kwargs):
            raise cp.error.SolverError("forced IPOPT failure")
        monkeypatch.setattr(cyipopt, "Problem", fail_ipopt)
    with pytest.raises(cp.error.SolverError, match="missing primal|forced IPOPT failure"):
        build.solve()
    assert extract_results(build)["status"] is None
    assert build.prob.value is None
    assert build.prob.solver_stats is None
    assert build.preparation_evidence is None
    assert all(v.value is None for v in build.prob.variables())
    assert all(c.dual_value is None for c in build.prob.constraints)


def test_prepared_rollout_does_not_allow_socp_initialization():
    with pytest.raises(ValueError, match="unsupported rollout inputs"):
        physical_snapshot({"ac_initialization": "socp"})


def test_opfbuild_type_hints_remain_resolvable():
    assert get_type_hints(OPFBuild)["formulation"] is str
