"""Typed adapters over the existing device-component functions.

This module binds device-owned modeling functions to the generic contracts in
``_component_adapter``. The bindings normalize how builders invoke components
without duplicating their physics, feasible sets, or cost models.
"""

from __future__ import annotations

from cvxopf._cost_coordinates import CostCoordinateLeaf, CostCoordinateTerm

from dataclasses import dataclass
from typing import Literal, Mapping, Sequence, cast

import cvxpy as cp
import numpy as np
from scipy.sparse import csr_matrix

from cvxopf import generator, hvdc, load, nondispatchable, storage, storage_lossy
from cvxopf._component_adapter import (
    ACNetworkState,
    SquaredVoltageNetworkState,
    ComponentAdapter,
    Formulation,
    FormulationAdapter,
    FormulationCapability,
    HorizonContext,
    HorizonContribution,
    InjectionContribution,
    PreparationContext,
    StepContext,
    VariableSpec,
    VectorizedContext,
    VectorizedModelContribution,
)
from cvxopf._component_assembly import ComponentRequest
from cvxopf._numerical_preparation import (
    EXACT_BOX_FAMILIES,
    OperatingSetContribution,
    emit_exact_box,
    prepared_leaf_bounds,
)
from cvxopf._temporal_assembly import (
    PreparedBoxBounds,
    HorizonVariableSpec,
    TemporalClass,
    VariableBoxFamily,
    box_representation_decision,
    prepare_box_bounds,
    supports_reactive_power,
)
from cvxopf.generator import DispatchableGenerator
from cvxopf.hvdc import HVDCLink
from cvxopf.load import Load
from cvxopf.nondispatchable import NondispatchableUnit
from cvxopf.storage import StorageUnitIdeal
from cvxopf.storage_lossy import StorageUnitLossy


def _array(prepared: Mapping[str, object], key: str) -> np.ndarray:
    """Return one prepared numerical array under the typed adapter contract."""
    return cast(np.ndarray, prepared[key])


def _require_explicit_bounds(
    context: VectorizedContext, *families: VariableBoxFamily,
) -> None:
    """Keep the reactive device path consistent with the bound registry."""
    for family in families:
        decision = box_representation_decision(context.formulation, family)
        if decision.representation != "explicit":
            raise RuntimeError(
                f"{context.formulation} {family.value} requires explicit bounds"
            )


def _leaf_bounds(
    lower: np.ndarray,
    upper: np.ndarray,
    *,
    native_shape: tuple[int, ...],
    context: VectorizedContext,
    family: VariableBoxFamily,
    lower_temporal_class: TemporalClass = "static",
    upper_temporal_class: TemporalClass = "static",
    variable_temporal_class: Literal["interval", "boundary"] = "interval",
) -> Mapping[str, object]:
    """Return validated CVXPY leaf-bound attributes for one horizon variable."""
    decision = box_representation_decision(context.formulation, family)
    if decision.representation != "leaf":
        raise RuntimeError(
            f"{context.formulation} {family.value} is not qualified for leaf bounds"
        )
    box = prepare_box_bounds(
        lower,
        upper,
        native_shape=native_shape,
        horizon_steps=context.horizon_steps,
        lower_temporal_class=lower_temporal_class,
        upper_temporal_class=upper_temporal_class,
        variable_temporal_class=variable_temporal_class,
    )
    if context.numerical_preparation.exact_fixed_boxes and family in EXACT_BOX_FAMILIES:
        return {"bounds": prepared_leaf_bounds(box, exact=True)}
    return {"bounds": [box.lower, box.upper]}


def _selected_box(
    variable: cp.Variable, lower: np.ndarray, upper: np.ndarray,
    context: StepContext | VectorizedContext, family: VariableBoxFamily,
    *, lower_temporal_class: TemporalClass = "static",
    upper_temporal_class: TemporalClass = "static",
) -> OperatingSetContribution:
    """Use the temporal authority once, including single-step numeric faces."""
    vectorized = isinstance(context, VectorizedContext)
    box = prepare_box_bounds(
        lower, upper, native_shape=(variable.shape[0],),
        horizon_steps=context.horizon_steps if isinstance(context, VectorizedContext) else 1,
        lower_temporal_class=lower_temporal_class, upper_temporal_class=upper_temporal_class,
        variable_temporal_class="interval",
    )
    if not vectorized:
        box = PreparedBoxBounds(box.lower[:, 0], box.upper[:, 0])
    representation = (
        box_representation_decision(context.formulation, family).representation
        if vectorized else "explicit"
    )
    return emit_exact_box(variable, box, family, representation)


def _capability_options(context: StepContext | VectorizedContext) -> dict[str, bool]:
    """Keep disabled component invocations unchanged, including keyword shape."""
    if not context.numerical_preparation.normalize_device_limits:
        return {}
    return {"normalize_limits": True, "use_soc": context.formulation == "socp"}


def _time_major_values(
    values: np.ndarray,
    temporal_class: TemporalClass,
    *,
    horizon_steps: int,
    device_count: int,
    label: str,
) -> np.ndarray:
    """Validate temporal provenance and expose a non-tiled time-major view."""
    source = np.asarray(values, dtype=float)
    expected = (
        (device_count,) if temporal_class == "static" else (horizon_steps, device_count)
    )
    if source.shape != expected:
        raise ValueError(
            f"{label} with temporal_class={temporal_class!r} must have shape "
            f"{expected}, got {source.shape}"
        )
    if temporal_class == "static":
        return np.broadcast_to(source[np.newaxis, :], (horizon_steps, device_count))
    return source


def _load_prepare(
    units: Sequence[Load],
    inputs: "LoadInputs | None",
    context: PreparationContext,
) -> Mapping[str, object]:
    """Prepare fixed or sheddable loads and synchronized exogenous data."""
    prepared = load._prepare_data(
        list(units),
        context.nb,
        dict(context.ext_to_int),
        set(context.ext_bus_ids),
    )
    if inputs is None:
        p_source = _array(prepared, "load_p_mw")
        q_source = _array(prepared, "load_q_mvar")
        p_temporal_class: TemporalClass = "static"
        q_temporal_class: TemporalClass = "static"
    else:
        p_source = inputs.p_mw
        q_source = inputs.q_mvar
        p_temporal_class = inputs.p_temporal_class
        q_temporal_class = inputs.q_temporal_class
    p_mw = _time_major_values(
        p_source,
        p_temporal_class,
        horizon_steps=context.horizon_steps,
        device_count=len(units),
        label="load input channels (active)",
    )
    q_mvar = _time_major_values(
        q_source,
        q_temporal_class,
        horizon_steps=context.horizon_steps,
        device_count=len(units),
        label="load input channels (reactive)",
    )
    if not np.all(np.isfinite(p_mw)) or not np.all(np.isfinite(q_mvar)):
        raise ValueError("load input channels must contain only finite values")
    if inputs is not None and inputs.has_reactive is not None:
        if inputs.has_reactive.shape != (len(units),):
            raise ValueError(
                "load reactive-channel metadata must have shape "
                f"({len(units)},), got {inputs.has_reactive.shape}"
            )
        prepared = dict(prepared)
        prepared["load_has_reactive"] = inputs.has_reactive
    prepared["_load_p_mw_source"] = p_source
    prepared["_load_q_mvar_source"] = q_source
    prepared["_load_p_temporal_class"] = p_temporal_class
    prepared["_load_q_temporal_class"] = q_temporal_class
    prepared["_load_vectorized_assembly"] = (
        False if inputs is None else inputs.vectorized_assembly
    )
    prepared["_load_p_mw_by_step"] = p_mw
    prepared["_load_q_mvar_by_step"] = q_mvar
    vectorized_preparation = cast(bool, prepared["_load_vectorized_assembly"])
    prepared["_load_parameters"] = (
        None
        if cast(int, prepared["nsheddable"]) == 0 or vectorized_preparation
        else load._PreparedLoadParameters.create(p_mw, q_mvar)
    )
    return prepared


def _load_metadata(
    prepared: Mapping[str, object],
    formulation: Formulation,
) -> Mapping[str, object]:
    metadata = dict(load._build_metadata(dict(prepared)))
    if cast(bool, prepared["_load_vectorized_assembly"]):
        metadata["load_p_temporal_class"] = prepared["_load_p_temporal_class"]
        metadata["load_q_temporal_class"] = prepared["_load_q_temporal_class"]
        metadata["load_p_source_mw"] = prepared["_load_p_mw_source"]
        metadata["load_q_source_mvar"] = prepared["_load_q_mvar_source"]
    return metadata


