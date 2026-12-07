"""
Dispatchable generator model for AC-OPF, DC-OPF, and single-node dispatch.

This module is the first-class component for conventional dispatchable
generators, following the pattern established by hvdc.py (Milestone 7). It
co-locates the dataclass, validation, incidence, operating constraints,
coupling-constraint slot, injection builder, and cost expression, and imports
only cvxpy, numpy, stdlib, and the re-exported poly_cost_expr from cost.py.

DispatchableGenerator is the target primary generation API. Constructor
integration is staged in Milestone 16: once wired, build_opf(generators=...)
will take a list of DispatchableGenerator and generators=None will fall back to
gen_from_matpower(case). Unlike storage/nondispatchable/HVDC (where None means
"none present"), None will mean "read from the case" -- a system always has
generators.

Units: generator variables (Pg, Qg) are in per-unit internally, matching the
conventional-generator convention used throughout cvxopf (unlike storage and
nondispatchable, which are in engineering units). Because Pg is already
per-unit, generator injections need no baseMVA scaling. ``ac_injections``
returns ``(Cg @ Pg, Cg @ Qg, None)`` and ``dc_injections`` returns
``(Cg @ Pg, None, None)``.

Cost: cost expressions receive Pg in MW (baseMVA * Pg). gen_cost_expr wraps
poly_cost_expr; the DCP-critical explicit-monomial construction lives in
poly_cost_expr (cost.py) and is re-exported here so cost.py stays the single
source of truth for the cost math.

Import chain:
  generator.py             ->  cvxpy, numpy, stdlib, cost.poly_cost_expr
  problem.py               ->  generator.py (re-exports DispatchableGenerator,
                               gen_from_matpower)
  ac_problem.py            ->  generator.py
  dc_problem.py            ->  generator.py
  singlenode_dc_problem.py ->  generator.py
"""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping

import numpy as np
import cvxpy as cp

from cvxopf.cost import poly_cost_expr, polynomial_series_cost_expr


# MATPOWER column indices (gen and gencost tables)
_GEN_BUS = 0
_PG = 1
_QG = 2
_QMAX = 3
_QMIN = 4
_VG = 5
_MBASE = 6
_GEN_STATUS = 7
_PMAX = 8
_PMIN = 9

_COST_MODEL = 0
_COST_STARTUP = 1
_COST_SHUTDOWN = 2
_COST_NCOST = 3


