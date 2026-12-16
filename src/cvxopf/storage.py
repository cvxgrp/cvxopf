"""Battery injections, inverter limits, energy dynamics, cycling costs and loss reporting."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import cvxpy as cp


# ---------------------------------------------------------------------------
# Storage unit dataclass
# ---------------------------------------------------------------------------

@dataclass
class Storage:
    """
    Parameters for one energy storage device passed through `storage=`.

    The operating set is a circle in real-reactive power space (AC) or
    a symmetric real power bound (DC). Unit efficiencies and zero
    self-discharge use the ideal signed-power model. A conversion or
    self-discharge loss selects separate charge and discharge powers.

    The time step duration delta is a property of the problem's time
    discretisation, not of the storage device. Pass it via the delta=
    parameter of build_opf / build_opf_multistep (default 1.0 hours).

    Attributes
    ----------
    bus : int
        Bus ID in external (MATPOWER) numbering. Remapped to internal
        0-based index during problem construction via ext_to_int.
    apparent_power_rating : float
        Apparent power rating S_max (MVA). Defines the operating set:
          AC: b_t^2 + b_q_t^2 <= S_max^2  (circle in P-Q plane)
          DC: |b_t| <= S_max               (real power bound only,
              UserWarning emitted)
        Must be > 0.
    capacity : float
        Energy capacity Q (MWh). Must be > 0.
    initial_soc : float
        Initial state of charge q_start (MWh). Must satisfy
        0 <= initial_soc <= capacity.
    charge_efficiency, discharge_efficiency : float, optional
        Fraction of charging power stored and fraction of withdrawn power
        delivered to the grid, respectively. Each is in (0, 1] and defaults to 1.
    self_discharge_per_month : float, optional
        Fraction of stored energy lost per 730-hour month, in [0, 1).
        Defaults to zero.
    aging_weight : float
        Weight lambda on the L1 battery cycling penalty in the objective:
            delta * lambda * sum_t |b_t|
        Penalises real power cycling to extend battery lifetime.
        Reactive power is not penalised.
        Units are objective units/MWh of one-way throughput.
        Default 1e-2. Ideal storage permits zero. Lossy storage requires a
        positive weight on the sum of charging and discharging powers.
        Reference: Nnorom et al., "Aging-Aware Battery Control via Convex
        Optimization," Optimization and Engineering, 27:1303-1326, 2026.
    terminal_soc : float | None
        Optional terminal state-of-charge target in MWh. Required when either
        ``terminal_constraint`` or ``terminal_cost`` is configured; otherwise
        must be None. Must lie in [0, capacity].
    terminal_constraint : {None, "equality", "shortfall"}
        Optional hard terminal policy. ``"equality"`` enforces
        ``soc[-1] == terminal_soc``. ``"shortfall"`` enforces zero terminal
        shortfall, equivalently ``soc[-1] >= terminal_soc``.
    terminal_cost : {None, "linear", "quadratic", "shortfall_linear",
        "shortfall_quadratic"}
        Optional soft terminal policy. Linear and quadratic modes penalize
        two-sided deviation from ``terminal_soc``. Shortfall modes penalize
        only ``cp.neg(soc[-1] - terminal_soc)``. Mutually exclusive with
        ``terminal_constraint``.
    terminal_weight : float | None
        Positive terminal-cost weight. Required exactly when
        ``terminal_cost`` is configured. Linear weights have objective
        units/MWh; quadratic weights have objective units/MWh^2.
    device_id : str | None
        Optional stable device identity. Explicit nonempty IDs are suitable
        for alignment across independently built problems. When omitted, the
        builder publishes a collision-safe positional label such as
        ``"storage_0"``; that label is local to the build and is not a claim
        of stable cross-build identity.
    """
    bus:                   int
    apparent_power_rating: float
    capacity:              float
    initial_soc:           float
    charge_efficiency:     float = field(default=1.0, kw_only=True)
    discharge_efficiency:  float = field(default=1.0, kw_only=True)
    self_discharge_per_month: float = field(default=0.0, kw_only=True)
    aging_weight:          float = 1e-2
    terminal_soc:          float | None = None
    terminal_constraint:   str | None = None
    terminal_cost:         str | None = None
    terminal_weight:       float | None = None
    device_id:             str | None = None

    @property
    def has_losses(self) -> bool:
        """Whether this device needs the split charge/discharge model."""
        return (self.charge_efficiency != 1.0 or self.discharge_efficiency != 1.0
                or self.self_discharge_per_month != 0.0)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _validate_device_ids(storage_units) -> None:
    """Require unique, nonempty explicit identifiers in a storage fleet."""
    explicit_ids: set[str] = set()
    for i, unit in enumerate(storage_units):
        if unit.device_id is None:
            continue
        if not isinstance(unit.device_id, str) or not unit.device_id.strip():
            raise ValueError(f"Storage unit {i}: device_id must be a nonempty string when supplied")
        if unit.device_id in explicit_ids:
            raise ValueError(f"Storage unit {i}: duplicate device_id {unit.device_id!r}")
        explicit_ids.add(unit.device_id)


def _validate_storage(
    storage_units: list,
    ext_bus_ids: set,
) -> None:
    """
    Validate the physical parameters shared by all storage devices.

    Parameters
    ----------
    storage_units : list[Storage]
    ext_bus_ids : set of int
        Set of valid external bus IDs from the case bus table.

    Raises
    ------
    ValueError
        If any unit fails validation.

    Checks:
    - apparent_power_rating > 0
    - capacity > 0
    - 0 <= initial_soc <= capacity
    - aging_weight >= 0
    - terminal policy fields form one valid hard or soft configuration
    - bus ID present in ext_bus_ids
    """
    if storage_units is None or len(storage_units) == 0:
        return
    
    _validate_device_ids(storage_units)
    for i, unit in enumerate(storage_units):
        numeric_fields = {
            "apparent_power_rating": unit.apparent_power_rating,
            "capacity": unit.capacity,
            "initial_soc": unit.initial_soc,
            "aging_weight": unit.aging_weight,
        }
        for name, value in numeric_fields.items():
            if not np.isfinite(value):
                raise ValueError(
                    f"Storage unit {i}: {name} must be finite, got {value}"
                )
        # Check apparent_power_rating
        if unit.apparent_power_rating <= 0:
            raise ValueError(
                f"Storage unit {i}: apparent_power_rating must be > 0, "
                f"got {unit.apparent_power_rating}"
            )
        # Check capacity
        if unit.capacity <= 0:
            raise ValueError(
                f"Storage unit {i}: capacity must be > 0, got {unit.capacity}"
            )
        
        # Check initial_soc bounds
        if unit.initial_soc < 0:
            raise ValueError(
                f"Storage unit {i}: initial_soc must be >= 0, got {unit.initial_soc}"
            )
        if unit.initial_soc > unit.capacity:
            raise ValueError(
                f"Storage unit {i}: initial_soc must be <= capacity, "
                f"got {unit.initial_soc} > {unit.capacity}"
            )
        
        # Check aging_weight
        if unit.aging_weight < 0:
            raise ValueError(
                f"Storage unit {i}: aging_weight must be >= 0, got {unit.aging_weight}"
            )

        for name in ("charge_efficiency", "discharge_efficiency"):
            if not 0 < getattr(unit, name) <= 1:
                raise ValueError(f"Storage unit {i}: {name} must be in (0, 1]")
        if not 0 <= unit.self_discharge_per_month < 1:
            raise ValueError(f"Storage unit {i}: self_discharge_per_month must be in [0, 1)")
        if unit.has_losses and unit.aging_weight <= 0:
            raise ValueError(f"Storage unit {i}: aging_weight must be > 0 for lossy storage")

        valid_constraints = {None, "equality", "shortfall"}
        valid_costs = {
            None,
            "linear",
            "quadratic",
            "shortfall_linear",
            "shortfall_quadratic",
        }
        if unit.terminal_constraint not in valid_constraints:
            raise ValueError(
                f"Storage unit {i}: terminal_constraint must be one of "
                f"{sorted(value for value in valid_constraints if value is not None)} "
                f"or None, got {unit.terminal_constraint!r}"
            )
        if unit.terminal_cost not in valid_costs:
            raise ValueError(
                f"Storage unit {i}: terminal_cost must be one of "
                f"{sorted(value for value in valid_costs if value is not None)} "
                f"or None, got {unit.terminal_cost!r}"
            )
        if (
            unit.terminal_constraint is not None
            and unit.terminal_cost is not None
        ):
            raise ValueError(
                f"Storage unit {i}: terminal_constraint and terminal_cost "
                "are alternatives and cannot both be configured"
            )

        terminal_active = (
            unit.terminal_constraint is not None
            or unit.terminal_cost is not None
        )
        if terminal_active:
            if unit.terminal_soc is None or not np.isfinite(unit.terminal_soc):
                raise ValueError(
                    f"Storage unit {i}: terminal_soc must be finite when a "
                    "terminal policy is configured"
                )
            if not 0 <= unit.terminal_soc <= unit.capacity:
                raise ValueError(
                    f"Storage unit {i}: terminal_soc must satisfy "
                    f"0 <= terminal_soc <= capacity, got {unit.terminal_soc}"
                )
        elif unit.terminal_soc is not None:
            raise ValueError(
                f"Storage unit {i}: terminal_soc requires "
                "terminal_constraint or terminal_cost"
            )

        if unit.terminal_cost is not None:
            if (
                unit.terminal_weight is None
                or not np.isfinite(unit.terminal_weight)
                or unit.terminal_weight <= 0
            ):
                raise ValueError(
                    f"Storage unit {i}: terminal_weight must be finite and > 0 "
                    "when terminal_cost is configured"
                )
        elif unit.terminal_weight is not None:
            raise ValueError(
                f"Storage unit {i}: terminal_weight requires terminal_cost"
            )
        
        # Check bus ID
        if unit.bus not in ext_bus_ids:
            raise ValueError(
                f"Storage unit {i}: bus {unit.bus} not found in case bus table. "
                f"Valid bus IDs: {sorted(ext_bus_ids)}"
            )


def _storage_device_identity(
    storage_units: list[Storage],
) -> tuple[np.ndarray, np.ndarray]:
    """Resolve aligned IDs and mark which identities were supplied explicitly.

    Generated labels are deterministic only for the current ordered fleet.
    They are collision-safe convenience labels, not stable device identity.
    """
    reserved = {
        unit.device_id
        for unit in storage_units
        if unit.device_id is not None
    }
    used = set(reserved)
    resolved: list[str] = []
    explicit: list[bool] = []
    for index, unit in enumerate(storage_units):
        if unit.device_id is not None:
            resolved.append(unit.device_id)
            explicit.append(True)
            continue

        base = f"storage_{index}"
        candidate = base
        suffix = 1
        while candidate in used:
            candidate = f"{base}_legacy_{suffix}"
            suffix += 1
        used.add(candidate)
        resolved.append(candidate)
        explicit.append(False)

    return (
        np.asarray(resolved, dtype=object),
        np.asarray(explicit, dtype=bool),
    )


# ---------------------------------------------------------------------------
# Incidence matrix construction
# ---------------------------------------------------------------------------

def _make_storage_incidence_matrix(
    storage_units: list,
    nb: int,
    ext_to_int: dict | None,
) -> np.ndarray:
    """
    Build the (nb, ns) storage-to-bus incidence matrix Cs.

    Cs[i, s] = 1.0 if storage unit s is connected to internal bus i.

    Bus IDs in storage_units are in external (MATPOWER) numbering and
    are remapped via ext_to_int. If ext_to_int is None, bus IDs are
    assumed to be 0-based consecutive.

    Parameters
    ----------
    storage_units : list[Storage]
    nb : int
        Number of buses (internal).
    ext_to_int : dict | None

    Returns
    -------
    Cs : np.ndarray, shape (nb, ns)
    """
    if storage_units is None or len(storage_units) == 0:
        return np.empty((nb, 0))  # (nb, 0) matrix for zero storage units
    
    ns = len(storage_units)
    Cs = np.zeros((nb, ns))
    
    for s, unit in enumerate(storage_units):
        if ext_to_int is not None:
            internal_bus = ext_to_int[unit.bus]
        else:
            internal_bus = unit.bus
        Cs[internal_bus, s] = 1.0
    
    return Cs


def _values(storage_units, field, dtype=float):
    return np.asarray([getattr(unit, field) for unit in storage_units], dtype=dtype)


def _storage_static_data(storage_units: list) -> dict:
    """Fleet-order parameter vectors. Unset numeric terminal targets become NaN."""
    numeric = ("apparent_power_rating", "capacity", "initial_soc", "aging_weight",
               "terminal_soc", "terminal_weight")
    return {
        **{f"storage_{name}": _values(storage_units, name) for name in numeric},
        "storage_terminal_constraint": _values(storage_units, "terminal_constraint", object),
        "storage_terminal_cost": _values(storage_units, "terminal_cost", object),
    }


HOURS_PER_MONTH = 730.0


def _loss_parameters(storage_units, delta):
    """Prepare device coefficients once, only for fleets with physical losses."""
    indices = [i for i, unit in enumerate(storage_units) if unit.has_losses]
    if not indices:
        return {}
    fields = {
        f"storage_{name}": _values(storage_units, name)
        for name in ("charge_efficiency", "discharge_efficiency", "self_discharge_per_month")
    }
    return {
        **fields,
        "storage_loss_indices": np.asarray(indices),
        "storage_ideal_indices": np.flatnonzero([not u.has_losses for u in storage_units]),
        "storage_retention": (1 - fields["storage_self_discharge_per_month"]) ** (delta / HOURS_PER_MONTH),
    }


def _prepare_data(
    storage_units: list,
    nb: int,
    ext_to_int: dict,
    ext_bus_ids: set,
    delta: float = 1.0,
) -> dict:
    """Validate and prepare formulation-independent storage data."""
    _validate_storage(storage_units, ext_bus_ids)
    device_ids, device_id_is_explicit = _storage_device_identity(
        storage_units
    )
    return {
        "ns": len(storage_units),
        "Cs": _make_storage_incidence_matrix(
            storage_units, nb, ext_to_int
        ),
        "storage_bus": np.array(
            [ext_to_int[unit.bus] for unit in storage_units], dtype=int
        ),
        "storage_device_ids": device_ids,
        "storage_device_id_is_explicit": device_id_is_explicit,
        "storage_delta": delta,
        **_storage_static_data(storage_units),
        **_loss_parameters(storage_units, delta),
    }


def ac_injections(
    storage_units: list,
    b: cp.Expression,
    b_q: cp.Variable,
    ext_to_int: dict,
    *,
    nb: int | None = None,
    incidence: np.ndarray | None = None,
) -> tuple:
    """Return coordinated real/reactive storage injections for an AC network."""
    if nb is None:
        nb = len(ext_to_int)
    Cs = (
        _make_storage_incidence_matrix(storage_units, nb, ext_to_int)
        if incidence is None
        else incidence
    )
    inv_baseMVA = cp.Parameter(nonneg=True, name="storage_inv_baseMVA")
    return (
        cp.multiply(inv_baseMVA, Cs @ b),
        cp.multiply(inv_baseMVA, Cs @ b_q),
        inv_baseMVA,
    )


def dc_injections(
    storage_units: list,
    b: cp.Expression,
    ext_to_int: dict,
    *,
    nb: int | None = None,
    incidence: np.ndarray | None = None,
) -> tuple:
    """Return real storage injection and no reactive channel for a DC network."""
    if nb is None:
        nb = len(ext_to_int)
    Cs = (
        _make_storage_incidence_matrix(storage_units, nb, ext_to_int)
        if incidence is None
        else incidence
    )
    inv_baseMVA = cp.Parameter(nonneg=True, name="storage_inv_baseMVA")
    return cp.multiply(inv_baseMVA, Cs @ b), None, inv_baseMVA


def ac_operating_constraints(
    storage_units: list,
    b: cp.Expression,
    b_q: cp.Variable,
    soc: cp.Variable,
    *,
    normalize_limits: bool = False,
    use_soc: bool = False,
) -> list:
    """AC inverter circle and per-step state-of-charge bounds."""
    rating = _values(storage_units, "apparent_power_rating")
    capacity = _values(storage_units, "capacity")
    if normalize_limits:
        constraints = _normalized_capability_constraints(
            b, b_q, rating, use_soc
        )
    elif use_soc:
        constraints = [_inverter_cone(b, b_q, rating)]
    else:
        constraints = [
            cp.sum_squares(cp.vstack([b[s], b_q[s]]))
            <= rating[s] ** 2
            for s in range(len(storage_units))
        ]
    constraints += [
        soc >= 0.0,
        soc <= capacity,
    ]
    return constraints


def vectorized_ac_operating_constraints(
    storage_units, b, b_q, soc, *, normalize_limits: bool = False,
    use_soc: bool = False,
) -> list:
    """Time-last inverter circles and post-step energy bounds."""
    rating = _values(storage_units, "apparent_power_rating")
    capacity = _values(storage_units, "capacity")
    if normalize_limits:
        capability = _normalized_capability_constraints(
            b, b_q, rating[:, None], use_soc
        )
    elif use_soc:
        capability = [_inverter_cone(b, b_q, rating[:, None])]
    else:
        capability = [cp.square(b) + cp.square(b_q)
                      <= rating[:, None] ** 2]
    return capability + [
        soc[:, 1:] >= 0,
        soc[:, 1:] <= capacity[:, None],
    ]


def _inverter_cone(
    b: cp.Expression, b_q: cp.Expression, rating: float | np.ndarray,
) -> cp.SOC:
    """One cone per inverter and interval, with net power in the two channels."""
    channels = cp.vstack([cp.vec(b, order="F"), cp.vec(b_q, order="F")])
    radii = np.broadcast_to(rating, b.shape).reshape(-1, order="F")
    return cp.SOC(radii, channels, axis=0)


def _normalized_capability_constraints(
    b: cp.Expression, b_q: cp.Expression, rating: np.ndarray, use_soc: bool,
) -> list[cp.Constraint]:
    """Represent the existing disk in rating-normalized, dimensionless power."""
    p_unit, q_unit = cp.multiply(1 / rating, b), cp.multiply(1 / rating, b_q)
    if use_soc:
        return [_inverter_cone(p_unit, q_unit, 1.)]
    return [cp.square(p_unit) + cp.square(q_unit) <= 1]


def dc_operating_constraints(
    storage_units: list,
    b: cp.Expression,
    soc: cp.Variable,
) -> list:
    """DC real-power box and per-step state-of-charge bounds."""
    rating = _values(storage_units, "apparent_power_rating")
    capacity = _values(storage_units, "capacity")
    return [
        b >= -rating,
        b <= rating,
        soc >= 0.0,
        soc <= capacity,
    ]


def _terminal_soc_constraints(
    storage_units: list,
    terminal_soc: cp.Variable,
) -> list:
    """Hard terminal boundary conditions for the configured storage units."""
    constraints = []
    for s, unit in enumerate(storage_units):
        if unit.terminal_constraint == "equality":
            constraints.append(terminal_soc[s] == unit.terminal_soc)
        elif unit.terminal_constraint == "shortfall":
            constraints.append(terminal_soc[s] >= unit.terminal_soc)
    return constraints


def stored_energy_change(charge, discharge, eta_ch, eta_dis, delta):
    """Stored energy gained during charging minus energy withdrawn during discharge."""
    return delta * (cp.multiply(eta_ch, charge) - cp.multiply(1 / eta_dis, discharge))


def _soc_transition(previous, following, power, delta, data, charge=None, discharge=None):
    """Energy balance for one interval or a time-last horizon."""
    if charge is None:
        return [following == previous - delta * power]
    lossy = data["storage_loss_indices"]
    ideal = data["storage_ideal_indices"]
    retention, eta_ch, eta_dis = (
        data[key][lossy] for key in
        ("storage_retention", "storage_charge_efficiency", "storage_discharge_efficiency")
    )
    if charge.ndim == 2:
        retention, eta_ch, eta_dis = retention[:, None], eta_ch[:, None], eta_dis[:, None]
    constraints = [
        following[lossy] == cp.multiply(retention, previous[lossy])
        + stored_energy_change(charge, discharge, eta_ch, eta_dis, delta)
    ]
    if ideal.size:
        constraints.append(following[ideal] == previous[ideal] - delta * power)
    return constraints


def net_power(variables, data):
    """Grid injections in fleet order, using only each device's native power variables."""
    if "p_ch" not in variables:
        return variables["b"]
    split_net = variables["p_dis"] - variables["p_ch"]
    if "b" not in variables:
        return split_net
    stack = cp.hstack if split_net.ndim == 1 else cp.vstack
    return stack([variables["b"], split_net])[data["storage_power_order"]]


