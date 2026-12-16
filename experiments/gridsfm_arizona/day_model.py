"""Arizona joint AC models for July 15 and July 15–21. No optimization here."""

from dataclasses import replace

import cvxpy as cp
import numpy as np
import pandas as pd

from cvxopf import OPFBuild, OPFOptions, Storage, build_opf_multistep
from cvxopf.storage import cycling_cost_rate, vectorized_coupling_constraints

from .adapter import _rows, add_network_limits, matpower_case

HOURS = 24
WEEK_HOURS = 7 * HOURS
LOSS_PARAMETERS = dict(
    charge_efficiency=0.95, discharge_efficiency=0.95, self_discharge_per_month=0.02
)
# External generator IDs, not bus numbers. Units 40 and 75 share bus 566.
_KNOWN_MWH = {
    37: 164,
    40: 105,
    57: 30,
    63: 50,
    65: 1040,
    71: 400,
    73: 300,
    74: 360,
    84: 20,
}
_UNKNOWN_MW = {51: 100, 60: 25, 75: 100}
BATTERY_IDS = tuple(sorted(_KNOWN_MWH.keys() | _UNKNOWN_MW.keys()))
# Opt-in weekly revision only: source generator ID -> (MW, MWh).
_EIA_RATINGS = {51: (30, 60), 60: (25, 100)}


def battery_capacity_mwh(arm: str, *, eia: bool = False) -> np.ndarray:
    """Vary duration for units 51, 60 and 75, or just 75 in the EIA revision."""
    hours = {"short": 1, "long": 4}[arm]
    capacities = _KNOWN_MWH | {k: hours * mw for k, mw in _UNKNOWN_MW.items()}
    if eia:
        capacities.update({k: mwh for k, (_, mwh) in _EIA_RATINGS.items()})
    return np.array([capacities[k] for k in BATTERY_IDS], dtype=float)


def _hourly_p_bounds(build: OPFBuild, solar: list[int], caps: np.ndarray) -> list:
    """Replace only the two static Pg inequalities; keep every Qg row.

    Match by variable identity, orientation and bound values, not position
    in the constraint list. Stop if the vectorized builder changes this form.
    """
    pg = build.variables["Pg"]
    lower = build.data["Pgmin"][:, None]
    upper = build.data["Pgmax"][:, None]
    kept = []
    removed = []
    for c in build.prob.constraints:
        if isinstance(c, cp.constraints.Inequality):
            a, b = c.args
            if b is pg and a.is_constant() and np.array_equal(a.value, lower):
                removed.append("lower")
                continue
            if a is pg and b.is_constant() and np.array_equal(b.value, upper):
                removed.append("upper")
                continue
        kept.append(c)
    if sorted(removed) != ["lower", "upper"]:
        raise ValueError("expected one static Pg lower and upper constraint")

    lo = np.broadcast_to(lower, pg.shape)
    hi = np.broadcast_to(upper, pg.shape).copy()
    hi[solar, :] = caps
    if not np.all(lo <= hi):
        raise ValueError("inconsistent hourly generator power bounds")
    # At night Pg = 0 has exactly one defining row, not two coincident bounds.
    free = np.nonzero(lo < hi)
    fixed = np.nonzero(lo == hi)
    kept.extend([pg[free] >= lo[free], pg[free] <= hi[free]])
    if fixed[0].size:
        kept.append(pg[fixed] == lo[fixed])
    return kept


def build_day(arm: str, model: dict, reactors: dict[int, float], day: dict) -> OPFBuild:
    """Build on the verified 16h case. Arrays follow ascending source IDs.

    Demand is time by bus in MW/MVAr. Solar caps and model power variables
    are device by time in p.u. Storage uses 25 boundary energies in MWh.
    """
    if arm not in ("generator", "short", "long"):
        raise ValueError(f"unknown Arizona arm: {arm}")
    return _build(arm, model, reactors, day, HOURS)


def build_week(
    arm: str,
    model: dict,
    reactors: dict[int, float],
    day: dict,
    *,
    eia: bool = False,
    throughput: bool = False,
    lossy: bool = False,
    cyclic: bool = False,
) -> OPFBuild:
    """Build a 168-hour short- or long-duration case with no daily energy resets.

    Inputs follow build_day's units and ordering. By default each device
    starts and ends at 50% capacity; all 167 interior boundaries are free
    subject to energy balance and capacity. With eia=True only the active
    power and energy ratings for units 51 and 60 use the revised data.
    For this revised short arm, throughput=True replaces the battery bids
    with a $0.01/MWh charge on both charging and discharging. Only that
    comparison supports lossy=True for conversion and standing losses.
    With losses enabled, cyclic=True lets the optimizer choose each
    device's starting energy and requires it to end at that same energy.
    """
    if arm not in ("short", "long"):
        raise ValueError("the Arizona week requires the short or long arm")
    return _build(
        arm,
        model,
        reactors,
        day,
        WEEK_HOURS,
        eia=eia,
        throughput=throughput,
        lossy=lossy,
        cyclic=cyclic,
    )


