"""Prepare the retained three-hour Case118 fixture and audit public results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from cvxopf import HierarchicalAcceptanceTolerances, HierarchicalInputs, StorageUnitIdeal, build_opf_multistep
from cvxopf._ac_start_mapping import pack_start
from cvxopf.network import make_branch_admittance, make_ybus_matpower, reindex_case_to_consecutive
from experiments.case118_annual_hierarchy import run_s4b, streaming_runner as streaming
from experiments.case118_annual_hierarchy.audit import audit_probe
from experiments.case118_annual_hierarchy.s4_fixture import load_s4_fixture
from experiments.case118_annual_hierarchy.s5_speculative_archive import box_residuals, result_shapes
from experiments.case118_annual_hierarchy.s5_speculative_attempt import load_retained_start
from experiments.case118_annual_hierarchy.s5_speculative_worker import restore_source
from experiments.case118_tracy_2021.e3 import input_digest
from experiments.case118_tracy_2021.e3_prepared import policy as preparation_policy
from experiments.retained_paths import retained_operation, retained_path

from . import run, study_binding


START, STOP = 6047, 6050
SHARD = "s4b-shard-008"
PRIMARY = (run.ROOT / "experiments/case118_vectorization_replay/results"
           / "case118_vectorization_replay/run" / SHARD / "ac-006047-spec-00")
PRIMARY_DIGESTS = {
    "request.json": "0e591dde181ce1ccf765ac523c67fb13f41baa159f7ccb5e6f27fa2cb14fb02b",
    "start.json": "497116c67ad1fbca19da04ea6c62e6215152017437368a0732b86fce5a63bc65",
}


@dataclass(frozen=True)
class WindowFixture:
    inputs: HierarchicalInputs
    storage: tuple[StorageUnitIdeal, ...]
    tolerances: HierarchicalAcceptanceTolerances
    assigned_start: dict
    stepwise_start: dict
    provenance: dict

    def kwargs(self, formulation="ac"):
        """Use one physical request for the AC model and its SOCP relaxation."""
        inputs = self.inputs
        opts = replace(inputs.options, vectorize_pq=True,
                       numerical_preparation=preparation_policy(
                           formulation, "component_first" if formulation == "ac" else "hourly",
                       ))
        if (inputs.hvdc or inputs.df_load_q is None or inputs.df_nd is None
                or any(load.shedding_cost_per_mwh is not None for load in inputs.loads)):
            raise ValueError("Expected the fixed-load annual fleet without HVDC")
        return dict(
            case=inputs.case, T=STOP - START, formulation=formulation, temporal_assembly="vectorized",
            options=opts, delta=inputs.delta, storage=list(self.storage),
            generators=list(inputs.generators), loads=list(inputs.loads),
            nondispatchable=list(inputs.nondispatchable),
            df_load_p=inputs.df_load_p.iloc[START:STOP].copy(),
            df_load_q=inputs.df_load_q.iloc[START:STOP].copy(),
            df_nd=inputs.df_nd.iloc[START:STOP].copy(), automatic_sparse_dispatch=False,
        )

    def assign_causal_start(self, build):
        if build.automatic_sparse_dispatch:
            raise ValueError("The hour-6047 builder enabled automatic sparse dispatch")
        initial = [unit.initial_soc for unit in self.storage]
        assigned = pack_start(self.stepwise_start, build, initial)
        if set(assigned) != self.assigned_start.keys() or any(
            not np.array_equal(value, self.assigned_start[name]) for name, value in assigned.items()
        ):
            raise ValueError("The archived causal start does not map to the production build")
        streaming.assign_start(build, assigned)

    def build(self):
        """Build through the selected production snapshot and assign named values."""
        build = build_opf_multistep(**self.kwargs())
        self.assign_causal_start(build)
        return build

    def verify_hourly_inputs(self, build):
        if input_digest(_built_hourly_inputs(build)) != self.provenance["hourly_inputs_sha256"]:
            raise ValueError("Effective hour-6047 demand or renewable availability differs from the archive")


def _archived_hourly_inputs(inputs):
    """Reconstruct demand and availability at the annual-study device order."""
    loads = [unit.device_id for unit in inputs.loads]
    nd = [unit.device_id for unit in inputs.nondispatchable]
    if inputs.df_load_q is None or inputs.df_nd is None:
        raise ValueError("Hour 6047 needs archived Q demand and renewable availability")

    def window(frame, ids):
        return frame.loc[:, ids].iloc[START:STOP].to_numpy(dtype=float)

    return dict(load_ids=loads, nd_buses=[unit.bus for unit in inputs.nondispatchable],
                p_mw=window(inputs.df_load_p, loads), q_mvar=window(inputs.df_load_q, loads),
                nd_mw=window(inputs.df_nd, nd))


def _built_hourly_inputs(build):
    """Read the load expressions and renewable box used by the AC model."""
    (nd_box,) = (box for box in build._exact_boxes if box.variable_id == build.variables["p_nd"].id)
    external = {index: bus for bus, index in build.data["ext_to_int"].items()}
    return dict(load_ids=build.data["load_device_ids"].tolist(),
                nd_buses=[external[index] for index in build.data["nd_bus"]],
                p_mw=np.asarray(build.expressions["p_load_served"].value).T,
                q_mvar=np.asarray(build.expressions["q_load_served"].value).T,
                nd_mw=nd_box.bounds.upper.T)


@retained_operation()
def load_fixture(primary: Path = PRIMARY) -> WindowFixture:
    """Verify the primary and reconstruct its physical request without solving."""
    files = {}

    def admit(path, expected):
        path = retained_path(path)
        digest = run.sha256_path(path)
        if digest != expected:
            raise ValueError(f"Hour-6047 evidence differs from its recorded hash: {path}")
        files[str(path)] = digest
        return path

    request = run.read(admit(primary / "request.json", PRIMARY_DIGESTS["request.json"]))
    causal = load_retained_start(admit(primary / "start.json", PRIMARY_DIGESTS["start.json"]))
    if (request["invocation"] != dict(window=dict(shard_id=SHARD, iteration=START),
                                      order=0, source_slot=0, replay_of=None)
            or request["replay_start"] is not None or request["target_free_directory"] is not None):
        raise ValueError("Hour 6047 requires the original hard-target primary")
    selected = request["selected"]
    refs = {key: admit(item["path"], item["sha256"]) for key, item in selected["references"].items()}
    archived = run.read(admit(selected["archive"]["path"], selected["archive"]["sha256"]))
    original_request = run.read(refs["primary_request.json"])
    original_start = load_retained_start(refs["primary_start.json"])
    s4 = load_s4_fixture()
    ctx = original_request["execution_context"]
    if (ctx["policy_sha256"] != s4.policy_sha256 or ctx["solve_config_sha256"] != s4.solve_config_sha256
            or ctx["scenario_sha256"] != s4.scenario_hash
            or original_request["invocation"] != request["invocation"]
            or original_start.request_sha256 != causal.request_sha256
            or original_start.invocation != causal.invocation
            or original_start.source_kind != "attempt"
            or causal.source_attempt_id != original_start.source_attempt_id):
        raise ValueError("Hour-6047 source, scenario, or causal start differs from the original")
    outer = run_s4b._outer()
    outer_path = run_s4b.S4_OUTER_ARCHIVE_PATH
    files[str(outer_path)] = run.sha256_path(outer_path)
    predecessor = restore_source(original_request["preceding_source"])
    if (not hasattr(predecessor, "invocation")
            or predecessor.invocation.attempt_id != archived["preceding_controlling_attempt_id"]):
        raise ValueError("Hour-6047 preceding controller does not match the archive")
    stop, initial, target = streaming.validate_window_request(
        s4.inputs, s4.policy, s4.solve_config, outer, START, selected["initial_soc_mwh"], predecessor.source,
        trajectory_start=selected["trajectory_start"], trajectory_stop=selected["trajectory_stop"],
        trajectory_initial_soc_mwh=selected["trajectory_initial_soc_mwh"],
    )
    ids = tuple(archived["storage_device_ids"])
    if (stop != STOP or archived["iteration"] != START or archived["interval_stop"] != STOP
            or archived["shard_id"] != SHARD or archived["formulation"] != "ac"
            or archived["delta_hours"] != s4.inputs.delta or s4.inputs.delta != 1.0
            or ids != s4.storage_device_ids or target != selected["target_soc_mwh"]
            or initial != dict(zip(ids, archived["initial_soc_mwh"], strict=True))
            or target != dict(zip(ids, archived["target_soc_mwh"], strict=True))):
        raise ValueError("Hour-6047 physical input, identity, or boundary does not match the window")
    storage = streaming._inner_storage(s4.inputs, initial, target)
    return WindowFixture(
        s4.inputs, storage, s4.policy.tolerances, causal.assigned, original_start.assigned,
        dict(files=files, annual_inputs=dict(s4.hashes), outer_plan_id=outer.outer_plan_id,
             initial_soc_mwh=initial, target_soc_mwh=target, start=START, stop=STOP,
             hourly_inputs_sha256=input_digest(_archived_hourly_inputs(s4.inputs))),
    )


def audit_result(fixture, result, native_status, *, named_costs=None):
    """Check the entire fixed-load window in physical units, without solving."""
    inputs = fixture.inputs
    if native_status != 0 or result.get("status") != "optimal":
        return dict(passed=False, reason="Hour 6047 requires native status 0 and public optimal status")
    arrays = {}
    shapes = {**result_shapes(inputs, STOP - START), "objective": (), "storage_cost": ()}
    for channel, shape in shapes.items():
        try:
            arr = np.asarray(result.get(channel), dtype=float)
        except (TypeError, ValueError, OverflowError):
            return dict(passed=False, reason=f"Invalid hour-6047 channel: {channel}")
        if arr.shape != shape or not np.isfinite(arr).all():
            return dict(passed=False, reason=f"Wrong shape or nonfinite hour-6047 channel: {channel}")
        arrays[channel] = arr
    result = dict(result, **arrays)
    probe = audit_probe(
        inputs.case, SimpleNamespace(formulation="ac"), result,
        generators=inputs.generators, loads=inputs.loads, nondispatchable=inputs.nondispatchable,
        storage=fixture.storage, delta=inputs.delta, tolerances=fixture.tolerances,
        include_terminal=True,
    )
    residuals = dict(probe.residuals)
    annual_limits = asdict(fixture.tolerances)
    for key in ("curtailment_nonnegativity_pu_abs", "branch_loss_nonnegativity_pu_abs"):
        annual_limits[key] = annual_limits["ac_active_balance_pu_abs"]
    limits = {key: annual_limits[key] for key in residuals}

    def check(key, error, threshold):
        residuals[key] = float(np.max(np.abs(error), initial=0.0))
        limits[key] = threshold

    for key, value in box_residuals(inputs, result, START).items():
        check(key, value, 1e-4 if key.endswith("_mwh_abs") else 1e-6)

    internal, _ = reindex_case_to_consecutive(inputs.case)
    base = internal["baseMVA"]
    adm = make_branch_admittance(internal)
    ybus = make_ybus_matpower(internal, branch_admittance=adm)
    v = result["Vm"] * np.exp(1j * np.deg2rad(result["Va_deg"]))
    injection = v * np.conj((ybus @ v.T).T)
    check("reported_p_injection_pu_abs", result["p_net"] / base - injection.real, 1e-6)
    check("reported_q_injection_pu_abs", result["q_net"] / base - injection.imag, 1e-6)
    f, t = v[:, adm.from_bus], v[:, adm.to_bus]
    rated = adm.status & (adm.rate_a_mva > 0) & np.isfinite(adm.rate_a_mva)
    ratings = adm.rate_a_mva[rated]
    for end, power in (
        ("from", f * np.conj(adm.yff * f + adm.yft * t)),
        ("to", t * np.conj(adm.ytf * f + adm.ytt * t)),
    ):
        for key, physical in (("p", power.real), ("q", power.imag), ("s", np.abs(power))):
            check(f"reported_branch_{key}_{end}_pu_abs", result[f"branch_{key}_{end}"] / base - physical, 1e-6)
        actual = np.abs(power[:, rated]) * base
        check(f"physical_branch_{end}_mva_abs", np.maximum(actual - ratings, 0), 1e-4)
        check(f"physical_branch_{end}_normalized_squared", np.maximum((actual / ratings)**2 - 1, 0), 1e-7)
    for name, frame in (("p", inputs.df_load_p), ("q", inputs.df_load_q)):
        demand = frame.loc[:, [unit.device_id for unit in inputs.loads]].iloc[START:STOP].to_numpy()
        check(f"fixed_{name}_demand_pu_abs", (result[f"{name}_load"] - demand) / base, 1e-6)

    generation_cost = 0.0
    for g, generator in enumerate(inputs.generators):
        if generator.cost_type != "polynomial" or generator.cost_coeffs is None:
            raise ValueError("Expected the conditioned annual generator polynomials")
        if generator.status:
            generation_cost += np.sum(np.polynomial.polynomial.polyval(result["Pg"][:, g], generator.cost_coeffs))
    costs = dict(
        generator_cost=float(inputs.delta * generation_cost),
        storage_cost=float(inputs.delta * np.sum(
            np.abs(result["b"]) * [unit.aging_weight for unit in fixture.storage])),
    )
    tolerances = study_binding.settings()["snapshot_tolerances"]
    total = sum(costs.values())
    check("objective_abs", result["objective"] - total,
          tolerances["cost_abs"] + tolerances["cost_rel"] * abs(total))
    for prefix, reported in (("", result), ("named_", named_costs or {})):
        for key, expected in costs.items():
            if key in reported:
                try:
                    actual = float(reported[key])
                except (TypeError, ValueError, OverflowError):
                    return dict(passed=False, reason=f"Invalid reported hour-6047 cost: {prefix}{key}")
                check(prefix + key + "_abs", actual - expected,
                      tolerances["cost_abs"] + tolerances["cost_rel"] * abs(expected))
    passed = probe.accepted_primal and all(
        np.isfinite(residuals[key]) and residuals[key] <= limit for key, limit in limits.items()
    )
    return dict(passed=bool(passed), identity_error=probe.identity_error, residuals=residuals,
                limits=limits, costs=costs, physical_objective=total, ens_mwh=None)


def admit(fixture, side):
    """Check the prepared native handoff with the existing solver-free adapter probe."""
    from . import study_worker

    if side not in {"baseline", "combined"}:
        raise ValueError(f"Hour 6047 has no {side} arm")
    _, result, _, receipt = study_worker.measure(
        {}, side, study_binding.settings()["pair_options"], admission=True,
        build_factory=fixture.build, validate_build=fixture.verify_hourly_inputs,
    )
    if result is not None:
        raise RuntimeError("Hour-6047 admission unexpectedly returned a result")
    if receipt["signature"]["physical_start_sha256"] != input_digest(fixture.assigned_start):
        raise ValueError("Observed hour-6047 physical start differs from the archived causal start")
    return dict(inputs=fixture.provenance, signature=receipt["signature"])


def verify_admissions(baseline, combined):
    """Validate the matched physical problem, allowing only fixed rating lifts."""
    a, b = baseline["signature"], combined["signature"]
    if baseline["inputs"] != combined["inputs"] or any(
        a[key] != b[key] for key in (
            "common_sha256", "physical_start_sha256", "native_options", "adapter_warm_start",
        )
    ):
        raise ValueError("Unmatched hour-6047 inputs, start, shared coordinates or solver options")
    removed = a["rating_coordinates"]
    if (removed <= 0 or b["rating_coordinates"] != 0
            or a["variables"] - b["variables"] != removed or a["rows"] - b["rows"] != removed):
        raise ValueError("Unexplained hour-6047 native dimension change")