@dataclass
class DispatchableGenerator:
    """
    Parameters for a single dispatchable (conventional) generator.

    The single generator representation across the package: both
    gen_from_matpower (parse from MATPOWER arrays) and make_singlenode_case
    (build a minimal case) converge on it.

    Attributes
    ----------
    bus : int
        Bus ID in external (MATPOWER) numbering. Remapped to internal 0-based
        index during problem construction via ext_to_int.
    p_max_mw : float
        Real power upper bound Pmax (MW).
    p_min_mw : float
        Real power lower bound Pmin (MW). Default 0.0.
    q_max_mvar : float
        Reactive power upper bound Qmax (MVAr). AC only. Default 0.0.
    q_min_mvar : float
        Reactive power lower bound Qmin (MVAr). AC only. Default 0.0.
    cost_type : {"polynomial", "piecewise_linear"}
        Cost-function type. Default "polynomial".
    cost_coeffs : tuple of float or None
        Polynomial coefficients, lowest-power first. For example,
        ``(c0, c1, c2)`` represents ``c2*Pg^2 + c1*Pg + c0`` with Pg in MW.
        Used only when ``cost_type="polynomial"``. None means zero cost.
    cost_points : tuple of (float, float) pairs or None
        Piecewise-linear ``(power_MW, cost)`` breakpoints. Used only when
        ``cost_type="piecewise_linear"`` and must contain at least two points
        with strictly increasing power coordinates. Evaluation and any
        lower-convex-hull treatment remain exclusively in ``cost.py``.
    startup : float
        Startup cost ($). Carried for round-trip fidelity with the MATPOWER
        gencost table. Inert in the current continuous OPF (startup/shutdown
        costs are only meaningful under unit commitment, which cvxopf does not
        model). Retained so a future convex relaxation of unit commitment can
        use it without retrofitting the data model. Default 0.0.
    shutdown : float
        Shutdown cost ($). Same status as startup -- carried, currently inert.
        Default 0.0.
    status : int
        In-service flag (1 = in service, 0 = out). Out-of-service generators
        get bounds zeroed and contribute no incidence column. Default 1.
    vg : float
        Voltage setpoint (p.u.), used by AC when enforce_vset is True.
        Default 1.0.
    constant_cost_series, linear_cost_series, quadratic_cost_series : tuple or None
        Optional chronological replacements for c0, c1 and c2 respectively.
        Each supplied series must contain exactly one finite real value per
        interval (one for a single-step build). Polynomial costs only; c2 must
        stay nonnegative. Omitted series retain the static coefficient, or
        zero if absent. With power in MW, c0 is $/h, c1 is $/MWh and c2 is
        $/(MW^2 h). Costs are integrated by the builder's delta in hours.
    p_min_mw_series, p_max_mw_series, q_min_mvar_series, q_max_mvar_series : tuple or None
        Optional chronological replacements for the corresponding static
        bounds, in MW or MVAr. Effective lower/upper bounds must be ordered
        in every interval. Status 0 still forces all power bounds to zero.
        Reactive limits apply only to AC/SOCP.

    Notes
    -----
    Series are copied during construction, in problem-time order, with no
    calendar conversion, cycling or truncation. MATPOWER serialization stores
    only static values. Hierarchical control and the static marginal-cost
    diagnostic reject series until temporal slicing is supported.
    """

    bus: int
    p_max_mw: float
    p_min_mw: float = 0.0
    q_max_mvar: float = 0.0
    q_min_mvar: float = 0.0
    cost_type: str = "polynomial"
    cost_coeffs: tuple | None = None
    cost_points: tuple | None = None
    startup: float = 0.0
    shutdown: float = 0.0
    status: int = 1
    vg: float = 1.0
    constant_cost_series: tuple[float, ...] | None = None
    linear_cost_series: tuple[float, ...] | None = None
    quadratic_cost_series: tuple[float, ...] | None = None
    p_min_mw_series: tuple[float, ...] | None = None
    p_max_mw_series: tuple[float, ...] | None = None
    q_min_mvar_series: tuple[float, ...] | None = None
    q_max_mvar_series: tuple[float, ...] | None = None


_COST_SERIES = ("constant_cost_series", "linear_cost_series", "quadratic_cost_series")
_BOUND_SERIES = {
    "Pgmin": "p_min_mw_series", "Pgmax": "p_max_mw_series",
    "Qgmin": "q_min_mvar_series", "Qgmax": "q_max_mvar_series",
}


def has_time_series(generators: list) -> bool:
    """Whether a fleet needs temporal data rather than static diagnostics."""
    return any(getattr(g, name) is not None for g in generators
               for name in (*_COST_SERIES, *_BOUND_SERIES.values()))


def _series(value, steps: int, index: int, name: str) -> np.ndarray:
    """Snapshot one finite chronological series; never infer alignment."""
    label = f"Generator {index}: {name}"
    try:
        source = np.asarray(value)
        if source.dtype.kind not in "iuf":
            raise ValueError("expected real numbers")
        values = np.array(source, dtype=float, copy=True)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain finite real numbers") from exc
    if values.shape != (steps,) or not np.isfinite(values).all():
        raise ValueError(f"{label} must be finite with shape ({steps},)")
    return values