def coupling_constraints(storage_units, b_list, soc_list, delta, *, data=None,
                         p_ch=None, p_dis=None):
    """Stepwise state of charge, including the first transition and terminal target."""
    if data is None and p_ch is not None:
        data = _loss_parameters(storage_units, delta)
    previous = _values(storage_units, "initial_soc")
    constraints = []
    for t, soc in enumerate(soc_list):
        constraints.extend(_soc_transition(
            previous, soc, None if b_list is None else b_list[t], delta, data,
            None if p_ch is None else p_ch[t], None if p_dis is None else p_dis[t],
        ))
        previous = soc
    return constraints + _terminal_soc_constraints(storage_units, soc_list[-1])


def vectorized_coupling_constraints(storage_units, power, soc, delta, *, data=None,
                                    p_ch=None, p_dis=None):
    """Time-last energy balances between consecutive state-of-charge boundaries."""
    if data is None and p_ch is not None:
        data = _loss_parameters(storage_units, delta)
    return [
        soc[:, 0] == _values(storage_units, "initial_soc"),
        *_soc_transition(soc[:, :-1], soc[:, 1:], power, delta, data, p_ch, p_dis),
        *_terminal_soc_constraints(storage_units, soc[:, -1]),
    ]


def _signed_cost_rate(weights, power):
    active = weights > 0
    if not active.any():
        # Keep the dependency for unsolved costs without adding an absolute-value epigraph.
        return 0.0 * cp.sum(power, axis=0)
    prices = weights[active] if power.ndim == 1 else weights[active, None]
    return cp.sum(cp.multiply(prices, cp.abs(power[active])), axis=0)