def _load_variable_specs(
    units: Sequence[Load],
    prepared: Mapping[str, object],
    context: StepContext,
) -> tuple[VariableSpec, ...]:
    nsheddable = cast(int, prepared["nsheddable"])
    if nsheddable == 0:
        return ()
    return (VariableSpec("load_shed_fraction", (nsheddable,)),)


def _load_step_channels(
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> Mapping[str, cp.Expression]:
    """Return all load input, served, and conditional shed channels."""
    parameters = cast(load._PreparedLoadParameters | None, prepared["_load_parameters"])
    if parameters is None:
        p_load = cp.Constant(_array(prepared, "_load_p_mw_by_step")[context.step])
        q_load = cp.Constant(_array(prepared, "_load_q_mvar_by_step")[context.step])
        p_eligible = cp.Constant(np.empty(0))
    else:
        p_load = parameters.p_load_mw[context.step]
        q_load = parameters.q_load_mvar[context.step]
        p_eligible = parameters.p_eligible_mw[context.step]
    channels = load.served_and_shed_expressions(
        p_load,
        q_load,
        p_eligible,
        variables.get("load_shed_fraction"),
        _array(prepared, "sheddable_load_indices"),
        cast(int, prepared["nload"]),
    )
    if not supports_reactive_power(context.formulation):
        channels.pop("q_load_served", None)
        channels.pop("q_load_shed", None)
    return channels


def _load_injections(
    units: Sequence[Load],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> InjectionContribution:
    channels = _load_step_channels(prepared, variables, context)
    incidence = _array(prepared, "Cload")
    if supports_reactive_power(context.formulation):
        p_pu, q_pu, inv_base_mva = load.ac_injections(
            channels["p_load_served"],
            channels["q_load_served"],
            incidence,
        )
    else:
        p_pu, q_pu, inv_base_mva = load.dc_injections(
            channels["p_load_served"], incidence
        )
    return InjectionContribution(p_pu, q_pu, inv_base_mva)


def _load_operating_constraints(
    units: Sequence[Load],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> OperatingSetContribution:
    fraction = variables.get("load_shed_fraction")
    if fraction is None:
        return OperatingSetContribution()
    parameters = cast(load._PreparedLoadParameters, prepared["_load_parameters"])
    indices = _array(prepared, "sheddable_load_indices")
    maximum_fraction = _array(prepared, "load_max_shed_fraction")[indices]
    constraint_method = (
        load.ac_operating_constraints
        if supports_reactive_power(context.formulation)
        else load.dc_operating_constraints
    )
    return OperatingSetContribution(tuple(
        constraint_method(
            fraction,
            maximum_fraction,
            parameters.eligibility_mask[context.step, indices],
        )
    ))


def _load_step_cost(
    units: Sequence[Load],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> cp.Expression | None:
    channels = _load_step_channels(prepared, variables, context)
    p_shed = channels.get("p_load_shed")
    if p_shed is None:
        return None
    indices = _array(prepared, "sheddable_load_indices")
    costs = _array(prepared, "load_shedding_cost_per_mwh")[indices]
    return load.shedding_cost_rate(p_shed, costs)


def _load_cost_coordinates(
    prepared: Mapping[str, object], variables: Mapping[str, cp.Variable],
    context: StepContext, rate: cp.Expression,
) -> tuple[CostCoordinateTerm, ...]:
    fraction = variables.get("load_shed_fraction")
    if fraction is None:
        return ()
    indices = _array(prepared, "sheddable_load_indices")
    parameters = cast(load._PreparedLoadParameters, prepared["_load_parameters"])
    weights = cp.multiply(_array(prepared, "load_shedding_cost_per_mwh")[indices],
                          parameters.p_eligible_mw[context.step, indices])
    return (CostCoordinateTerm(rate, (CostCoordinateLeaf(fraction, weights, rate, "shedding"),)),)


def _load_step_expressions(
    units: Sequence[Load],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> Mapping[str, cp.Expression]:
    return _load_step_channels(prepared, variables, context)


def _load_horizon(
    units: Sequence[Load],
    prepared: Mapping[str, object],
    variable_history: Mapping[str, Sequence[cp.Variable]],
    context: HorizonContext,
) -> HorizonContribution:
    if cast(int, prepared["nsheddable"]) == 0:
        return HorizonContribution(constraints=tuple(load.coupling_constraints()))
    parameters = cast(load._PreparedLoadParameters, prepared["_load_parameters"])
    indices = _array(prepared, "sheddable_load_indices")
    fractions = variable_history["load_shed_fraction"]
    shed_by_step = [
        cp.multiply(
            fractions[step],
            parameters.p_eligible_mw[step, indices],
        )
        for step in range(context.horizon_steps)
    ]
    ens_by_load = cp.multiply(context.delta, sum(shed_by_step))
    return HorizonContribution(
        expressions={
            "energy_not_served_by_load": ens_by_load,
            "energy_not_served": cp.sum(ens_by_load),
        }
    )


def _load_vectorized_variable_specs(
    units: Sequence[Load],
    prepared: Mapping[str, object],
    context: VectorizedContext,
) -> tuple[HorizonVariableSpec, ...]:
    nsheddable = cast(int, prepared["nsheddable"])
    if nsheddable == 0:
        return ()
    if supports_reactive_power(context.formulation):
        _require_explicit_bounds(context, VariableBoxFamily.LOAD_SHED_FRACTION)
        return (HorizonVariableSpec("load_shed_fraction", (nsheddable,)),)
    indices = _array(prepared, "sheddable_load_indices")
    maximum = _array(prepared, "load_max_shed_fraction")[indices]
    p_temporal_class = cast(TemporalClass, prepared["_load_p_temporal_class"])
    active = (
        _array(prepared, "_load_p_mw_source")[indices]
        if p_temporal_class == "static"
        else _array(prepared, "_load_p_mw_by_step")[:, indices]
    )
    upper = (active > 0.0).astype(float) * (
        maximum if p_temporal_class == "static" else maximum[np.newaxis, :]
    )
    attributes = _leaf_bounds(
        np.zeros(nsheddable),
        upper,
        native_shape=(nsheddable,),
        context=context,
        family=VariableBoxFamily.LOAD_SHED_FRACTION,
        lower_temporal_class="static",
        upper_temporal_class=p_temporal_class,
    )
    return (
        HorizonVariableSpec(
            "load_shed_fraction",
            (nsheddable,),
            attributes=attributes,
        ),
    )


def _load_vectorized_assembly(
    units: Sequence[Load],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: VectorizedContext,
) -> VectorizedModelContribution:
    p_values = _array(prepared, "_load_p_mw_by_step").T

    def load_constant(channel: str, unit: str) -> cp.Expression:
        source = _array(prepared, f"_load_{channel}_{unit}_source")
        if source.size == 0:
            # Empty affine expressions lose their axes on value evaluation.
            return cp.Constant(np.empty((0, context.horizon_steps)))
        if prepared[f"_load_{channel}_temporal_class"] == "static":
            # Copying a broadcast NumPy view inside Constant can materialize T
            # columns. Keep the leaf compact and broadcast in the graph instead.
            return cp.broadcast_to(
                cp.Constant(source[:, np.newaxis]),
                (source.size, context.horizon_steps),
            )
        return cp.Constant(source.T)

    p_load = load_constant("p", "mw")
    q_load = load_constant("q", "mvar")
    expressions: dict[str, cp.Expression] = {
        "p_load": p_load,
        "q_load": q_load,
    }
    fraction = variables.get("load_shed_fraction")
    stage_cost_rate: cp.Expression | None = None
    horizon = HorizonContribution()
    constraints: tuple[cp.Constraint, ...] = ()
    if fraction is None:
        p_served = p_load
        q_served = q_load
        expressions["p_load_served"] = p_served
        if supports_reactive_power(context.formulation):
            expressions["q_load_served"] = q_served
    else:
        indices = _array(prepared, "sheddable_load_indices")
        p_temporal_class = cast(TemporalClass, prepared["_load_p_temporal_class"])
        eligible_values = (
            np.maximum(_array(prepared, "_load_p_mw_source"), 0.0)[:, np.newaxis]
            if p_temporal_class == "static"
            else np.maximum(p_values, 0.0)
        )
        channels = load.served_and_shed_expressions(
            p_load,
            q_load,
            cp.Constant(eligible_values),
            fraction,
            indices,
            cast(int, prepared["nload"]),
            interval_axis=1,
        )
        q_served = channels["q_load_served"]
        if not supports_reactive_power(context.formulation):
            channels.pop("q_load_served", None)
            channels.pop("q_load_shed", None)
        else:
            constraints = tuple(load.shedding_constraints(
                fraction,
                _array(prepared, "load_max_shed_fraction")[indices, np.newaxis],
                cp.Constant((p_values[indices] > 0).astype(float)),
            ))
        p_shed = channels["p_load_shed"]
        p_served = channels["p_load_served"]
        costs = _array(prepared, "load_shedding_cost_per_mwh")[indices]
        stage_cost_rate = load.shedding_cost_rate(
            p_shed,
            costs[:, np.newaxis],
            interval_axis=1,
        )
        ens_by_load = cp.multiply(context.delta, cp.sum(p_shed, axis=1))
        expressions.update(channels)
        horizon = HorizonContribution(
            expressions={
                "energy_not_served_by_load": ens_by_load,
                "energy_not_served": cp.sum(ens_by_load),
            }
        )
    if supports_reactive_power(context.formulation):
        p_pu, q_pu, scale = load.ac_injections(p_served, q_served, _array(prepared, "Cload"))
    else:
        p_pu, q_pu, scale = load.dc_injections(p_served, _array(prepared, "Cload"))
    return VectorizedModelContribution(
        injection=InjectionContribution(p_pu, q_pu, scale),
        operating_constraints=constraints,
        stage_cost_rate=stage_cost_rate,
        cost_coordinates=(() if fraction is None or context.formulation != "ac" else
                          (CostCoordinateTerm(stage_cost_rate, (CostCoordinateLeaf(fraction,
                           cp.Constant(costs[:, np.newaxis] * eligible_values[indices]),
                           stage_cost_rate, "shedding"),), 0),)),
        expressions=expressions,
        horizon=horizon,
    )


LOAD_AC = FormulationAdapter[Load](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_load_variable_specs,
    injections=_load_injections,
    operating_constraints=_load_operating_constraints,
    step_cost=_load_step_cost,
    cost_coordinates=_load_cost_coordinates,
    step_expressions=_load_step_expressions,
    horizon=_load_horizon,
    vectorized_variable_specs=_load_vectorized_variable_specs,
    vectorized_assembly=_load_vectorized_assembly,
)
LOAD_DC = FormulationAdapter[Load](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_load_variable_specs,
    injections=_load_injections,
    operating_constraints=_load_operating_constraints,
    step_cost=_load_step_cost,
    step_expressions=_load_step_expressions,
    horizon=_load_horizon,
    vectorized_variable_specs=_load_vectorized_variable_specs,
    vectorized_assembly=_load_vectorized_assembly,
)


@dataclass(frozen=True)
class LoadInputs:
    """Normalized load channels and effective reactive definition by device."""

    p_mw: np.ndarray
    q_mvar: np.ndarray
    has_reactive: np.ndarray | None = None
    p_temporal_class: TemporalClass = "interval"
    q_temporal_class: TemporalClass = "interval"
    vectorized_assembly: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "p_mw", np.array(self.p_mw, dtype=float, copy=True))
        object.__setattr__(
            self, "q_mvar", np.array(self.q_mvar, dtype=float, copy=True)
        )
        if self.p_temporal_class not in {"static", "interval"}:
            raise ValueError("active load temporal class must be static or interval")
        if self.q_temporal_class not in {"static", "interval"}:
            raise ValueError("reactive load temporal class must be static or interval")
        if self.has_reactive is not None:
            object.__setattr__(
                self,
                "has_reactive",
                np.array(self.has_reactive, dtype=bool, copy=True),
            )


LOAD_ADAPTER = ComponentAdapter[Load, LoadInputs | None](
    name="load",
    prepare=_load_prepare,
    metadata=_load_metadata,
    formulations={
        "ac": LOAD_AC,
        "socp": LOAD_AC,
        "lossy_dc": LOAD_DC,
        "singlenode_dc": LOAD_DC,
    },
    cost_expression_name="load_shedding_cost",
)


def _generator_prepare(
    units: Sequence[DispatchableGenerator],
    inputs: bool | None,
    context: PreparationContext,
) -> Mapping[str, object]:
    data = generator._prepare_data(
        list(units),
        context.base_mva,
        context.nb,
        dict(context.ext_to_int),
        set(context.ext_bus_ids),
        horizon_steps=context.horizon_steps,
    )
    if inputs:
        data["_Cg_sparse"] = cp.Constant(csr_matrix(data["Cg"]))
    return data


def _reactive_generator_incidence(
    prepared: Mapping[str, object], formulation: Formulation,
) -> np.ndarray | cp.Constant:
    """Use the private sparse operand for AC, not for SOCP."""
    if formulation == "ac" and "_Cg_sparse" in prepared:
        return cast(cp.Constant, prepared["_Cg_sparse"])
    return _array(prepared, "Cg")


def _generator_metadata(
    prepared: Mapping[str, object],
    formulation: Formulation,
) -> Mapping[str, object]:
    return generator._build_metadata(dict(prepared), reactive=supports_reactive_power(formulation))


def _generator_variable_specs(
    units: Sequence[DispatchableGenerator],
    prepared: Mapping[str, object],
    context: StepContext,
) -> tuple[VariableSpec, ...]:
    shape = (cast(int, prepared["ng"]),)
    specs = [VariableSpec("Pg", shape)]
    if supports_reactive_power(context.formulation):
        specs.append(VariableSpec("Qg", shape))
    return tuple(specs)


def _generator_injections(
    units: Sequence[DispatchableGenerator],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> InjectionContribution:
    if supports_reactive_power(context.formulation):
        p_pu, q_pu, inv_base_mva = generator.ac_injections(
            list(units),
            variables["Pg"],
            variables["Qg"],
            dict(context.ext_to_int),
            incidence=_reactive_generator_incidence(prepared, context.formulation),
        )
    else:
        p_pu, q_pu, inv_base_mva = generator.dc_injections(
            list(units),
            variables["Pg"],
            dict(context.ext_to_int),
            incidence=_array(prepared, "Cg"),
        )
    return InjectionContribution(p_pu, q_pu, inv_base_mva)


def _bound_source(
    prepared: Mapping[str, object], key: str,
) -> tuple[np.ndarray, TemporalClass]:
    if f"{key}_series" in prepared:
        return _array(prepared, f"{key}_series"), "interval"
    return _array(prepared, key), "static"


def _bound_values(
    prepared: Mapping[str, object], key: str, context: StepContext | VectorizedContext,
) -> np.ndarray:
    values, temporal = _bound_source(prepared, key)
    if isinstance(context, VectorizedContext):
        return values.T if temporal == "interval" else values[:, np.newaxis]
    return values[context.step] if temporal == "interval" else values


def _generator_exact_box(
    prepared: Mapping[str, object], variable: cp.Variable,
    context: StepContext | VectorizedContext,
) -> OperatingSetContribution:
    if isinstance(context, VectorizedContext):
        lower, lower_temporal = _bound_source(prepared, "Pgmin")
        upper, upper_temporal = _bound_source(prepared, "Pgmax")
    else:
        lower, upper = (_bound_values(prepared, key, context) for key in ("Pgmin", "Pgmax"))
        lower_temporal = upper_temporal = "static"
    return _selected_box(
        variable, lower, upper, context, VariableBoxFamily.DISPATCHABLE_P,
        lower_temporal_class=lower_temporal, upper_temporal_class=upper_temporal,
    )


def _generator_operating_constraints(
    units: Sequence[DispatchableGenerator],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> OperatingSetContribution:
    if supports_reactive_power(context.formulation):
        constraints = generator.ac_operating_constraints(
            variables["Pg"],
            variables["Qg"],
            _bound_values(prepared, "Pgmin", context),
            _bound_values(prepared, "Pgmax", context),
            _bound_values(prepared, "Qgmin", context),
            _bound_values(prepared, "Qgmax", context),
            **({"include_real_box": False} if context.numerical_preparation.exact_fixed_boxes else {}),
        )
    else:
        constraints = generator.dc_operating_constraints(
            variables["Pg"],
            _bound_values(prepared, "Pgmin", context),
            _bound_values(prepared, "Pgmax", context),
        )
    if context.numerical_preparation.exact_fixed_boxes:
        box = _generator_exact_box(prepared, variables["Pg"], context)
        other = tuple(constraints) if supports_reactive_power(context.formulation) else ()
        return OperatingSetContribution(box.constraints + other, box.exact_boxes)
    return OperatingSetContribution(tuple(constraints))


def _generator_network_constraints(
    units: Sequence[DispatchableGenerator],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext | VectorizedContext,
) -> tuple[cp.Constraint, ...]:
    state = context.network_state
    if supports_reactive_power(context.formulation):
        assert isinstance(state, (ACNetworkState, SquaredVoltageNetworkState))
        squared = isinstance(state, SquaredVoltageNetworkState)
        voltage = (state.voltage_squared if isinstance(state, SquaredVoltageNetworkState)
                   else state.voltage)
        constraints = generator.voltage_setpoint_constraints(
            list(units),
            voltage,
            dict(context.ext_to_int),
            state.controlled_buses,
            enforce_vset=state.enforce_vset,
            squared=squared,
        )
    else:
        constraints = generator.dc_network_constraints(
            list(units),
            state,
            dict(context.ext_to_int),
            (),
            enforce_vset=False,
        )
    return tuple(constraints)


def _generator_step_cost(
    units: Sequence[DispatchableGenerator],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> cp.Expression:
    return generator.prepared_cost_rate(
        prepared, context.base_mva * variables["Pg"], step=context.step,
    )


def _generator_horizon(
    units: Sequence[DispatchableGenerator],
    prepared: Mapping[str, object],
    variable_history: Mapping[str, Sequence[cp.Variable]],
    context: HorizonContext,
) -> HorizonContribution:
    q_history = variable_history.get("Qg")
    constraints = generator.coupling_constraints(
        list(units),
        list(variable_history["Pg"]),
        None if q_history is None else list(q_history),
        context.delta,
    )
    return HorizonContribution(constraints=tuple(constraints))


def _generator_vectorized_variable_specs(
    units: Sequence[DispatchableGenerator],
    prepared: Mapping[str, object],
    context: VectorizedContext,
) -> tuple[HorizonVariableSpec, ...]:
    ng = cast(int, prepared["ng"])
    if supports_reactive_power(context.formulation):
        _require_explicit_bounds(
            context, VariableBoxFamily.DISPATCHABLE_P, VariableBoxFamily.DISPATCHABLE_Q,
        )
        return (HorizonVariableSpec("Pg", (ng,)), HorizonVariableSpec("Qg", (ng,)))
    lower, lower_temporal = _bound_source(prepared, "Pgmin")
    upper, upper_temporal = _bound_source(prepared, "Pgmax")
    attributes = _leaf_bounds(
        lower, upper,
        lower_temporal_class=lower_temporal,
        upper_temporal_class=upper_temporal,
        native_shape=(ng,),
        context=context,
        family=VariableBoxFamily.DISPATCHABLE_P,
    )
    return (HorizonVariableSpec("Pg", (ng,), attributes=attributes),)


def _generator_vectorized_assembly(
    units: Sequence[DispatchableGenerator],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: VectorizedContext,
) -> VectorizedModelContribution:
    constraints: tuple[cp.Constraint, ...] = ()
    network: tuple[cp.Constraint, ...] = ()
    box = OperatingSetContribution()
    if supports_reactive_power(context.formulation):
        p_pu, q_pu, scale = generator.ac_injections(
            list(units), variables["Pg"], variables["Qg"],
            dict(context.ext_to_int),
            incidence=_reactive_generator_incidence(prepared, context.formulation),
        )
        constraints = tuple(generator.ac_operating_constraints(
            variables["Pg"], variables["Qg"],
            *[_bound_values(prepared, key, context)
              for key in ("Pgmin", "Pgmax", "Qgmin", "Qgmax")],
            **({"include_real_box": False} if context.numerical_preparation.exact_fixed_boxes else {}),
        ))
        network = _generator_network_constraints(units, prepared, variables, context)
    else:
        p_pu, q_pu, scale = generator.dc_injections(
            list(units), variables["Pg"], dict(context.ext_to_int),
            incidence=_array(prepared, "Cg"),
        )
    if context.numerical_preparation.exact_fixed_boxes:
        box = _generator_exact_box(prepared, variables["Pg"], context)
        constraints = box.constraints + constraints
    cost_rate = generator.prepared_cost_rate(
        prepared, context.base_mva * variables["Pg"],
    )
    return VectorizedModelContribution(
        injection=InjectionContribution(p_pu, q_pu, scale),
        operating_constraints=constraints,
        network_constraints=network,
        stage_cost_rate=cost_rate,
        exact_boxes=box.exact_boxes,
    )


GENERATOR_AC = FormulationAdapter[DispatchableGenerator](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_generator_variable_specs,
    injections=_generator_injections,
    operating_constraints=_generator_operating_constraints,
    network_constraints=_generator_network_constraints,
    step_cost=_generator_step_cost,
    horizon=_generator_horizon,
    vectorized_variable_specs=_generator_vectorized_variable_specs,
    vectorized_assembly=_generator_vectorized_assembly,
)
GENERATOR_DC = FormulationAdapter[DispatchableGenerator](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_generator_variable_specs,
    injections=_generator_injections,
    operating_constraints=_generator_operating_constraints,
    network_constraints=_generator_network_constraints,
    step_cost=_generator_step_cost,
    horizon=_generator_horizon,
    vectorized_variable_specs=_generator_vectorized_variable_specs,
    vectorized_assembly=_generator_vectorized_assembly,
)
GENERATOR_ADAPTER = ComponentAdapter[DispatchableGenerator, bool | None](
    name="generator",
    prepare=_generator_prepare,
    metadata=_generator_metadata,
    formulations={
        "ac": GENERATOR_AC,
        "socp": GENERATOR_AC,
        "lossy_dc": GENERATOR_DC,
        "singlenode_dc": GENERATOR_DC,
    },
)


@dataclass(frozen=True)
class NondispatchableInputs:
    """Normalized ND availability supplied to component preparation."""

    available_mw: np.ndarray
    temporal_class: TemporalClass = "interval"
    vectorized_assembly: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "available_mw",
            np.array(self.available_mw, dtype=float, copy=True),
        )
        if self.temporal_class not in {"static", "interval"}:
            raise ValueError(
                "nondispatchable temporal class must be static or interval"
            )


def _nd_prepare(
    units: Sequence[NondispatchableUnit],
    inputs: NondispatchableInputs,
    context: PreparationContext,
) -> Mapping[str, object]:
    source = inputs.available_mw
    available = _time_major_values(
        source,
        inputs.temporal_class,
        horizon_steps=context.horizon_steps,
        device_count=len(units),
        label="nondispatchable availability",
    )
    if not np.all(np.isfinite(available)) or np.any(available < 0):
        raise ValueError(
            "nondispatchable availability must contain finite, nonnegative values"
        )
    prepared = nondispatchable._prepare_data(
        list(units),
        context.nb,
        dict(context.ext_to_int),
        set(context.ext_bus_ids),
    )
    prepared["nd_available_source_mw"] = source
    prepared["nd_available_temporal_class"] = inputs.temporal_class
    prepared["nd_vectorized_assembly"] = inputs.vectorized_assembly
    prepared["nd_available_mw"] = available
    prepared["horizon_steps"] = context.horizon_steps
    prepared["is_multistep"] = context.is_multistep
    return prepared


def _nd_metadata(
    prepared: Mapping[str, object],
    formulation: Formulation,
) -> Mapping[str, object]:
    metadata = dict(nondispatchable._build_metadata(dict(prepared)))
    available = _array(prepared, "nd_available_mw")
    if cast(bool, prepared["is_multistep"]):
        metadata["nd_available"] = available
    else:
        metadata["nd_p_available"] = available[0]
    if cast(bool, prepared["nd_vectorized_assembly"]):
        metadata["nd_available_temporal_class"] = prepared[
            "nd_available_temporal_class"
        ]
        metadata["nd_available_source_mw"] = prepared["nd_available_source_mw"]
    return metadata


def _nd_variable_specs(
    units: Sequence[NondispatchableUnit],
    prepared: Mapping[str, object],
    context: StepContext,
) -> tuple[VariableSpec, ...]:
    shape = (cast(int, prepared["nnd"]),)
    specs = [VariableSpec("p_nd", shape)]
    if supports_reactive_power(context.formulation):
        specs.append(VariableSpec("q_nd", shape))
    return tuple(specs)


def _nd_injections(
    units: Sequence[NondispatchableUnit],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> InjectionContribution:
    if supports_reactive_power(context.formulation):
        p_pu, q_pu, inv_base_mva = nondispatchable.ac_injections(
            list(units),
            variables["p_nd"],
            variables["q_nd"],
            dict(context.ext_to_int),
            incidence=_array(prepared, "Cnd"),
        )
    else:
        p_pu, q_pu, inv_base_mva = nondispatchable.dc_injections(
            list(units),
            variables["p_nd"],
            dict(context.ext_to_int),
            incidence=_array(prepared, "Cnd"),
        )
    return InjectionContribution(p_pu, q_pu, inv_base_mva)


def _nd_operating_constraints(
    units: Sequence[NondispatchableUnit],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> OperatingSetContribution:
    available = _array(prepared, "nd_available_mw")[context.step]
    if supports_reactive_power(context.formulation):
        constraints = nondispatchable.ac_operating_constraints(
            list(units),
            variables["p_nd"],
            variables["q_nd"],
            available,
            **_capability_options(context),
            **({"include_real_box": False} if context.numerical_preparation.exact_fixed_boxes else {}),
        )
    else:
        constraints = nondispatchable.dc_operating_constraints(
            list(units),
            variables["p_nd"],
            available,
        )
    if context.numerical_preparation.exact_fixed_boxes:
        box = _selected_box(
            variables["p_nd"], np.zeros(len(units)), available,
            context, VariableBoxFamily.NONDISPATCHABLE_REAL_POWER,
        )
        other = tuple(constraints) if supports_reactive_power(context.formulation) else (
            variables["p_nd"] <= _array(prepared, "nd_apparent_power_rating"),
        )
        return OperatingSetContribution(box.constraints + other, box.exact_boxes)
    return OperatingSetContribution(tuple(constraints))


def _nd_horizon(
    units: Sequence[NondispatchableUnit],
    prepared: Mapping[str, object],
    variable_history: Mapping[str, Sequence[cp.Variable]],
    context: HorizonContext,
) -> HorizonContribution:
    q_history = variable_history.get("q_nd")
    constraints = nondispatchable.coupling_constraints(
        list(units),
        list(variable_history["p_nd"]),
        None if q_history is None else list(q_history),
        context.delta,
    )
    return HorizonContribution(constraints=tuple(constraints))


def _nd_vectorized_variable_specs(
    units: Sequence[NondispatchableUnit],
    prepared: Mapping[str, object],
    context: VectorizedContext,
) -> tuple[HorizonVariableSpec, ...]:
    nnd = cast(int, prepared["nnd"])
    if supports_reactive_power(context.formulation):
        _require_explicit_bounds(context, VariableBoxFamily.NONDISPATCHABLE_REAL_POWER)
        return (HorizonVariableSpec("p_nd", (nnd,)), HorizonVariableSpec("q_nd", (nnd,)))
    temporal_class = cast(TemporalClass, prepared["nd_available_temporal_class"])
    available = (
        _array(prepared, "nd_available_source_mw")
        if temporal_class == "static"
        else _array(prepared, "nd_available_mw")
    )
    rating = _array(prepared, "nd_apparent_power_rating")
    upper = np.minimum(
        available,
        rating if temporal_class == "static" else rating[np.newaxis, :],
    )
    attributes = _leaf_bounds(
        np.zeros(nnd),
        upper,
        native_shape=(nnd,),
        context=context,
        family=VariableBoxFamily.NONDISPATCHABLE_REAL_POWER,
        lower_temporal_class="static",
        upper_temporal_class=temporal_class,
    )
    return (HorizonVariableSpec("p_nd", (nnd,), attributes=attributes),)


def _nd_vectorized_assembly(
    units: Sequence[NondispatchableUnit],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: VectorizedContext,
) -> VectorizedModelContribution:
    constraints: tuple[cp.Constraint, ...] = ()
    box = OperatingSetContribution()
    if supports_reactive_power(context.formulation):
        p_pu, q_pu, scale = nondispatchable.ac_injections(
            list(units), variables["p_nd"], variables["q_nd"],
            dict(context.ext_to_int), incidence=_array(prepared, "Cnd"),
        )
        constraints = tuple(nondispatchable.vectorized_ac_operating_constraints(
            list(units), variables["p_nd"], variables["q_nd"],
            _array(prepared, "nd_available_mw").T,
            **_capability_options(context),
            **({"include_real_box": False} if context.numerical_preparation.exact_fixed_boxes else {}),
        ))
    else:
        p_pu, q_pu, scale = nondispatchable.dc_injections(
            list(units), variables["p_nd"], dict(context.ext_to_int),
            incidence=_array(prepared, "Cnd"),
        )
    if context.numerical_preparation.exact_fixed_boxes:
        available = _array(prepared, "nd_available_mw")
        upper = available if supports_reactive_power(context.formulation) else np.minimum(
            available, _array(prepared, "nd_apparent_power_rating")[None, :]
        )
        box = _selected_box(
            variables["p_nd"], np.zeros(len(units)), upper, context,
            VariableBoxFamily.NONDISPATCHABLE_REAL_POWER, upper_temporal_class="interval",
        )
        constraints = box.constraints + constraints
    return VectorizedModelContribution(
        injection=InjectionContribution(p_pu, q_pu, scale),
        operating_constraints=constraints,
        exact_boxes=box.exact_boxes,
    )


ND_AC = FormulationAdapter[NondispatchableUnit](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_nd_variable_specs,
    injections=_nd_injections,
    operating_constraints=_nd_operating_constraints,
    horizon=_nd_horizon,
    vectorized_variable_specs=_nd_vectorized_variable_specs,
    vectorized_assembly=_nd_vectorized_assembly,
)
ND_DC = FormulationAdapter[NondispatchableUnit](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_nd_variable_specs,
    injections=_nd_injections,
    operating_constraints=_nd_operating_constraints,
    horizon=_nd_horizon,
    vectorized_variable_specs=_nd_vectorized_variable_specs,
    vectorized_assembly=_nd_vectorized_assembly,
)
NONDISPATCHABLE_ADAPTER = ComponentAdapter[NondispatchableUnit, NondispatchableInputs](
    name="nondispatchable",
    prepare=_nd_prepare,
    metadata=_nd_metadata,
    formulations={
        "ac": ND_AC,
        "socp": ND_AC,
        "lossy_dc": ND_DC,
        "singlenode_dc": ND_DC,
    },
)


def _storage_prepare(
    units: Sequence[StorageUnitIdeal],
    inputs: None,
    context: PreparationContext,
) -> Mapping[str, object]:
    prepared = storage._prepare_data(
        list(units),
        context.nb,
        dict(context.ext_to_int),
        set(context.ext_bus_ids),
        horizon_steps=context.horizon_steps,
    )
    prepared["storage_delta"] = context.delta
    return prepared


def _storage_metadata(
    prepared: Mapping[str, object],
    formulation: Formulation,
) -> Mapping[str, object]:
    return storage._build_metadata(dict(prepared))


def _storage_variable_specs(
    units: Sequence[StorageUnitIdeal],
    prepared: Mapping[str, object],
    context: StepContext,
) -> tuple[VariableSpec, ...]:
    shape = (cast(int, prepared["ns"]),)
    specs = [VariableSpec("b", shape)]
    if supports_reactive_power(context.formulation):
        specs.append(VariableSpec("b_q", shape))
    specs.append(VariableSpec("soc", shape))
    return tuple(specs)


def _storage_injections(
    units: Sequence[StorageUnitIdeal],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> InjectionContribution:
    if supports_reactive_power(context.formulation):
        p_pu, q_pu, inv_base_mva = storage.ac_injections(
            list(units),
            variables["b"],
            variables["b_q"],
            dict(context.ext_to_int),
            incidence=_array(prepared, "Cs"),
        )
    else:
        p_pu, q_pu, inv_base_mva = storage.dc_injections(
            list(units),
            variables["b"],
            dict(context.ext_to_int),
            incidence=_array(prepared, "Cs"),
        )
    return InjectionContribution(p_pu, q_pu, inv_base_mva)


def _storage_operating_constraints(
    units: Sequence[StorageUnitIdeal],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> OperatingSetContribution:
    if supports_reactive_power(context.formulation):
        constraints = storage.ac_operating_constraints(
            list(units),
            variables["b"],
            variables["b_q"],
            variables["soc"],
            **_storage_limit_options(prepared, context),
            **_capability_options(context),
        )
    else:
        constraints = storage.dc_operating_constraints(
            list(units),
            variables["b"],
            variables["soc"],
            **_storage_limit_options(prepared, context),
        )
    return OperatingSetContribution(tuple(constraints))


def _storage_limit_options(
    prepared: Mapping[str, object], context: StepContext | VectorizedContext,
    prefix: str = "storage",
) -> dict[str, np.ndarray]:
    """Reuse prepared profile inputs, including profiles that collapsed to a fixed limit."""
    fields = cast(tuple[str, ...], prepared.get(f"{prefix}_profile_fields", ()))
    return {
        argument: _bound_values(prepared, f"{prefix}_{field}", context)
        for argument, field in (("rating", "apparent_power_rating"), ("capacity", "capacity"))
        if field in fields
    }


def _storage_step_cost(
    units: Sequence[StorageUnitIdeal],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> cp.Expression:
    return storage.storage_cost_expr(list(units), variables["b"])


def _storage_cost_coordinates(
    prepared: Mapping[str, object], variables: Mapping[str, cp.Variable],
    context: StepContext, rate: cp.Expression,
) -> tuple[CostCoordinateTerm, ...]:
    return (CostCoordinateTerm(rate, (CostCoordinateLeaf(
        variables["b"], cp.Constant(_array(prepared, "storage_aging_weight")), rate, "cycling"
    ),)),)


def _storage_horizon(
    units: Sequence[StorageUnitIdeal],
    prepared: Mapping[str, object],
    variable_history: Mapping[str, Sequence[cp.Variable]],
    context: HorizonContext,
) -> HorizonContribution:
    b_history = list(variable_history["b"])
    soc_history = list(variable_history["soc"])
    constraints = storage.coupling_constraints(
        list(units), b_history, soc_history, context.delta
    )
    terminal_cost = storage.terminal_cost_expr(list(units), soc_history[-1])
    return HorizonContribution(
        constraints=tuple(constraints),
        terminal_cost=terminal_cost,
    )


def _storage_vectorized_variable_specs(
    units: Sequence[StorageUnitIdeal],
    prepared: Mapping[str, object],
    context: VectorizedContext,
) -> tuple[HorizonVariableSpec, ...]:
    ns = cast(int, prepared["ns"])
    if supports_reactive_power(context.formulation):
        _require_explicit_bounds(context, VariableBoxFamily.STORAGE_SOC)
        return (
            HorizonVariableSpec("b", (ns,)), HorizonVariableSpec("b_q", (ns,)),
            HorizonVariableSpec("soc", (ns,), temporal_class="boundary",
                                result_view="post_step_boundaries"),
        )
    rating, rating_temporal = _bound_source(prepared, "storage_apparent_power_rating")
    capacity, capacity_temporal = _bound_source(prepared, "storage_capacity")
    if capacity_temporal == "interval":
        # The first entry bounds initial SoC as well as the first post-step
        # state; the remaining entries bound their corresponding time steps.
        capacity = np.vstack([capacity[0], capacity])
        capacity_temporal = "boundary"
    power_attributes = _leaf_bounds(
        -rating,
        rating,
        native_shape=(ns,),
        context=context,
        family=VariableBoxFamily.STORAGE_REAL_POWER,
        lower_temporal_class=rating_temporal,
        upper_temporal_class=rating_temporal,
    )
    soc_attributes = _leaf_bounds(
        np.zeros(ns),
        capacity,
        native_shape=(ns,),
        context=context,
        family=VariableBoxFamily.STORAGE_SOC,
        upper_temporal_class=capacity_temporal,
        variable_temporal_class="boundary",
    )
    return (
        HorizonVariableSpec("b", (ns,), attributes=power_attributes),
        HorizonVariableSpec(
            "soc",
            (ns,),
            temporal_class="boundary",
            attributes=soc_attributes,
            result_view="post_step_boundaries",
        ),
    )


def _storage_vectorized_assembly(
    units: Sequence[StorageUnitIdeal],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: VectorizedContext,
) -> VectorizedModelContribution:
    power = variables["b"]
    soc = variables["soc"]
    operating: tuple[cp.Constraint, ...] = ()
    if supports_reactive_power(context.formulation):
        p_pu, q_pu, scale = storage.ac_injections(
            list(units), power, variables["b_q"], dict(context.ext_to_int),
            incidence=_array(prepared, "Cs"),
        )
        operating = tuple(storage.vectorized_ac_operating_constraints(
            list(units), power, variables["b_q"], soc,
            **_storage_limit_options(prepared, context),
            **_capability_options(context),
        ))
    else:
        p_pu, q_pu, scale = storage.dc_injections(
            list(units), power, dict(context.ext_to_int), incidence=_array(prepared, "Cs"),
        )
    constraints = storage.vectorized_coupling_constraints(
        list(units), power, soc, context.delta
    )
    stage_cost_rate = storage.vectorized_storage_cost_rate(list(units), power)
    terminal_cost = storage.terminal_cost_expr(list(units), soc[:, -1])
    horizon_expressions = (
        {} if terminal_cost is None else {"storage_terminal_cost": terminal_cost}
    )
    return VectorizedModelContribution(
        injection=InjectionContribution(p_pu, q_pu, scale),
        operating_constraints=operating,
        stage_cost_rate=stage_cost_rate,
        cost_coordinates=(() if context.formulation != "ac" else
                          (CostCoordinateTerm(stage_cost_rate, (CostCoordinateLeaf(power,
                           cp.Constant(_array(prepared, "storage_aging_weight")[:, np.newaxis]),
                           stage_cost_rate, "cycling"),), 0),)),
        horizon=HorizonContribution(
            constraints=tuple(constraints),
            terminal_cost=terminal_cost,
            expressions=horizon_expressions,
        ),
    )


STORAGE_AC = FormulationAdapter[StorageUnitIdeal](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_storage_variable_specs,
    injections=_storage_injections,
    operating_constraints=_storage_operating_constraints,
    step_cost=_storage_step_cost,
    cost_coordinates=_storage_cost_coordinates,
    horizon=_storage_horizon,
    vectorized_variable_specs=_storage_vectorized_variable_specs,
    vectorized_assembly=_storage_vectorized_assembly,
)
STORAGE_DC = FormulationAdapter[StorageUnitIdeal](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_storage_variable_specs,
    injections=_storage_injections,
    operating_constraints=_storage_operating_constraints,
    step_cost=_storage_step_cost,
    horizon=_storage_horizon,
    vectorized_variable_specs=_storage_vectorized_variable_specs,
    vectorized_assembly=_storage_vectorized_assembly,
)
STORAGE_ADAPTER = ComponentAdapter[StorageUnitIdeal, None](
    name="storage",
    prepare=_storage_prepare,
    metadata=_storage_metadata,
    formulations={
        "ac": STORAGE_AC,
        "socp": STORAGE_AC,
        "lossy_dc": STORAGE_DC,
        "singlenode_dc": STORAGE_DC,
    },
)


def _lossy_storage_prepare(
    units: Sequence[StorageUnitLossy],
    inputs: None,
    context: PreparationContext,
) -> Mapping[str, object]:
    return storage_lossy._prepare_data(
        list(units),
        context.nb,
        dict(context.ext_to_int),
        set(context.ext_bus_ids),
        context.delta,
        horizon_steps=context.horizon_steps,
    )


def _lossy_storage_metadata(
    prepared: Mapping[str, object],
    formulation: Formulation,
) -> Mapping[str, object]:
    return {key: value for key, value in prepared.items() if key != "ls_profile_fields"}


def _lossy_storage_variable_names(formulation: Formulation) -> tuple[str, ...]:
    reactive = ("ls_b_q",) if supports_reactive_power(formulation) else ()
    return ("ls_p_ch", "ls_p_dis", *reactive)


def _lossy_storage_variable_specs(
    units: Sequence[StorageUnitLossy],
    prepared: Mapping[str, object],
    context: StepContext,
) -> tuple[VariableSpec, ...]:
    shape = (cast(int, prepared["n_ls"]),)
    names = (*_lossy_storage_variable_names(context.formulation), "ls_soc")
    return tuple(VariableSpec(name, shape) for name in names)


def _lossy_storage_injections(
    units: Sequence[StorageUnitLossy],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> InjectionContribution:
    return InjectionContribution(*storage_lossy.injections(
        variables["ls_p_ch"], variables["ls_p_dis"], variables.get("ls_b_q"),
        _array(prepared, "Cls"),
    ))


def _lossy_storage_operating_constraints(
    units: Sequence[StorageUnitLossy],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> OperatingSetContribution:
    return OperatingSetContribution(tuple(storage_lossy.operating_constraints(
        list(units), variables["ls_p_ch"], variables["ls_p_dis"],
        variables["ls_soc"], variables.get("ls_b_q"),
        **_storage_limit_options(prepared, context, "ls"),
        **_capability_options(context),
    )))


def _lossy_storage_step_cost(
    units: Sequence[StorageUnitLossy],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> cp.Expression:
    return storage_lossy.throughput_cost_rate(
        list(units), variables["ls_p_ch"], variables["ls_p_dis"]
    )


def _lossy_storage_cost_coordinates(
    prepared: Mapping[str, object], variables: Mapping[str, cp.Variable],
    context: StepContext | VectorizedContext, rate: cp.Expression,
) -> tuple[CostCoordinateTerm, ...]:
    if context.formulation != "ac":
        return ()
    vectorized = isinstance(context, VectorizedContext)
    weights = _array(prepared, "ls_aging_weight")
    price = cp.Constant(weights[:, np.newaxis] if vectorized else weights)
    return (CostCoordinateTerm(rate, tuple(
        CostCoordinateLeaf(variables[name], price, subtotal, "linear_cycling")
        for name, subtotal in zip(("ls_p_ch", "ls_p_dis"), rate.args, strict=True)
    ), 0 if vectorized else None),)


def _lossy_storage_horizon_contribution(
    units: Sequence[StorageUnitLossy],
    constraints: Sequence[cp.Constraint],
    terminal_soc: cp.Expression,
) -> HorizonContribution:
    terminal_cost = storage.terminal_cost_expr(list(units), terminal_soc)
    return HorizonContribution(
        constraints=tuple(constraints),
        terminal_cost=terminal_cost,
        expressions=(
            {} if terminal_cost is None else {"ls_terminal_cost": terminal_cost}
        ),
    )


def _lossy_storage_horizon(
    units: Sequence[StorageUnitLossy],
    prepared: Mapping[str, object],
    variable_history: Mapping[str, Sequence[cp.Variable]],
    context: HorizonContext,
) -> HorizonContribution:
    soc_history = list(variable_history["ls_soc"])
    constraints = storage_lossy.coupling_constraints(
        list(units),
        list(variable_history["ls_p_ch"]),
        list(variable_history["ls_p_dis"]),
        soc_history,
        context.delta,
    )
    return _lossy_storage_horizon_contribution(units, constraints, soc_history[-1])


def _lossy_storage_vectorized_variable_specs(
    units: Sequence[StorageUnitLossy],
    prepared: Mapping[str, object],
    context: VectorizedContext,
) -> tuple[HorizonVariableSpec, ...]:
    n_ls = cast(int, prepared["n_ls"])
    return (
        *(HorizonVariableSpec(name, (n_ls,))
          for name in _lossy_storage_variable_names(context.formulation)),
        HorizonVariableSpec("ls_soc", (n_ls,), temporal_class="boundary",
                            result_view="post_step_boundaries"),
    )


def _lossy_storage_vectorized_assembly(
    units: Sequence[StorageUnitLossy],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: VectorizedContext,
) -> VectorizedModelContribution:
    p_ch, p_dis, soc = variables["ls_p_ch"], variables["ls_p_dis"], variables["ls_soc"]
    b_q = variables.get("ls_b_q")
    constraints = storage_lossy.vectorized_coupling_constraints(
        list(units), p_ch, p_dis, soc, context.delta
    )
    rate = storage_lossy.throughput_cost_rate(list(units), p_ch, p_dis)
    return VectorizedModelContribution(
        injection=InjectionContribution(*storage_lossy.injections(
            p_ch, p_dis, b_q, _array(prepared, "Cls")
        )),
        operating_constraints=tuple(storage_lossy.operating_constraints(
            list(units), p_ch, p_dis, soc[:, 1:], b_q,
            **_storage_limit_options(prepared, context, "ls"),
            **_capability_options(context),
        )),
        stage_cost_rate=rate,
        cost_coordinates=_lossy_storage_cost_coordinates(prepared, variables, context, rate),
        horizon=_lossy_storage_horizon_contribution(units, constraints, soc[:, -1]),
    )


LOSSY_STORAGE_ACTIVE = FormulationAdapter[StorageUnitLossy](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_lossy_storage_variable_specs,
    injections=_lossy_storage_injections,
    operating_constraints=_lossy_storage_operating_constraints,
    step_cost=_lossy_storage_step_cost,
    cost_coordinates=_lossy_storage_cost_coordinates,
    horizon=_lossy_storage_horizon,
    vectorized_variable_specs=_lossy_storage_vectorized_variable_specs,
    vectorized_assembly=_lossy_storage_vectorized_assembly,
)
LOSSY_STORAGE_ADAPTER = ComponentAdapter[StorageUnitLossy, None](
    name="lossy_storage",
    prepare=_lossy_storage_prepare,
    metadata=_lossy_storage_metadata,
    formulations={
        "ac": LOSSY_STORAGE_ACTIVE,
        "socp": LOSSY_STORAGE_ACTIVE,
        "lossy_dc": LOSSY_STORAGE_ACTIVE,
        "singlenode_dc": LOSSY_STORAGE_ACTIVE,
    },
    cost_expression_name="ls_cost",
)


@dataclass(frozen=True)
class HVDCInputs:
    """Normalized per-step HVDC transfer boxes in MW."""

    p_min_mw: np.ndarray
    p_max_mw: np.ndarray
    temporal_class: TemporalClass = "interval"
    vectorized_assembly: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "p_min_mw", np.array(self.p_min_mw, dtype=float, copy=True)
        )
        if self.temporal_class not in {"static", "interval"}:
            raise ValueError("HVDC temporal class must be static or interval")
        object.__setattr__(
            self, "p_max_mw", np.array(self.p_max_mw, dtype=float, copy=True)
        )


def _hvdc_prepare(
    units: Sequence[HVDCLink],
    inputs: HVDCInputs | None,
    context: PreparationContext,
) -> Mapping[str, object]:
    prepared = hvdc._prepare_data(
        list(units),
        context.nb,
        dict(context.ext_to_int),
        set(context.ext_bus_ids),
    )
    if inputs is None:
        p_min, p_max = hvdc._hvdc_static_box(list(units))
        temporal_class: TemporalClass = "static"
    else:
        p_min = inputs.p_min_mw
        p_max = inputs.p_max_mw
        temporal_class = inputs.temporal_class
    p_min_source = p_min
    p_max_source = p_max
    expected_shape = (
        (len(units),)
        if temporal_class == "static"
        else (context.horizon_steps, len(units))
    )
    if p_min_source.shape != expected_shape or p_max_source.shape != expected_shape:
        raise ValueError(
            "HVDC bounds must both have shape "
            f"{expected_shape}, got {p_min_source.shape} and {p_max_source.shape}"
        )
    p_min = _time_major_values(
        p_min_source,
        temporal_class,
        horizon_steps=context.horizon_steps,
        device_count=len(units),
        label="HVDC lower bounds",
    )
    p_max = _time_major_values(
        p_max_source,
        temporal_class,
        horizon_steps=context.horizon_steps,
        device_count=len(units),
        label="HVDC upper bounds",
    )
    if not np.all(np.isfinite(p_min)) or not np.all(np.isfinite(p_max)):
        raise ValueError("HVDC bounds must contain only finite values")
    if np.any(p_min > p_max):
        raise ValueError("HVDC bounds must satisfy p_min_mw <= p_max_mw")
    prepared["hvdc_p_min_source_mw"] = p_min_source
    prepared["hvdc_p_max_source_mw"] = p_max_source
    prepared["hvdc_temporal_class"] = temporal_class
    prepared["hvdc_vectorized_assembly"] = (
        False if inputs is None else inputs.vectorized_assembly
    )
    prepared["hvdc_p_min_mw"] = p_min
    prepared["hvdc_p_max_mw"] = p_max
    return prepared


def _hvdc_metadata(
    prepared: Mapping[str, object],
    formulation: Formulation,
) -> Mapping[str, object]:
    metadata = dict(hvdc._build_metadata(dict(prepared)))
    if cast(bool, prepared["hvdc_vectorized_assembly"]):
        metadata["hvdc_temporal_class"] = prepared["hvdc_temporal_class"]
        metadata["hvdc_p_min_source_mw"] = prepared["hvdc_p_min_source_mw"]
        metadata["hvdc_p_max_source_mw"] = prepared["hvdc_p_max_source_mw"]
    return metadata


def _hvdc_variable_specs(
    units: Sequence[HVDCLink],
    prepared: Mapping[str, object],
    context: StepContext,
) -> tuple[VariableSpec, ...]:
    shape = (cast(int, prepared["n_hvdc"]),)
    return (
        VariableSpec("p_hvdc_in", shape),
        VariableSpec("p_hvdc_out", shape),
    )


def _hvdc_injections(
    units: Sequence[HVDCLink],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> InjectionContribution:
    injection_method = (
        hvdc.ac_injections if supports_reactive_power(context.formulation) else hvdc.dc_injections
    )
    p_pu, q_pu, inv_base_mva = injection_method(
        list(units),
        variables["p_hvdc_in"],
        variables["p_hvdc_out"],
        dict(context.ext_to_int),
        incidence=(
            _array(prepared, "Ch_from"),
            _array(prepared, "Ch_to"),
        ),
    )
    return InjectionContribution(p_pu, q_pu, inv_base_mva)


def _hvdc_operating_constraints(
    units: Sequence[HVDCLink],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> OperatingSetContribution:
    constraint_method = (
        hvdc.ac_operating_constraints
        if supports_reactive_power(context.formulation)
        else hvdc.dc_operating_constraints
    )
    constraints = constraint_method(
        list(units),
        variables["p_hvdc_in"],
        variables["p_hvdc_out"],
        _array(prepared, "hvdc_p_min_mw")[context.step],
        _array(prepared, "hvdc_p_max_mw")[context.step],
        context.step,
    )
    return OperatingSetContribution(tuple(constraints))


def _hvdc_step_cost(
    units: Sequence[HVDCLink],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: StepContext,
) -> cp.Expression:
    return hvdc.hvdc_cost_expr(list(units), variables["p_hvdc_in"])


def _hvdc_horizon(
    units: Sequence[HVDCLink],
    prepared: Mapping[str, object],
    variable_history: Mapping[str, Sequence[cp.Variable]],
    context: HorizonContext,
) -> HorizonContribution:
    constraints = hvdc.coupling_constraints(
        list(units),
        list(variable_history["p_hvdc_in"]),
        list(variable_history["p_hvdc_out"]),
        context.delta,
    )
    return HorizonContribution(constraints=tuple(constraints))


def _hvdc_vectorized_variable_specs(
    units: Sequence[HVDCLink],
    prepared: Mapping[str, object],
    context: VectorizedContext,
) -> tuple[HorizonVariableSpec, ...]:
    count = cast(int, prepared["n_hvdc"])
    if supports_reactive_power(context.formulation):
        _require_explicit_bounds(context, VariableBoxFamily.HVDC_INPUT_POWER)
        return (HorizonVariableSpec("p_hvdc_in", (count,)),
                HorizonVariableSpec("p_hvdc_out", (count,)))
    temporal_class = cast(TemporalClass, prepared["hvdc_temporal_class"])
    lower = (
        _array(prepared, "hvdc_p_min_source_mw")
        if temporal_class == "static"
        else _array(prepared, "hvdc_p_min_mw")
    )
    upper = (
        _array(prepared, "hvdc_p_max_source_mw")
        if temporal_class == "static"
        else _array(prepared, "hvdc_p_max_mw")
    )
    attributes = _leaf_bounds(
        lower,
        upper,
        native_shape=(count,),
        context=context,
        family=VariableBoxFamily.HVDC_INPUT_POWER,
        lower_temporal_class=temporal_class,
        upper_temporal_class=temporal_class,
    )
    return (
        HorizonVariableSpec("p_hvdc_in", (count,), attributes=attributes),
        HorizonVariableSpec("p_hvdc_out", (count,)),
    )


def _hvdc_vectorized_coefficients(
    units: Sequence[HVDCLink],
    prepared: Mapping[str, object],
) -> np.ndarray:
    """Select owner-defined loss branches before any static broadcast."""
    temporal_class = cast(TemporalClass, prepared["hvdc_temporal_class"])
    if temporal_class == "static":
        coefficients = hvdc.loss_branch_coefficients(
            list(units),
            _array(prepared, "hvdc_p_min_source_mw"),
            _array(prepared, "hvdc_p_max_source_mw"),
        )
        return coefficients[:, np.newaxis]
    return hvdc.loss_branch_coefficients(
        list(units),
        _array(prepared, "hvdc_p_min_mw").T,
        _array(prepared, "hvdc_p_max_mw").T,
    )


def _hvdc_vectorized_assembly(
    units: Sequence[HVDCLink],
    prepared: Mapping[str, object],
    variables: Mapping[str, cp.Variable],
    context: VectorizedContext,
) -> VectorizedModelContribution:
    p_in = variables["p_hvdc_in"]
    p_out = variables["p_hvdc_out"]
    p_pu, q_pu, scale = hvdc.dc_injections(
        list(units),
        p_in,
        p_out,
        dict(context.ext_to_int),
        incidence=(
            _array(prepared, "Ch_from"),
            _array(prepared, "Ch_to"),
        ),
    )
    coefficients = _hvdc_vectorized_coefficients(units, prepared)
    cost_rate = hvdc.hvdc_cost_expr(list(units), p_in)
    bounds = () if not supports_reactive_power(context.formulation) else (
        p_in >= _array(prepared, "hvdc_p_min_mw").T,
        p_in <= _array(prepared, "hvdc_p_max_mw").T,
    )
    return VectorizedModelContribution(
        injection=InjectionContribution(p_pu, q_pu, scale),
        operating_constraints=(p_out == cp.multiply(coefficients, p_in), *bounds),
        stage_cost_rate=cost_rate,
    )


HVDC_AC = FormulationAdapter[HVDCLink](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_hvdc_variable_specs,
    injections=_hvdc_injections,
    operating_constraints=_hvdc_operating_constraints,
    step_cost=_hvdc_step_cost,
    horizon=_hvdc_horizon,
    vectorized_variable_specs=_hvdc_vectorized_variable_specs,
    vectorized_assembly=_hvdc_vectorized_assembly,
)
HVDC_DC = FormulationAdapter[HVDCLink](
    capability=FormulationCapability.ACTIVE,
    variable_specs=_hvdc_variable_specs,
    injections=_hvdc_injections,
    operating_constraints=_hvdc_operating_constraints,
    step_cost=_hvdc_step_cost,
    horizon=_hvdc_horizon,
    vectorized_variable_specs=_hvdc_vectorized_variable_specs,
    vectorized_assembly=_hvdc_vectorized_assembly,
)
HVDC_NULL = FormulationAdapter[HVDCLink](
    capability=FormulationCapability.NULL,
)
HVDC_ADAPTER = ComponentAdapter[HVDCLink, HVDCInputs | None](
    name="hvdc",
    prepare=_hvdc_prepare,
    metadata=_hvdc_metadata,
    formulations={
        "ac": HVDC_AC,
        "socp": HVDC_AC,
        "lossy_dc": HVDC_DC,
        "singlenode_dc": HVDC_NULL,
    },
)


def component_requests(
    formulation: Formulation,
    *,
    generators: Sequence[DispatchableGenerator],
    load_units: Sequence[Load] = (),
    load_inputs: LoadInputs | None = None,
    load_participates_when_empty: bool = False,
    storage_units: Sequence[StorageUnitIdeal] = (),
    lossy_storage_units: Sequence[StorageUnitLossy] = (),
    nondispatchable_units: Sequence[NondispatchableUnit] = (),
    nondispatchable_inputs: NondispatchableInputs | None = None,
    hvdc_links: Sequence[HVDCLink] = (),
    hvdc_inputs: HVDCInputs | None = None,
) -> tuple[ComponentRequest, ...]:
    """Return the common ordered registry for one formulation build."""
    hvdc_capability = (
        FormulationCapability.NULL
        if formulation == "singlenode_dc"
        else FormulationCapability.ACTIVE
    )
    return (
        ComponentRequest(
            GENERATOR_ADAPTER,
            tuple(generators),
            inputs=formulation == "ac",
            required_capability=FormulationCapability.ACTIVE,
        ),
        ComponentRequest(
            LOAD_ADAPTER,
            tuple(load_units),
            load_inputs,
            required_capability=FormulationCapability.ACTIVE,
            participates_when_empty=load_participates_when_empty,
        ),
        ComponentRequest(
            STORAGE_ADAPTER,
            tuple(storage_units),
            required_capability=FormulationCapability.ACTIVE,
        ),
        ComponentRequest(
            LOSSY_STORAGE_ADAPTER,
            tuple(lossy_storage_units),
            required_capability=FormulationCapability.ACTIVE,
        ),
        ComponentRequest(
            NONDISPATCHABLE_ADAPTER,
            tuple(nondispatchable_units),
            nondispatchable_inputs,
            required_capability=FormulationCapability.ACTIVE,
        ),
        ComponentRequest(
            HVDC_ADAPTER,
            tuple(hvdc_links),
            hvdc_inputs,
            required_capability=hvdc_capability,
        ),
    )