def _prepare_series(generators: list, prepared: dict, steps: int, base: float) -> None:
    """Prepare only opted-in channels, retaining the static construction path."""
    for key, name in _BOUND_SERIES.items():
        if not any(getattr(g, name) is not None for g in generators):
            continue
        values = np.tile(prepared[key], (steps, 1))
        for k, g in enumerate(generators):
            source = getattr(g, name)
            if source is not None:
                series = _series(source, steps, k, name)
                values[:, k] = series / base if g.status == 1 else 0.0
        prepared[f"{key}_series"] = values
    for lower, upper in (("Pgmin", "Pgmax"), ("Qgmin", "Qgmax")):
        lo = prepared.get(f"{lower}_series", prepared[lower])
        hi = prepared.get(f"{upper}_series", prepared[upper])
        if np.any(lo > hi):
            raise ValueError(f"Generator series must satisfy {lower} <= {upper} at every step")

    if not any(getattr(g, name) is not None for g in generators for name in _COST_SERIES):
        return
    # Remove each overridden static monomial before adding its replacement.
    # Subtracting a static quadratic expression could violate DCP even when
    # the resulting physical coefficient is nonnegative.
    static = prepared["gencost"].copy()
    for power, name in enumerate(_COST_SERIES):
        if not any(getattr(g, name) is not None for g in generators):
            continue
        values = np.zeros((len(generators), steps))
        for k, g in enumerate(generators):
            source = getattr(g, name)
            if source is None:
                continue
            if g.cost_type != "polynomial":
                raise ValueError(f"Generator {k}: {name} requires polynomial cost")
            series = _series(source, steps, k, name)
            if power == 2 and np.any(series < 0):
                raise ValueError(f"Generator {k}: quadratic_cost_series must be >= 0")
            values[k] = series
            n = int(static[k, _COST_NCOST])
            if power < n:
                static[k, 4 + n - 1 - power] = 0.0
        prepared[f"generator_{name}"] = values
    prepared["_generator_static_gencost"] = static


def prepared_cost_rate(
    prepared: Mapping[str, object], power_mw: cp.Expression, *, step: int | None = None,
) -> cp.Expression:
    """One scalar or time-vectorized rate using the same prepared monomials."""
    static = prepared.get("_generator_static_gencost", prepared["gencost"])
    rate = (gen_cost_expr(static, power_mw) if step is not None
            else horizon_cost_rate(static, power_mw, power_mw.shape[1]))
    coefficients = {
        power: (prepared[f"generator_{name}"] if step is None
                else prepared[f"generator_{name}"][:, step])
        for power, name in enumerate(_COST_SERIES) if f"generator_{name}" in prepared
    }
    if coefficients:
        rate = rate + polynomial_series_cost_expr(coefficients, power_mw)
    return rate