def storage_cost_expr(storage_units, power):
    """Signed-power cycling cost for ideal storage, per step or time-last."""
    return _signed_cost_rate(_values(storage_units, "aging_weight"), power)


def _cycling_prices(data):
    """Per-device prices on the physical leaves used by the cycling cost."""
    weights = data["storage_aging_weight"]
    if "storage_loss_indices" not in data:
        return {"b": weights}
    indices = data["storage_loss_indices"]
    ideal = data["storage_ideal_indices"]
    prices = {"b": weights[ideal]} if ideal.size else {}
    throughput = weights[indices]
    return {**prices, "p_ch": throughput, "p_dis": throughput}


def cycling_cost_rate(prices, variables):
    """Sum the signed-power cost for ideal units and throughput cost for lossy units."""
    terms = []
    for name, weights in prices.items():
        power = variables[name]
        if name == "b":
            terms.append(_signed_cost_rate(weights, power))
        else:
            price = weights if power.ndim == 1 else weights[:, None]
            terms.append(cp.sum(cp.multiply(price, power), axis=0))
    return sum(terms[1:], start=terms[0])


def terminal_cost_expr(
    storage_units: list,
    terminal_soc: cp.Variable,
) -> cp.Expression | None:
    """Collection-level soft terminal cost, or None when no cost is active."""
    terms = []
    for s, unit in enumerate(storage_units):
        if unit.terminal_cost is None:
            continue
        deviation = terminal_soc[s] - unit.terminal_soc
        if unit.terminal_cost == "linear":
            penalty = cp.abs(deviation)
        elif unit.terminal_cost == "quadratic":
            penalty = cp.square(deviation)
        elif unit.terminal_cost == "shortfall_linear":
            penalty = cp.neg(deviation)
        else:
            penalty = cp.square(cp.neg(deviation))
        terms.append(unit.terminal_weight * penalty)
    return cp.sum(terms) if terms else None