def _build(
    arm: str,
    model: dict,
    reactors: dict[int, float],
    day: dict,
    hours: int,
    *,
    eia: bool = False,
    throughput: bool = False,
    lossy: bool = False,
    cyclic: bool = False,
) -> OPFBuild:
    if cyclic and not lossy:
        raise ValueError("free cyclic endpoints require the lossy week")
    if lossy and not throughput:
        raise ValueError("lossy storage requires throughput pricing")
    if throughput and not (eia and arm == "short" and hours == WEEK_HOURS):
        raise ValueError("throughput pricing requires the EIA short week")
    case = matpower_case(model, reactors)
    base = case["baseMVA"]
    gens = _rows(model, "gen")
    solar = [i for i, g in enumerate(gens) if g["fuel_type"] == "solar"]
    battery = [i for i, g in enumerate(gens) if g["fuel_type"] == "battery"]
    if tuple(gens[i]["index"] for i in battery) != BATTERY_IDS:
        raise ValueError("unexpected Arizona battery identities")
    pd_mw, qd_mvar, caps = (
        np.asarray(day[k], dtype=float) for k in ("pd_mw", "qd_mvar", "solar_pu")
    )
    if (
        pd_mw.shape != (hours, 730)
        or qd_mvar.shape != pd_mw.shape
        or caps.shape != (28, hours)
    ):
        period = "day" if hours == HOURS else "week"
        raise ValueError(f"unexpected Arizona {period} array shape")
    if any(not np.isfinite(x).all() or np.any(x < 0) for x in (pd_mw, qd_mvar, caps)):
        raise ValueError("expected finite nonnegative demand and solar profiles")
    nameplate = np.array([gens[i]["pmax_nameplate"] for i in solar])
    if np.any(caps > nameplate[:, None]):
        raise ValueError("solar availability exceeds nameplate")
    case["gen"][solar, 8] = base * nameplate
    if arm != "generator":
        if eia:
            for i in battery:
                unit = gens[i]["index"]
                if unit in _EIA_RATINGS:
                    case["gen"][i, 8] = _EIA_RATINGS[unit][0]
        case["gen"][battery, 9] = -case["gen"][battery, 8]
        case["gencost"][battery, 4:] = 0.0

    build = build_opf_multistep(
        case,
        pd.DataFrame(pd_mw),
        pd.DataFrame(qd_mvar),
        T=hours,
        formulation="ac",
        temporal_assembly="vectorized",
        delta=1.0,
        options=OPFOptions(enforce_vset=False, enforce_branch_limits=True),
    )
    build = add_network_limits(build, model)
    constraints = _hourly_p_bounds(build, solar, caps)
    objective = build.prob.objective
    variables = dict(build.variables)
    expressions = dict(build.expressions)
    if arm != "generator":
        capacity = battery_capacity_mwh(arm, eia=eia)
        p = variables["Pg"][battery, :]
        energy = cp.Variable((len(battery), hours + 1), name="E_mwh")
        discharge = cp.Variable(p.shape, name="D_pu")
        if lossy:
            # Reuse CVXOPF's dynamics and pricing only. The required rating
            # field is inert: the generator P/Q boxes and injections already
            # represent each device in the AC model.
            units = [
                Storage(
                    bus=gens[i]["gen_bus"],
                    device_id=str(gens[i]["index"]),
                    apparent_power_rating=case["gen"][i, 8],
                    capacity=mwh,
                    initial_soc=mwh / 2,
                    terminal_soc=None if cyclic else mwh / 2,
                    terminal_constraint=None if cyclic else "equality",
                    aging_weight=0.01,
                    **LOSS_PARAMETERS,
                )
                for i, mwh in zip(battery, capacity, strict=True)
            ]
            # Reuse the original leaves: D >= 0 and D >= Pg enforce both
            # nonnegative powers. Overlap must be checked after solving.
            p_dis = base * discharge
            p_ch = base * (discharge - p)
            coupling = vectorized_coupling_constraints(
                units, base * p, energy, delta=1.0, p_ch=p_ch, p_dis=p_dis
            )
            if cyclic:
                # Without terminal targets the helper returns a fixed initial
                # state and the full recurrence. Replace only that first row.
                initial, recurrence = coupling
                if initial.shape != capacity.shape or recurrence.shape != p.shape:
                    raise ValueError("unexpected lossy storage coupling layout")
                coupling = [energy[:, 0] == energy[:, -1], recurrence]
        else:
            coupling = [
                energy[:, 0] == 0.5 * capacity,
                energy[:, -1] == 0.5 * capacity,
                energy[:, 1:] == energy[:, :-1] - base * p,
            ]
        constraints.extend(
            [
                energy >= 0,
                energy <= capacity[:, None],
                *coupling,
                discharge >= 0,
                discharge >= p,
            ]
        )
        if lossy:
            # Integrate the hourly rates over one-hour intervals.
            weights = np.asarray([u.aging_weight for u in units])
            cost = cp.sum(cycling_cost_rate({"p_ch": weights, "p_dis": weights},
                                            {"p_ch": p_ch, "p_dis": p_dis}))
            expressions["battery_throughput_cost"] = cost
        elif throughput:
            # 2 max(Pg, 0) - Pg = |Pg|. One-hour intervals turn MW into MWh.
            cost = 0.01 * base * cp.sum(2 * discharge - p)
            expressions["battery_throughput_cost"] = cost
        else:
            # Source polynomials are priced per hour on p.u. power, not MW.
            a, b, c = np.array([gens[i]["cost"] for i in battery]).T
            if np.any(a < 0) or np.any(b <= 0) or np.any(c != 0):
                raise ValueError(
                    "expected increasing battery costs with zero intercept"
                )
            cost = cp.sum(
                cp.multiply(a[:, None], cp.square(discharge))
                + cp.multiply(b[:, None], discharge)
            )
            expressions["battery_discharge_cost"] = cost
        objective = cp.Minimize(objective.expr + cost)
        variables.update(E_mwh=energy, D_pu=discharge)
    return replace(
        build,
        prob=cp.Problem(objective, constraints),
        variables=variables,
        expressions=expressions,
    )