def max_generation_marginal_cost(
    generators: list[DispatchableGenerator],
) -> float:
    """Return the largest supported marginal cost of an active convex fleet.

    The returned scalar has cost-per-energy units implied by the generator
    data (typically ``$/MWh`` when power is MW and cost is ``$/h``).
    This is a generator-only calibration diagnostic, not a system-wide
    value-of-lost-load sufficiency certificate. It assumes convex,
    nondecreasing costs over each active generator's feasible real-power
    interval and returns no policy multiplier or floor.
    """
    if not generators:
        raise ValueError("generators must contain at least one generator")
    if has_time_series(generators):
        raise ValueError("Static marginal-cost diagnostic does not support generator time series")
    bounds: list[float] = []
    active_count = 0
    for index, generator in enumerate(generators):
        if generator.status not in (0, 1):
            raise ValueError(
                f"Generator {index}: status must be exactly 0 or 1"
            )
        if (
            generator.cost_type == "polynomial"
            and generator.cost_points is not None
        ):
            raise ValueError(
                f"Generator {index}: cost_points is only valid when "
                "cost_type='piecewise_linear'"
            )
        if (
            generator.cost_type == "piecewise_linear"
            and generator.cost_coeffs is not None
        ):
            raise ValueError(
                f"Generator {index}: cost_coeffs is only valid when "
                "cost_type='polynomial'"
            )
        if generator.status == 0:
            continue
        active_count += 1
        if not np.isfinite(generator.p_min_mw) or not np.isfinite(
            generator.p_max_mw
        ):
            raise ValueError(
                f"Generator {index}: power bounds must be finite"
            )
        if generator.p_min_mw > generator.p_max_mw:
            raise ValueError(
                f"Generator {index}: p_min_mw must be <= p_max_mw"
            )
        if generator.p_min_mw == generator.p_max_mw:
            continue
        if generator.cost_type == "polynomial":
            coeffs = (
                (0.0,)
                if generator.cost_coeffs is None
                else tuple(float(value) for value in generator.cost_coeffs)
            )
            if not coeffs or len(coeffs) > 3 or not np.all(np.isfinite(coeffs)):
                raise ValueError(
                    f"Generator {index}: unsupported polynomial cost"
                )
            c1 = 0.0 if len(coeffs) < 2 else coeffs[1]
            c2 = 0.0 if len(coeffs) < 3 else coeffs[2]
            if c2 < 0:
                raise ValueError(
                    f"Generator {index}: polynomial cost must be convex"
                )
            minimum_slope = 2.0 * c2 * generator.p_min_mw + c1
            if minimum_slope < 0:
                raise ValueError(
                    f"Generator {index}: polynomial cost must be "
                    "nondecreasing over its feasible interval"
                )
            bounds.append(2.0 * c2 * generator.p_max_mw + c1)
            continue
        if generator.cost_type == "piecewise_linear":
            if generator.cost_points is None or len(generator.cost_points) < 2:
                raise ValueError(
                    f"Generator {index}: piecewise-linear cost requires "
                    "at least two points"
                )
            points = np.asarray(generator.cost_points, dtype=float)
            if points.ndim != 2 or points.shape[1] != 2 or not np.all(
                np.isfinite(points)
            ):
                raise ValueError(
                    f"Generator {index}: invalid piecewise-linear cost points"
                )
            powers = points[:, 0]
            if np.any(np.diff(powers) <= 0):
                raise ValueError(
                    f"Generator {index}: piecewise-linear power points must "
                    "be strictly increasing"
                )
            if (
                generator.p_min_mw < powers[0]
                or generator.p_max_mw > powers[-1]
            ):
                raise ValueError(
                    f"Generator {index}: piecewise-linear points must cover "
                    "the feasible power interval"
                )
            slopes = np.diff(points[:, 1]) / np.diff(powers)
            if np.any(slopes < 0) or np.any(np.diff(slopes) < -1e-12):
                raise ValueError(
                    f"Generator {index}: piecewise-linear cost must be "
                    "convex and nondecreasing"
                )
            supported = (
                (powers[:-1] < generator.p_max_mw)
                & (powers[1:] > generator.p_min_mw)
            )
            bounds.append(float(np.max(slopes[supported])))
            continue
        raise ValueError(
            f"Generator {index}: unsupported cost_type "
            f"{generator.cost_type!r}"
        )
    if active_count == 0:
        raise ValueError("generator fleet has no active generators")
    return 0.0 if not bounds else float(max(bounds))