def _terminal_deviation_values(
    targets: np.ndarray,
    terminal_soc: np.ndarray,
) -> np.ndarray:
    """Return signed terminal deviations, with NaN for inactive policies."""
    targets = np.asarray(targets, dtype=float)
    terminal_soc = np.asarray(terminal_soc, dtype=float)
    return np.where(
        np.isfinite(targets),
        terminal_soc - targets,
        np.nan,
    )


def _conversion_loss_values(
    p_ch: np.ndarray,
    p_dis: np.ndarray,
    charge_efficiency: np.ndarray,
    discharge_efficiency: np.ndarray,
    delta: float,
) -> np.ndarray:
    """Charge/discharge conversion loss per interval (MWh)."""
    return delta * (
        (1.0 - charge_efficiency) * p_ch
        + (1.0 / discharge_efficiency - 1.0) * p_dis
    )


def _self_discharge_values(
    initial_soc: np.ndarray,
    soc: np.ndarray,
    retention: np.ndarray,
) -> np.ndarray:
    """Self-discharge per interval (MWh) from start-of-interval energy.

    ``soc`` holds post-step values: (ns,) single-step or (T, ns) multistep.
    """
    soc = np.asarray(soc, dtype=float)
    start = (
        initial_soc
        if soc.ndim == 1
        else np.vstack([initial_soc[np.newaxis, :], soc[:-1]])
    )
    return (1.0 - retention) * start