def _validate_generators(gens: list, ext_bus_ids: set) -> None:
    """
    Validate a list of DispatchableGenerator objects.

    Raises
    ------
    ValueError
        If any generator fails a check, with an indexed message.
    """
    if not gens:
        return
    for i, g in enumerate(gens):
        numeric_fields = {
            "p_min_mw": g.p_min_mw,
            "p_max_mw": g.p_max_mw,
            "q_min_mvar": g.q_min_mvar,
            "q_max_mvar": g.q_max_mvar,
            "startup": g.startup,
            "shutdown": g.shutdown,
            "vg": g.vg,
        }
        for name, value in numeric_fields.items():
            if not np.isfinite(value):
                raise ValueError(
                    f"Generator {i}: {name} must be finite, got {value}"
                )
        if g.status not in (0, 1):
            raise ValueError(
                f"Generator {i}: status must be exactly 0 or 1, got {g.status}"
            )
        if g.bus not in ext_bus_ids:
            raise ValueError(
                f"Generator {i}: bus {g.bus} not in case bus table. "
                f"Valid IDs: {sorted(ext_bus_ids)}"
            )
        if g.p_min_mw > g.p_max_mw:
            raise ValueError(
                f"Generator {i}: p_min_mw ({g.p_min_mw}) must be <= "
                f"p_max_mw ({g.p_max_mw})"
            )
        if g.q_min_mvar > g.q_max_mvar:
            raise ValueError(
                f"Generator {i}: q_min_mvar ({g.q_min_mvar}) must be <= "
                f"q_max_mvar ({g.q_max_mvar})"
            )
        if g.cost_type == "polynomial":
            if g.cost_points is not None:
                raise ValueError(
                    f"Generator {i}: cost_points is only valid when "
                    "cost_type='piecewise_linear'"
                )
            coeffs = (0.0,) if g.cost_coeffs is None else tuple(g.cost_coeffs)
            if not coeffs:
                raise ValueError(f"Generator {i}: cost_coeffs must not be empty")
            if not np.all(np.isfinite(np.asarray(coeffs, dtype=float))):
                raise ValueError(
                    f"Generator {i}: cost_coeffs must contain only finite values"
                )
            if len(coeffs) > 3:
                raise ValueError(
                    f"Generator {i}: polynomial costs above degree 2 are not "
                    "supported. Use a convex quadratic polynomial or "
                    "cost_type='piecewise_linear' for a more general convex "
                    "cost curve."
                )
            if len(coeffs) == 3 and coeffs[2] < 0:
                raise ValueError(
                    f"Generator {i}: cost_coeffs c2 must be >= 0 (convex "
                    f"quadratic), got {coeffs[2]}"
                )
        elif g.cost_type == "piecewise_linear":
            if g.cost_coeffs is not None:
                raise ValueError(
                    f"Generator {i}: cost_coeffs is only valid when "
                    "cost_type='polynomial'"
                )
            if g.cost_points is None or len(g.cost_points) < 2:
                raise ValueError(
                    f"Generator {i}: piecewise-linear cost requires at least "
                    "two cost_points"
                )
            if any(len(point) != 2 for point in g.cost_points):
                raise ValueError(
                    f"Generator {i}: each cost_points entry must be a "
                    "(power, cost) pair"
                )
            points = np.asarray(g.cost_points, dtype=float)
            if not np.all(np.isfinite(points)):
                raise ValueError(
                    f"Generator {i}: cost_points must contain only finite values"
                )
            powers = points[:, 0]
            if np.any(np.diff(powers) <= 0):
                raise ValueError(
                    f"Generator {i}: cost_points power coordinates must be "
                    "strictly increasing"
                )
        else:
            raise ValueError(
                f"Generator {i}: unknown cost_type={g.cost_type!r}; expected "
                "'polynomial' or 'piecewise_linear'"
            )


def make_generator_incidence(gens: list, nb: int, ext_to_int: dict) -> np.ndarray:
    """
    Build the generator-to-bus incidence matrix Cg, shape (nb, ng).

    Cg[i, k] = 1.0 if in-service generator k maps to internal bus i, else 0.
    Out-of-service generators (status != 1) produce a zero column, matching
    network.make_incidence_matrix. Returns np.empty((nb, 0)) for no generators.
    """
    ng = len(gens)
    if ng == 0:
        return np.empty((nb, 0))
    Cg = np.zeros((nb, ng))
    for k, g in enumerate(gens):
        if int(g.status) == 1:
            Cg[ext_to_int[g.bus], k] = 1.0
    return Cg


def generator_bounds(gens: list, baseMVA: float) -> tuple:
    """
    Return (Pgmin, Pgmax, Qgmin, Qgmax) as (ng,) per-unit numpy arrays.

    Out-of-service generators (status != 1) have all four bounds zeroed,
    matching the AC/DC parse functions.
    """
    ng = len(gens)
    Pgmin = np.zeros(ng)
    Pgmax = np.zeros(ng)
    Qgmin = np.zeros(ng)
    Qgmax = np.zeros(ng)
    for k, g in enumerate(gens):
        if int(g.status) != 1:
            continue
        Pgmin[k] = g.p_min_mw / baseMVA
        Pgmax[k] = g.p_max_mw / baseMVA
        Qgmin[k] = g.q_min_mvar / baseMVA
        Qgmax[k] = g.q_max_mvar / baseMVA
    return Pgmin, Pgmax, Qgmin, Qgmax


def _prepare_data(
    generators: list,
    baseMVA: float,
    nb: int,
    ext_to_int: dict,
    ext_bus_ids: set,
    *, horizon_steps: int = 1,
) -> dict:
    """Validate and prepare formulation-independent generator data."""
    _validate_generators(generators, ext_bus_ids)
    Pgmin, Pgmax, Qgmin, Qgmax = generator_bounds(generators, baseMVA)
    prepared = {
        "ng": len(generators),
        "generators": generators,
        "Cg": make_generator_incidence(generators, nb, ext_to_int),
        "gen_bus": np.array(
            [ext_to_int[generator.bus] for generator in generators],
            dtype=int,
        ),
        "status": np.array(
            [generator.status for generator in generators], dtype=int
        ),
        "vg": np.array(
            [generator.vg for generator in generators], dtype=float
        ),
        "Pgmin": Pgmin,
        "Pgmax": Pgmax,
        "Qgmin": Qgmin,
        "Qgmax": Qgmax,
        "gencost": generator_gencost(generators),
    }
    _prepare_series(generators, prepared, horizon_steps, baseMVA)
    return prepared