# ---------------------------------------------------------------------------
# Simultaneous-operation check
# ---------------------------------------------------------------------------

# Engineering tolerance for material simultaneous operation (plan Section 5).
SPLIT_TOLERANCE_MW = 1e-3


class SimultaneousOperationError(RuntimeError):
    """Lossy storage charges and discharges simultaneously above tolerance.

    The complete extracted results are attached as ``results`` so the
    solution remains available for inspection.
    """

    def __init__(self, message: str, results: dict):
        super().__init__(message)
        self.results = results


def _check_simultaneous_operation(results: dict) -> None:
    """Raise if any unit's min(p_ch, p_dis) exceeds SPLIT_TOLERANCE_MW."""
    if results.get("storage_split") is None:
        return
    split = np.asarray(results["storage_split"], dtype=float)
    material = split > SPLIT_TOLERANCE_MW
    if not np.any(material):
        return
    index = np.unravel_index(np.argmax(split), split.shape)
    unit = str(results["storage_device_ids"][index[-1]])
    where = f"interval {index[0]}" if split.ndim == 2 else "the single step"
    raise SimultaneousOperationError(
        f"lossy storage charges and discharges simultaneously in "
        f"{int(np.sum(material))} unit-interval(s); the largest is unit "
        f"{unit!r} at {where}, min(p_ch, p_dis) = {split[index]:.6g} MW > "
        f"{SPLIT_TOLERANCE_MW:g} MW. Throughput regularization excludes this "
        "only under the assumptions of plans/milestone-18-lossy-storage.md, "
        "Section 4 (for example, curtailment headroom for surplus energy). "
        "The extracted results are attached as exc.results.",
        results,
    )