def _build_metadata(prepared: dict, *, reactive: bool) -> dict:
    """Select generator-owned fields published through ``OPFBuild.data``."""
    keys = (
        "ng",
        "Cg",
        "gen_bus",
        "gencost",
        "Pgmin",
        "Pgmax",
    )
    if reactive:
        keys += ("Qgmin", "Qgmax")
    metadata = {key: prepared[key] for key in keys}
    for key in keys:
        if f"{key}_series" in prepared:
            metadata[f"{key}_series"] = prepared[f"{key}_series"]
    return metadata


def generator_gencost(gens: list) -> np.ndarray:
    """
    Serialize generator cost data to a MATPOWER gencost array.

    This function translates static data only; optional coefficient series
    cannot be encoded in MATPOWER and are not preserved by a round trip.
    Polynomial and PWL cost modeling stays in cost.py. Rows are padded to the
    widest row, as MATPOWER does for mixed cost models.
    """
    rows = []
    for g in gens:
        if g.cost_type == "polynomial":
            coeffs = (0.0,) if g.cost_coeffs is None else tuple(g.cost_coeffs)
            payload = list(reversed(coeffs))
            model = 2
            ncost = len(coeffs)
        elif g.cost_type == "piecewise_linear":
            points = () if g.cost_points is None else tuple(g.cost_points)
            payload = [value for point in points for value in point]
            model = 1
            ncost = len(points)
        else:
            raise ValueError(
                f"unknown cost_type={g.cost_type!r}; expected 'polynomial' "
                "or 'piecewise_linear'"
            )
        rows.append(
            [model, g.startup, g.shutdown, ncost, *payload]
        )

    width = max((len(row) for row in rows), default=5)
    gencost = np.zeros((len(rows), width))
    for k, row in enumerate(rows):
        gencost[k, :len(row)] = row
    return gencost


def generator_matpower_gen(gens: list, baseMVA: float) -> np.ndarray:
    """Serialize static generator values to MATPOWER; omit bound series."""
    gen = np.zeros((len(gens), 21))
    for k, g in enumerate(gens):
        gen[k, _GEN_BUS] = g.bus
        gen[k, _PG] = 0.0
        gen[k, _QG] = 0.0
        gen[k, _QMAX] = g.q_max_mvar
        gen[k, _QMIN] = g.q_min_mvar
        gen[k, _VG] = g.vg
        gen[k, _MBASE] = baseMVA
        gen[k, _GEN_STATUS] = g.status
        gen[k, _PMAX] = g.p_max_mw
        gen[k, _PMIN] = g.p_min_mw
    return gen


def _case_with_generators(case: dict, gens: list) -> dict:
    """
    Return a shallow case copy with ``gen`` and ``gencost`` built from gens.

    This is the normalization seam for the first-class generator API. It lets
    callers supply a network-only MATPOWER-style case (bus, branch, baseMVA)
    together with ``generators=`` while preserving the existing case
    validation and reindexing path internally. The input case is not mutated.
    """
    ext_bus_ids = set(np.asarray(case["bus"])[:, 0].astype(int).tolist())
    _validate_generators(gens, ext_bus_ids)
    normalized = dict(case)
    normalized["gen"] = generator_matpower_gen(gens, float(case["baseMVA"]))
    normalized["gencost"] = generator_gencost(gens)
    return normalized


def ac_injections(
    gens: list,
    Pg: cp.Variable,
    Qg: cp.Variable,
    ext_to_int: dict,
    *,
    nb: int | None = None,
    incidence: np.ndarray | cp.Constant | None = None,
) -> tuple:
    """
    Build coordinated real/reactive generator injections for an AC network.

    Pg is created by the calling problem builder and passed in; this function
    does not instantiate any cp.Variable.

    Returns
    -------
    Pg and Qg are already per-unit, so no scaling parameter is required.
    """
    if nb is None:
        nb = len(ext_to_int)
    Cg = (
        make_generator_incidence(gens, nb, ext_to_int)
        if incidence is None
        else incidence
    )
    return Cg @ Pg, Cg @ Qg, None


def dc_injections(
    gens: list,
    Pg: cp.Variable,
    ext_to_int: dict,
    *,
    nb: int | None = None,
    incidence: np.ndarray | None = None,
) -> tuple:
    """Build real generator injection and no reactive channel for a DC network."""
    if nb is None:
        nb = len(ext_to_int)
    Cg = (
        make_generator_incidence(gens, nb, ext_to_int)
        if incidence is None
        else incidence
    )
    return Cg @ Pg, None, None


def ac_operating_constraints(
    Pg: cp.Variable,
    Qg: cp.Variable,
    Pgmin,
    Pgmax,
    Qgmin,
    Qgmax,
    *,
    include_real_box: bool = True,
) -> list:
    """
    AC per-generator real/reactive power box (affine, DCP).
    """
    real_box = [Pg >= Pgmin, Pg <= Pgmax] if include_real_box else []
    return real_box + [
        Qg >= Qgmin,
        Qg <= Qgmax,
    ]


def dc_operating_constraints(Pg: cp.Variable, Pgmin, Pgmax) -> list:
    """
    DC per-generator real-power bounds. Identical to the AC region (both are
    the affine box Pgmin <= Pg <= Pgmax), so pass-through to
    ac_operating_constraints. The ac_*/dc_* fork exists so the interface shape
    matches components where AC and DC diverge.

    Under Milestone 16, DC uses a per-generator Pg (ng,) wired into flow
    conservation via Cg @ Pg (see dc_injections), rather than a nodal p_gen (nb,)
    with gen_bus-indexed bounds and nogen zeroing. The nodal form is redundant:
    Cg has no column at non-generator buses, so zero injection there is
    automatic.
    """
    return [Pg >= Pgmin, Pg <= Pgmax]


def ac_network_constraints(
    generators: list,
    v: cp.Variable,
    ext_to_int: dict,
    controlled_buses,
    *,
    enforce_vset: bool,
) -> list:
    """
    Couple active generator voltage setpoints to AC network voltage variables.

    ``controlled_buses`` contains formulation-internal REF/PV bus indices.
    When multiple active generators share a controlled bus, the first device
    in list order supplies the setpoint, matching the historical builder rule.
    """
    return voltage_setpoint_constraints(
        generators, v, ext_to_int, controlled_buses, enforce_vset=enforce_vset,
    )


def voltage_setpoints(generators: list, ext_to_int: dict, controlled_buses) -> dict:
    """Select the first active generator's setpoint at each controlled bus."""
    controlled = {int(bus) for bus in controlled_buses}
    selected = {}
    for generator in generators:
        bus = int(ext_to_int[generator.bus])
        if generator.status == 1 and bus in controlled and bus not in selected:
            selected[bus] = float(generator.vg)
    return selected


def voltage_setpoint_constraints(
    generators: list, voltage: cp.Variable, ext_to_int: dict, controlled_buses,
    *, enforce_vset: bool, squared: bool = False,
) -> list:
    """Bind one shared selection of constants to v or squared magnitude w."""
    if not enforce_vset:
        return []
    selected = voltage_setpoints(generators, ext_to_int, controlled_buses)
    if squared:
        for bus, value in selected.items():
            if value < 0:
                raise ValueError(
                    "Squared-voltage binding requires a nonnegative selected "
                    f"voltage setpoint; internal bus {bus} has vg={value}."
                )
    return [voltage[bus] == (value**2 if squared else value)
            for bus, value in selected.items()]


def dc_network_constraints(
    generators: list,
    network_state,
    ext_to_int: dict,
    controlled_buses,
    *,
    enforce_vset: bool,
) -> list:
    """
    Return generator-to-network constraints for a DC formulation.

    The current lossy-DC and single-node models have no generator-controlled
    network state, so this hook is empty. Its argument shape matches the AC
    hook and is composed by both DC builders.
    """
    return []


def coupling_constraints(
    generators: list,
    Pg_list: list,
    Qg_list: list | None = None,
    delta: float = 1.0,
) -> list:
    """
    Cross-step coupling constraints for generators. Empty today.

    Generators are memoryless in the current model. This slot exists so future
    ramp limits / min-up-down have a defined home without re-architecting the
    component interface (Milestone 16 contract).
    """
    return []


def gen_cost_expr(gencost: np.ndarray, Pg_MW) -> cp.Expression:
    """
    Generation stage-cost-rate expression. Thin wrapper over poly_cost_expr.

    Pg_MW is generator real power in MW (baseMVA * Pg), matching AC/DC. The
    DCP-critical explicit-monomial construction lives in poly_cost_expr
    (cost.py) and is kept there so cost.py is the single source of truth.
    Shared assembly multiplies this rate by the interval duration.
    """
    expression = poly_cost_expr(gencost, Pg_MW)
    if isinstance(expression, cp.Expression):
        return expression
    return cp.Constant(expression)


def horizon_cost_rate(
    gencost: np.ndarray,
    Pg_MW: cp.Expression,
    horizon_steps: int,
) -> cp.Expression:
    """Return one generation cost-rate value per interval.

    A fleet containing only constant polynomial costs legitimately produces a
    scalar expression.  Horizon assembly still requires a length-``T`` rate,
    so broadcast that scalar without changing the per-interval cost meaning.
    """
    expression = gen_cost_expr(gencost, Pg_MW)
    if expression.is_scalar():
        return cp.multiply(np.ones(horizon_steps), expression)
    if expression.shape != (horizon_steps,):
        raise ValueError(
            "vectorized generation cost must be scalar or horizon-shaped, "
            f"got {expression.shape}"
        )
    return expression


def gen_from_matpower(gen: np.ndarray, gencost: np.ndarray) -> list:
    """
    Build DispatchableGenerator objects from MATPOWER gen/gencost tables.

    Fallback path when build_opf(generators=None): the case dict's gen/gencost
    arrays are converted to the canonical component list. Inverse of
    generator_gencost plus the bus/bound vectorizers. Order is preserved so Cg
    columns and gencost rows line up positionally with the case.

    Model-2 polynomial rows are read highest-power-first and reversed to the
    component's lowest-power-first convention. Model-1 rows are converted to
    explicit ``(power, cost)`` breakpoint pairs. ``generator_gencost`` is the
    inverse serialization.
    """
    gens = []
    ng = gen.shape[0]
    for k in range(ng):
        row = gen[k]
        cost_type = None
        cost_coeffs = None
        cost_points = None
        startup = 0.0
        shutdown = 0.0
        if gencost is not None:
            startup = float(gencost[k, _COST_STARTUP])
            shutdown = float(gencost[k, _COST_SHUTDOWN])
            n = int(gencost[k, _COST_NCOST])
            model = int(gencost[k, _COST_MODEL])
            if model == 2:
                coeffs_hi_first = tuple(float(v) for v in gencost[k, 4:4 + n])
                cost_type = "polynomial"
                cost_coeffs = tuple(reversed(coeffs_hi_first))
            elif model == 1:
                payload = gencost[k, 4:4 + 2 * n]
                cost_type = "piecewise_linear"
                cost_points = tuple(
                    (float(payload[2 * j]), float(payload[2 * j + 1]))
                    for j in range(n)
                )
            else:
                raise ValueError(
                    f"Generator {k}: unrecognised gencost MODEL={model}. "
                    "Expected 1 or 2."
                )
        gens.append(
            DispatchableGenerator(
                bus=int(row[_GEN_BUS]),
                p_max_mw=float(row[_PMAX]),
                p_min_mw=float(row[_PMIN]),
                q_max_mvar=float(row[_QMAX]),
                q_min_mvar=float(row[_QMIN]),
                cost_type=cost_type or "polynomial",
                cost_coeffs=cost_coeffs,
                cost_points=cost_points,
                startup=startup,
                shutdown=shutdown,
                status=int(row[_GEN_STATUS]),
                vg=float(row[_VG]),
            )
        )
    return gens
