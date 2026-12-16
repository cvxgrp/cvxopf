"""
CVXPY problem builders for AC-OPF and DC-OPF.

Public API
----------
build_opf(case, *, formulation, options)
    Single time-step OPF. Returns OPFBuild.

build_opf_multistep(case, df_P=None, df_Q=None, *, T, formulation, options,
                    coupling_constraints, loads=None, df_load_p=None,
                    df_load_q=None)
    T time-step OPF as a single cp.Problem. Returns OPFBuild.

Deprecated (will be removed in a future release)
-------------------------------------------------
build_acopf(case, *, options)
build_acopf_multistep(case, df_P, df_Q, *, T, options, coupling_constraints)
"""

from __future__ import annotations

from cvxopf._cost_coordinates import CostCoordinateTerm, ObjectiveCostContribution

import warnings
from contextlib import AbstractContextManager
from copy import deepcopy
from dataclasses import dataclass, field
from numbers import Real
from typing import Any, Callable, Literal

import numpy as np
import pandas as pd
import cvxpy as cp

# Import storage and nondispatchable types for public API
from cvxopf.storage import StorageUnitIdeal
from cvxopf.storage_lossy import StorageUnitLossy
from cvxopf.nondispatchable import (
    NondispatchableUnit,
    _parse_nd_timeseries,
)
from cvxopf.hvdc import (
    HVDCLink,
    _hvdc_static_box,
    _parse_hvdc_timeseries,
)
from cvxopf.generator import DispatchableGenerator, _case_with_generators
from cvxopf.load import Load
from cvxopf._component_adapters import (
    HVDCInputs,
    LoadInputs,
    NondispatchableInputs,
)
from cvxopf._temporal_assembly import ResultProjectionRegistry
from cvxopf.data import align_device_dataframe, load_timeseries_from_dataframe
from cvxopf._cvxpy_dispatch import sparse_dispatch_policy, with_build_dispatch_policy
from cvxopf._numerical_preparation import (
    ExactBoxBinding, NumericalPreparation, PreparationEvidence, validate_preparation,
)

TemporalAssembly = Literal["stepwise", "vectorized"]
CanonicalizationBackend = Literal["CPP", "SCIPY", "DNLP_IPOPT"]


# ---------------------------------------------------------------------------
# Options dataclass
# ---------------------------------------------------------------------------


@dataclass
class OPFOptions:
    """
    Formulation and solver options for build_opf / build_opf_multistep.

    Attributes
    ----------
    enforce_vset : bool
        If True, pin PV and slack bus voltage magnitudes to the Vg setpoint
        declared in the gen table. AC and SOCP (squared binding). Default False.
    sparsity_tol : float
        Entries of Ybus with |G| <= tol AND |B| <= tol are treated as
        structural zeros and excluded from DNLP trig constraints.
        AC only. Default 0.0 (exact sparsity). SOCP requires exactly zero,
        including when branch limits are disabled.
    init_flat : bool
        If True, initialise theta = 0 and v = 1 (flat start) before
        returning. AC only. Default True.
    enforce_branch_limits : bool
        If True, enforce MATPOWER rateA as an apparent-power limit at both
        terminals of every in-service branch with a finite positive rating.
        AC and SOCP. Requires sparsity_tol=0. Default True. Set False as an
        explicit compatibility escape hatch when ratings should remain inert.
    loss_weight : float
        Weighting factor lambda for line losses in the lossy DC objective:
            minimize delta * sum_t (G_t + loss_weight * L_t)
        where G is generation cost and L = sum_e r_e * p_flows_e^2.
        The loss proxy is dimensionless on the system base, so loss_weight
        supplies its objective-rate units. Default 1.0 is a unit-normalized
        regularizer, not a calibrated physical loss price.
        Reference: Convex Optimization with Smart Grid Examples,
        https://doi.org/10.2172/3018252
        DC only. Default 1.0. SOCP adds no loss proxy and rejects nondefault
        values rather than silently changing the AC-matched device objective.
    branch_limit_sentinel : float
        Substitute value (MW) used when a branch has rateA=0 in the
        MATPOWER case (meaning no limit is defined). A UserWarning is
        emitted for each affected branch. DC only. Default 1e6 MW.
    sparse_pq : bool
        If True (default), represent P and Q as flat (nnz,) CVXPY variables
        P_vec and Q_vec over the Ybus sparsity pattern, eliminating
        nb^2 - nnz trivially-zero variables and their P[Z]==0 / Q[Z]==0
        fixing constraints. Nodal injections are recovered via a
        precomputed (nb, nnz) scatter matrix Rp: p = Rp @ P_vec.
        If False, use legacy dense (nb, nb) variables P and Q with
        explicit zero-fixing constraints. Use False for research comparison
        and timing measurements against the sparse path.
        AC only. Default True.
    vectorize_pq : bool
        If True (default), batch P/Q flow definitions across Ybus entries.
        If False, build each entry's expression and equality separately,
        including dense off-pattern zero constraints. Independent of sparse_pq
        and temporal_assembly: time-vectorized builds still batch across time.
        Does not change variable layouts, network physics, or branch-terminal
        constraints. AC only.
    numerical_preparation : NumericalPreparation
        Immutable opt-in representation policy, disabled by default. Snapshot
        at build time; changing OPFOptions requires rebuilding. Prepared solving
        supports stock CLARABEL and exact-Hessian IPOPT with diagnostic evidence.

    Notes
    -----
    Only numerical_preparation affects the 'singlenode_dc' formulation.
    Preparation is an immutable build-time choice, disabled by default.
    Prepared execution is opt-in and retains native/restoration diagnostics;
    qualification and any default adoption are separate decisions.
    """

    enforce_vset: bool = False
    sparsity_tol: float = 0.0
    init_flat: bool = True
    enforce_branch_limits: bool = True
    loss_weight: float = 1.0
    branch_limit_sentinel: float = 1e6
    sparse_pq: bool = True
    vectorize_pq: bool = True
    numerical_preparation: NumericalPreparation = field(default_factory=NumericalPreparation)


# ---------------------------------------------------------------------------
# Return type
# ---------------------------------------------------------------------------


@dataclass
class OPFBuild:
    """
    Container returned by the problem builders.

    Attributes
    ----------
    prob : cp.Problem
        The CVXPY problem. Call build.solve() to solve.
    variables : dict
        Named CVXPY variables.

        AC single-step keys (sparse_pq=True, default):
            theta, v, P_vec, Q_vec, p, q, Pg, Qg

        AC single-step keys (sparse_pq=False):
            theta, v, P, Q, p, q, Pg, Qg

        AC branch-terminal flow variables are retained in ``expressions``
        rather than this mapping.

        AC stepwise multi-step: each value is a list of length T.
        Vectorized multi-step: each value is one cp.Variable whose final axis
        is time. ``temporal_assembly`` distinguishes the two representations.

        DC single-step keys:
            p_flows, Pg

        DC stepwise multi-step: each value is a list of length T.
        Vectorized multi-step uses one time-last cp.Variable.

        Singlenode DC single-step keys:
            Pg

        Singlenode DC stepwise multi-step: each value is a list of length T.
        Vectorized multi-step uses one time-last cp.Variable.

        When storage is present:
            b (real power, MW), b_q (reactive power, MVAr, AC/SOCP only),
            soc (state of charge, MWh)
        When lossy storage is present:
            ls_p_ch, ls_p_dis (charge/discharge power, MW, nonnegative),
            ls_b_q (reactive power, MVAr, AC/SOCP only),
            ls_soc (state of charge, MWh)
        When one or more loads are sheddable:
            load_shed_fraction (dimensionless interruption fractions)

    data : dict
        Pre-computed numpy arrays and metadata.

        AC keys: baseMVA, nb, ng, nl, ref, pv, ext_to_int,
                 Ybus, G, B, E, Z, Pd, Qd, Cg,
                 Pgmin, Pgmax, Qgmin, Qgmax,
                 branch_from_bus_internal, branch_to_bus_internal,
                 branch_from_bus_external, branch_to_bus_external,
                 branch_status, branch_rate_a_mva, and
                 constrained_branch_indices. Branch metadata retains original
                 MATPOWER branch-table row order.
        DC keys: baseMVA, nb, ng, nl, ext_to_int,
                 A, Cg, r, f_max, Pd, gen_bus,
                 Pgmin, Pgmax, loss_weight
        Singlenode DC keys: baseMVA, nb (= 1), source_nb, ng, ext_to_int,
                 Pd_total, Pgmin, Pgmax, gencost
        Multi-step additionally: T, Pd_series (and Qd_series for AC).
        Presence of T is the explicit single- versus multi-step discriminator.
        For singlenode_dc, Pd_series has shape (T,) — one scalar per step,
        not (T, nb).
        When storage is present: ns, Cs, storage_bus,
                 storage_apparent_power_rating, storage_capacity,
                 storage_initial_soc, storage_device_ids,
                 storage_device_id_is_explicit, storage_delta,
                 storage_aging_weight,
                 storage_terminal_soc, storage_terminal_constraint,
                 storage_terminal_cost, storage_terminal_weight
        When lossy storage is present: n_ls, Cls, ls_bus, ls_device_ids,
                 ls_device_id_is_explicit, ls_delta, ls_retention, and
                 per-unit ls_* parameter arrays mirroring the device fields
        The input arrays ``storage_initial_soc`` and ``ls_initial_soc`` contain NaN for cyclic batteries. Read the corresponding vector from ``extract_results()`` for the chosen starting energies.
        Imported first-class loads always add: nload, nsheddable, Cload,
                 load_device_ids, load_bus_external, load_bus_internal,
                 load_has_reactive, load_is_sheddable,
                 sheddable_load_indices, sheddable_load_device_ids,
                 load_max_shed_fraction, and
                 load_shedding_cost_per_mwh.

    formulation : str
        The formulation used to build this problem.
        One of: "ac", "socp", "lossy_dc", "singlenode_dc".

    is_convex : bool
        True for convex formulations (socp, lossy_dc, singlenode_dc); False for
        nonconvex (ac). Controls solver defaults in solve().
    expressions : dict
        Named modeled CVXPY expressions used for solved-value reporting.
        Per-step reporting expressions are stored as one expression for a
        single-step build, lists of length T for stepwise multistep, and one
        time-last expression for vectorized multistep.
        AC branch-terminal real and reactive powers are retained in per unit
        as ``branch_p_from_pu``, ``branch_q_from_pu``,
        ``branch_p_to_pu``, and ``branch_q_to_pu``. Each value has shape
        ``(nl,)`` in a single-step build; each multistep value is a list of T
        expressions with shape ``(nl,)``. Result extraction scales the real
        channels to MW and reactive channels to MVAr, and derives
        ``branch_s_from`` and ``branch_s_to`` in MVA.
        Integrated stage costs (``generator_cost``, conditional
        ``storage_cost`` and ``hvdc_cost``, and lossy-DC ``dc_loss_cost``)
        are scalar horizon totals in both modes. Horizon-boundary expressions,
        including ``storage_terminal_cost``, are scalar expressions published
        once and are not multiplied by ``delta``.
        Loads publish per-step ``p_load``, ``q_load``, and ``p_load_served``
        expressions in engineering units. AC also publishes ``q_load_served``;
        DC formulations retain reactive input only for portable reporting.
        When shedding is configured, per-step expressions additionally include
        ``p_load_shed``, conditional AC ``q_load_shed``,
        ``load_shed_fraction``, and ``p_load_shed_total``. The integrated
        stage cost is ``load_shedding_cost``; horizon expressions are
        ``energy_not_served_by_load`` and ``energy_not_served``.
    temporal_assembly : {"stepwise", "vectorized"}
        Temporal graph representation retained as build provenance. Single-step
        builds use ``"stepwise"``; multistep builds default to ``"vectorized"``.
    result_projections : ResultProjectionRegistry
        Immutable variable/expression schemas used only by vectorized result
        extraction to move time from the final internal axis to the first
        public axis. Stepwise extraction retains its existing list contract.
    automatic_sparse_dispatch : bool
        Build-time AC execution policy, retained for solving. False disables
        CVXPY density dispatch within build/solve only. Convex builds ignore it.
    """

    prob: cp.Problem
    variables: dict[str, Any]
    data: dict[str, Any]
    formulation: str
    is_convex: bool
    expressions: dict[str, Any] = field(default_factory=dict)
    temporal_assembly: TemporalAssembly = "stepwise"
    result_projections: ResultProjectionRegistry = field(
        default_factory=ResultProjectionRegistry
    )
    automatic_sparse_dispatch: bool = False
    _numerical_preparation: NumericalPreparation = field(default_factory=NumericalPreparation, repr=False)
    _exact_boxes: tuple[ExactBoxBinding, ...] = field(default=(), repr=False)
    _cost_coordinate_terms: tuple[CostCoordinateTerm, ...] = field(default=(), repr=False)
    _cost_coordinate_delta: float = field(default=1., repr=False)
    _objective_cost_contributions: tuple[ObjectiveCostContribution, ...] = field(default=(), repr=False)
    _objective_cost_expression: cp.Expression | None = field(default=None, repr=False)
    _preparation_evidence: PreparationEvidence | None = field(default=None, init=False, repr=False)
    _initialize_ac: Callable[[OPFBuild, dict[str, Any]], AbstractContextManager[None]] | None = field(
        default=None, init=False, repr=False, compare=False,
    )

    @property
    def preparation_evidence(self) -> PreparationEvidence | None:
        """Latest immutable native/restoration diagnostics; not qualification."""
        return self._preparation_evidence

    @property
    def numerical_preparation(self) -> NumericalPreparation:
        """Build-time snapshot; changing options requires rebuilding the graph."""
        return self._numerical_preparation

    @property
    def canonicalization_backend(self) -> CanonicalizationBackend:
        """Return the backend required by this formulation/assembly pair."""
        if not self.is_convex:
            return "DNLP_IPOPT"
        if self.temporal_assembly == "vectorized":
            return "SCIPY"
        return "CPP"

    def solve(self, **kwargs: Any) -> None:
        """
        Solve the OPF problem with appropriate solver defaults.

        For convex formulations (is_convex=True):
            solver=cp.CLARABEL, nlp=False (default)
        For nonconvex formulations (is_convex=False):
            solver=cp.IPOPT, nlp=True (default)

        Any keyword argument accepted by cp.Problem.solve() can be passed
        to override these defaults. With SOCP initialization the additional
        donor solve uses CLARABEL; these keywords apply only to the AC solve.
        If no usable donor start is available, raises SolverError before IPOPT.

        Notes
        -----
        The nlp=True argument invokes CVXPY's DNLP canonicalization and
        bypasses the DCP check. It is required for AC-OPF (nonconvex) and
        must not be set for convex formulations.

        Examples
        --------
        build.solve()                  # uses formulation defaults
        build.solve(verbose=True)      # show solver output
        """
        if self._initialize_ac is None:
            self._solve(kwargs)
            return
        with self._initialize_ac(self, kwargs):
            kwargs["warm_start"] = False
            self._solve(kwargs)

    def _solve(self, kwargs: dict[str, Any]) -> None:
        if self.numerical_preparation.enabled:
            from cvxopf._convex_preparation import solve_prepared_convex
            from cvxopf._ac_preparation import solve_prepared_ac
            with sparse_dispatch_policy(self.is_convex or self.automatic_sparse_dispatch):
                if self.is_convex:
                    solve_prepared_convex(self, kwargs)
                else:
                    solve_prepared_ac(self, kwargs)
            return
        if self.is_convex:
            kwargs.setdefault("solver", cp.CLARABEL)
            kwargs.setdefault("nlp", False)
            if self.canonicalization_backend == "SCIPY":
                backend = kwargs.setdefault("canon_backend", cp.SCIPY_CANON_BACKEND)
                if backend != cp.SCIPY_CANON_BACKEND:
                    raise ValueError(
                        "vectorized convex builds require SCIPY canonicalization"
                    )
        else:
            kwargs.setdefault("solver", cp.IPOPT)
            kwargs.setdefault("nlp", True)
            # IPOPT prints its banner and iteration log at the C level,
            # unaffected by CVXPY's `verbose` flag. Translate our own verbose
            # setting into IPOPT's own suppression options so `verbose=False`
            # actually silences IPOPT (banner via `sb`, log via `print_level`).
            # setdefault keeps these user-overridable (e.g. an explicit
            # print_level wins). When verbose=True, inject nothing so IPOPT's
            # output prints alongside CVXPY's.
            if not kwargs.get("verbose", False):
                kwargs.setdefault("print_level", 0)
                kwargs.setdefault("sb", "yes")
        kwargs.setdefault("verbose", False)
        with sparse_dispatch_policy(self.is_convex or self.automatic_sparse_dispatch):
            self.prob.solve(**kwargs)


def _finalize_temporal_assembly(
    build: OPFBuild, temporal_assembly: TemporalAssembly
) -> OPFBuild:
    """Bind the selected temporal representation to build provenance."""
    build.temporal_assembly = temporal_assembly
    return build


def _build_formulation(
    builders: dict[str, Callable[..., OPFBuild]],
    formulation: str,
    options: OPFOptions,
    assembly: TemporalAssembly,
    ac_initialization: Literal["default", "socp"],
    **inputs: Any,
) -> OPFBuild:
    """Dispatch the physical build and retain a donor recipe only when requested."""
    if not isinstance(ac_initialization, str) or ac_initialization not in ("default", "socp"):
        raise ValueError("ac_initialization must be 'default' or 'socp'")
    if ac_initialization == "default":
        return _finalize_temporal_assembly(builders[formulation](options=options, **inputs), assembly)
    if formulation != "ac":
        raise ValueError("SOCP initialization is supported only for standalone AC builds")
    if options.sparsity_tol != 0:
        raise ValueError("SOCP initialization requires sparsity_tol=0")
    if inputs.get("coupling_constraints"):
        raise ValueError("SOCP initialization does not support caller-supplied coupling_constraints")

    from cvxopf._socp_initialization import SOCPInitializer

    # The donor must not see later changes to the caller's arrays or devices.
    frozen_inputs = deepcopy(inputs)
    build = _finalize_temporal_assembly(builders["ac"](options=options, **deepcopy(frozen_inputs)), assembly)
    build._initialize_ac = SOCPInitializer(build, builders["socp"], options, frozen_inputs).seed
    return build


# ---------------------------------------------------------------------------
# Dispatch tables (populated after imports to avoid circular imports)
# ---------------------------------------------------------------------------


def _get_single_builders() -> dict[str, Callable[..., OPFBuild]]:
    from cvxopf.socp_problem import _build_socp_single
    from cvxopf.ac_problem import _build_ac_single
    from cvxopf.dc_problem import _build_lossy_dc_single
    from cvxopf.singlenode_dc_problem import _build_singlenode_dc_single

    return {
        "socp": _build_socp_single,
        "ac": _build_ac_single,
        "lossy_dc": _build_lossy_dc_single,
        "singlenode_dc": _build_singlenode_dc_single,
    }


def _get_multistep_builders() -> dict[str, Callable[..., OPFBuild]]:
    from cvxopf.socp_problem import _build_socp_multistep
    from cvxopf.ac_problem import _build_ac_multistep
    from cvxopf.dc_problem import _build_lossy_dc_multistep
    from cvxopf.singlenode_dc_problem import _build_singlenode_dc_multistep

    return {
        "socp": _build_socp_multistep,
        "ac": _build_ac_multistep,
        "lossy_dc": _build_lossy_dc_multistep,
        "singlenode_dc": _build_singlenode_dc_multistep,
    }


def _get_vectorized_multistep_builders() -> dict[str, Callable[..., OPFBuild]]:
    from cvxopf.socp_problem import _build_socp_vectorized
    from cvxopf.ac_problem import _build_ac_vectorized
    from cvxopf.dc_problem import _build_lossy_dc_vectorized
    from cvxopf.singlenode_dc_problem import _build_singlenode_dc_vectorized

    return {
        "socp": _build_socp_vectorized,
        "ac": _build_ac_vectorized,
        "lossy_dc": _build_lossy_dc_vectorized,
        "singlenode_dc": _build_singlenode_dc_vectorized,
    }


def _validate_temporal_delta(delta: float) -> None:
    """Validate the global time-step duration at the public API boundary."""
    if isinstance(delta, (bool, np.bool_)) or not isinstance(delta, Real):
        raise TypeError(
            "delta must be a real scalar time-step duration in hours, "
            f"got {type(delta).__name__}"
        )
    if not np.isfinite(delta):
        raise ValueError(f"delta must be finite, got {delta}")
    if delta <= 0:
        raise ValueError(f"delta must be > 0, got {delta}")


def _normalize_multistep_load_inputs(
    case: dict[str, Any],
    df_P: pd.DataFrame | None,
    df_Q: pd.DataFrame | None,
    loads: list[Load] | None,
    df_load_p: pd.DataFrame | None,
    df_load_q: pd.DataFrame | None,
    T: int,
    formulation: str,
    temporal_assembly: TemporalAssembly,
) -> tuple[LoadInputs, bool]:
    """Select and normalize exactly one public multistep load-input mode."""
    explicit = loads is not None
    if not explicit:
        if df_load_p is not None or df_load_q is not None:
            raise ValueError(
                "df_load_p/df_load_q require explicit loads; provide "
                "loads=[...] (or loads=[] for an explicit empty load set)"
            )
        if df_P is None:
            raise ValueError(
                "imported-load mode requires df_P; alternatively provide "
                "explicit loads and df_load_p/df_load_q"
            )
        if formulation in {"ac", "socp"} and df_Q is None:
            raise ValueError(f"imported-load {formulation.upper()} mode requires df_Q")
        p_pu, q_pu = load_timeseries_from_dataframe(df_P, df_Q, case)
        if p_pu.shape[0] != T:
            raise ValueError(
                f"T={T} but df_P has {p_pu.shape[0]} rows; they must match."
            )
        base_mva = float(case["baseMVA"])
        return LoadInputs(
            p_pu * base_mva,
            q_pu * base_mva,
            vectorized_assembly=temporal_assembly == "vectorized",
        ), False

    if df_P is not None or df_Q is not None:
        raise ValueError(
            "explicit-load mode does not accept legacy df_P/df_Q; use "
            "df_load_p/df_load_q keyed by Load.device_id"
        )
    assert loads is not None
    if df_load_p is None:
        p_static = np.asarray([unit.p_load_mw for unit in loads], dtype=float)
        if temporal_assembly == "vectorized":
            p_mw = p_static
            p_temporal_class = "static"
        else:
            p_mw = np.tile(p_static, (T, 1))
            p_temporal_class = "interval"
    else:
        p_mw = align_device_dataframe(df_load_p, loads, T, "df_load_p")
        p_temporal_class = "interval"
    if df_load_q is None:
        q_static = np.asarray(
            [0.0 if unit.q_load_mvar is None else unit.q_load_mvar for unit in loads],
            dtype=float,
        )
        if temporal_assembly == "vectorized":
            q_mvar = q_static
            q_temporal_class = "static"
        else:
            q_mvar = np.tile(q_static, (T, 1))
            q_temporal_class = "interval"
    else:
        q_mvar = align_device_dataframe(df_load_q, loads, T, "df_load_q")
        q_temporal_class = "interval"
    has_reactive = np.asarray(
        [unit.q_load_mvar is not None for unit in loads], dtype=bool
    )
    if df_load_q is not None:
        has_reactive[:] = True
    return LoadInputs(
        p_mw,
        q_mvar,
        has_reactive,
        p_temporal_class=p_temporal_class,
        q_temporal_class=q_temporal_class,
        vectorized_assembly=temporal_assembly == "vectorized",
    ), True


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


@with_build_dispatch_policy
def build_opf(
    case: dict[str, Any],
    *,
    formulation: str = "ac",
    options: OPFOptions | None = None,
    storage: list[StorageUnitIdeal] | None = None,
    lossy_storage: list[StorageUnitLossy] | None = None,
    delta: float = 1.0,
    nondispatchable: list[NondispatchableUnit] | None = None,
    hvdc: list[HVDCLink] | None = None,
    generators: list[DispatchableGenerator] | None = None,
    loads: list[Load] | None = None,
    automatic_sparse_dispatch: bool = False,
    ac_initialization: Literal["default", "socp"] = "default",
) -> OPFBuild:
    """
    Build a single time-step OPF problem.

    Parameters
    ----------
    case : dict
        MATPOWER-format case dict. Need not be pre-reindexed. When
        ``generators`` is supplied explicitly, ``gen`` and ``gencost`` may be
        omitted; temporary tables are generated without mutating this dict.
    formulation : str
        "ac"
            Full AC-OPF via DNLP (nonconvex). Solved by IPOPT.
        "socp"
            Sparse voltage-product relaxation with AC-like device channels.
            Convex conic problem solved by CLARABEL. Relaxed voltages are not
            an AC solution; use the separate audit/recovery APIs explicitly.
        "lossy_dc"
            Lossy DC OPF (convex QP). Solved by CLARABEL.
            Reference: Convex Optimization with Smart Grid Examples,
            https://doi.org/10.2172/3018252
        "singlenode_dc"
            Single-node (copper-plate) DC dispatch. No network, no branch
            flows, no reactive power. Collapses all buses to one node and
            enforces scalar real power balance. Convex QP solved by CLARABEL.
            Accepts storage= and nondispatchable= in the same way as
            'lossy_dc'. Multistep df_Q is retained for load reporting but is
            not used in DC optimization.
    options : OPFOptions, optional
        Formulation and solver options. Defaults to OPFOptions().
    ac_initialization : {"default", "socp"}, optional
        For AC, "socp" solves a matched SOCP to seed IPOPT on each call to
        build.solve(). The default retains ordinary AC initialization.
    automatic_sparse_dispatch : bool, optional
        AC only. Default False temporarily sets CVXPY's density dispatch
        threshold to zero for construction and solving. True uses the caller's
        threshold. Sparse P/Q storage is independent. Unrelated concurrent
        CVXPY calls must run in separate processes because this setting is global.
    storage : list[StorageUnitIdeal] | None, optional
        Ideal batteries with a known starting energy, or ``initial_soc=None`` and ``terminal_constraint="cyclic"`` to choose it. A cyclic ideal battery cannot supply net real power over a single interval.
    lossy_storage : list[StorageUnitLossy] | None, optional
        Lossy batteries have the same boundary choices as ideal batteries. Charging and discharging have separate efficiencies. A cyclic battery may charge to replace self-discharge.
    delta : float, optional
        Time step duration in hours (default 1.0). Integrates every stage-cost
        rate over the interval, is passed to every component's temporal
        coupling hook, and is used by storage SoC dynamics. Horizon-boundary
        costs are not scaled. Must be a finite, strictly positive real scalar.
    nondispatchable : list[NondispatchableUnit] | None, optional
        List of nondispatchable generator units (wind, solar, etc.).
        If None, no nondispatchable generation is modelled.
        Each unit is a NondispatchableUnit dataclass instance.
    generators : list[DispatchableGenerator] | None, optional
        Dispatchable generators. If None, convert the case dict's
        ``gen``/``gencost`` tables to DispatchableGenerator objects at build
        time. Unlike other device arguments, None means MATPOWER fallback,
        not absence.
    loads : list[Load] | None, optional
        First-class loads. ``None`` imports one fixed load per MATPOWER bus;
        an explicit sequence replaces MATPOWER ``PD``/``QD`` demand. An empty
        sequence deliberately selects a zero-load model.

    Returns
    -------
    OPFBuild
        Call build.solve() to solve with appropriate defaults.
    """
    if options is None:
        options = OPFOptions()
    if generators is not None and len(generators) == 0:
        raise ValueError(
            "generators must contain at least one DispatchableGenerator; "
            "use generators=None to load generators from the case."
        )

    _validate_temporal_delta(delta)

    builders = _get_single_builders()
    if formulation not in builders:
        raise ValueError(
            f"Unknown formulation '{formulation}'. Supported: {sorted(builders.keys())}"
        )
    validate_preparation(options.numerical_preparation, formulation)
    options.numerical_preparation.validate_assembly("stepwise")
    normalized_case = (
        _case_with_generators(case, generators) if generators is not None else case
    )
    return _build_formulation(
        builders, formulation, options, "stepwise", ac_initialization, case=normalized_case,
        storage=storage, delta=delta, nondispatchable=nondispatchable,
        hvdc=hvdc, lossy_storage=lossy_storage, generators=generators, loads=loads,
    )


@with_build_dispatch_policy
def build_opf_multistep(
    case: dict[str, Any],
    df_P: pd.DataFrame | None = None,
    df_Q: pd.DataFrame | None = None,
    *,
    T: int,
    formulation: str = "ac",
    options: OPFOptions | None = None,
    coupling_constraints: list[cp.Constraint] | None = None,
    storage: list[StorageUnitIdeal] | None = None,
    lossy_storage: list[StorageUnitLossy] | None = None,
    delta: float = 1.0,
    nondispatchable: list[NondispatchableUnit] | None = None,
    df_nd: pd.DataFrame | None = None,
    hvdc: list[HVDCLink] | None = None,
    df_hvdc_min: pd.DataFrame | None = None,
    df_hvdc_max: pd.DataFrame | None = None,
    generators: list[DispatchableGenerator] | None = None,
    loads: list[Load] | None = None,
    df_load_p: pd.DataFrame | None = None,
    df_load_q: pd.DataFrame | None = None,
    temporal_assembly: TemporalAssembly = "vectorized",
    automatic_sparse_dispatch: bool = False,
    ac_initialization: Literal["default", "socp"] = "default",
) -> OPFBuild:
    """
    Build a T-step OPF problem as a single cp.Problem.

    Parameters
    ----------
    case : dict
        MATPOWER-format case dict. When ``generators`` is supplied explicitly,
        ``gen`` and ``gencost`` may be omitted.
    df_P : pd.DataFrame | None, shape (T, nb)
        Legacy positional active load time series in MW. Required when
        ``loads is None`` and rejected when explicit loads are supplied.
    df_Q : pd.DataFrame | None, shape (T, nb)
        Reactive load time series in MVAr. It enters optimization only for
        formulation="ac". For formulation="lossy_dc" or
        formulation="singlenode_dc", it is retained as reactive load input
        metadata and reporting but is not used in optimization; a UserWarning
        is emitted.
    loads : list[Load] | None, optional
        ``None`` selects legacy MATPOWER-load mode using ``df_P``/``df_Q``.
        A supplied sequence selects explicit first-class loads, including an
        empty sequence for a zero-load model.
    df_load_p : pd.DataFrame | None, optional
        Explicit-load active trajectories in MW. Columns must exactly match
        unique ``Load.device_id`` values and are aligned to device order. If
        omitted, each load's static ``p_load_mw`` is broadcast across the horizon.
    df_load_q : pd.DataFrame | None, optional
        Explicit-load reactive trajectories in MVAr with the same identity
        contract. May define a trajectory when static ``q_load_mvar`` is
        ``None``. DC formulations retain this input for reporting, warn, and
        do not use it in optimization. If omitted, static reactive values
        (with ``None`` represented numerically as zero) are broadcast.
    T : int
        Number of time steps. Must equal the row count of every supplied load
        trajectory; static explicit-load fallback is broadcast to this length.
    temporal_assembly : {"stepwise", "vectorized"}, optional
        Temporal graph representation. Defaults to ``"vectorized"`` for all
        formulations. Explicit ``"stepwise"``
        retains per-interval variables; ``"vectorized"`` selects time-last
        assembly for all formulations.
        AC retains the DNLP/IPOPT solve path.
    automatic_sparse_dispatch : bool, optional
        AC only; default False. Same scoped density-dispatch compatibility
        policy as build_opf. True uses the caller's CVXPY threshold.
    formulation : str
        Same options as build_opf, including "singlenode_dc"
        (single-node copper-plate DC dispatch; df_Q reporting-only).
    options : OPFOptions, optional
        Formulation and solver options. Defaults to OPFOptions().
    coupling_constraints : list of cp.Constraint, optional
        Additional constraints linking variables across time steps (e.g.,
        battery SoC dynamics). Appended to the problem without modification.
        Default: empty list.
    ac_initialization : {"default", "socp"}, optional
        For AC, "socp" solves a matched SOCP to seed IPOPT on each call to
        build.solve(). Requires no caller-supplied coupling constraints.
    storage : list[StorageUnitIdeal] | None, optional
        Ideal batteries. Supply a starting energy in MWh or pair ``initial_soc=None`` with ``terminal_constraint="cyclic"`` to let a battery choose its starting energy and return to it at the end of the full horizon. Each battery can have a different policy.
    lossy_storage : list[StorageUnitLossy] | None, optional
        Lossy batteries use the same boundary choices and account for charging efficiency, discharging efficiency and self-discharge in every interval, including the first.
    delta : float, optional
        Time step duration in hours (default 1.0). Integrates every stage-cost
        rate over each interval, is passed to every component's temporal
        coupling hook, and is used by storage SoC dynamics. Horizon-boundary
        costs are not scaled. Must be a finite, strictly positive real scalar.
    nondispatchable : list[NondispatchableUnit] | None, optional
        List of nondispatchable generator units (wind, solar, etc.).
        If None, no nondispatchable generation is modelled.
        Each unit is a NondispatchableUnit dataclass instance.
    df_nd : pd.DataFrame | None, optional
        Nondispatchable available power time series in MW.
        Shape (T, nnd) where nnd = len(nondispatchable).
        Columns must exactly match the units' unique, nonempty ``device_id``
        values; arbitrary input order is aligned to device-list order.
        If None and nondispatchable is not None, each unit's ``p_available``
        is used across all T steps. The vectorized path preserves it as static
        broadcast data; the stepwise path retains its historical tile.
    generators : list[DispatchableGenerator] | None, optional
        Dispatchable generators. If None, convert the case dict's
        ``gen``/``gencost`` tables at build time.

    Returns
    -------
    OPFBuild
        Stepwise variables are lists of length T. Vectorized variables have
        time on the last axis; storage SoC includes T+1 boundaries. Extracted
        results retain their time-first shapes and post-step SoC convention.
    """
    if options is None:
        options = OPFOptions()
    if temporal_assembly not in {"stepwise", "vectorized"}:
        raise ValueError("temporal_assembly must be 'stepwise' or 'vectorized'")
    if coupling_constraints is None:
        coupling_constraints = []
    if generators is not None and len(generators) == 0:
        raise ValueError(
            "generators must contain at least one DispatchableGenerator; "
            "use generators=None to load generators from the case."
        )

    _validate_temporal_delta(delta)

    builders = _get_multistep_builders()
    if formulation not in builders:
        raise ValueError(
            f"Unknown formulation '{formulation}'. Supported: {sorted(builders.keys())}"
        )
    if (
        temporal_assembly == "vectorized"
        and formulation not in _get_vectorized_multistep_builders()
    ):
        raise NotImplementedError(
            "temporal_assembly='vectorized' is currently supported only for "
            "registered vectorized formulations"
        )

    validate_preparation(options.numerical_preparation, formulation)
    options.numerical_preparation.validate_assembly(temporal_assembly)
    load_inputs, explicit_load_mode = _normalize_multistep_load_inputs(
        case,
        df_P,
        df_Q,
        loads,
        df_load_p,
        df_load_q,
        T,
        formulation,
        temporal_assembly,
    )
    if formulation in {"lossy_dc", "singlenode_dc"} and (
        (not explicit_load_mode and df_Q is not None)
        or (explicit_load_mode and df_load_q is not None)
    ):
        source = "df_load_q" if explicit_load_mode else "df_Q"
        warnings.warn(
            f"{source} is retained as reactive load input metadata for "
            f"formulation={formulation!r}, but reactive power is not used "
            "in the DC optimization.",
            UserWarning,
            stacklevel=2,
        )

    nd_inputs: NondispatchableInputs | None = None
    # Normalize ND availability once at the public API boundary.
    if nondispatchable:
        if df_nd is None:
            fallback_action = (
                "using static p_available from each NondispatchableUnit "
                "across all T steps."
                if temporal_assembly == "vectorized"
                else "tiling p_available from each NondispatchableUnit "
                "across all T steps."
            )
            warnings.warn(
                f"df_nd not provided; {fallback_action}",
                UserWarning,
                stacklevel=2,
            )
            nd_available = np.asarray(
                [unit.p_available for unit in nondispatchable], dtype=float
            )
            nd_temporal_class = "static"
        else:
            nd_available = _parse_nd_timeseries(df_nd, T, nondispatchable)
            nd_temporal_class = "interval"
        if temporal_assembly == "vectorized":
            nd_inputs = NondispatchableInputs(
                nd_available,
                temporal_class=nd_temporal_class,
                vectorized_assembly=True,
            )
            df_nd = None
        else:
            if nd_temporal_class == "static":
                nd_available = np.broadcast_to(
                    nd_available[np.newaxis, :],
                    (T, len(nondispatchable)),
                )
            df_nd = pd.DataFrame(nd_available)
    elif df_nd is not None:
        warnings.warn(
            "df_nd is ignored because no nondispatchable units were provided.",
            UserWarning,
            stacklevel=2,
        )
        df_nd = None

    hvdc_inputs: HVDCInputs | None = None
    # HVDC frame handling: preserve static boxes or validate provided frames.
    if hvdc and formulation != "singlenode_dc":
        if df_hvdc_min is None and df_hvdc_max is None:
            fallback_action = (
                "using the static box from HVDCLink bounds across all T steps."
                if temporal_assembly == "vectorized"
                else "tiling static box from HVDCLink bounds across all T steps."
            )
            warnings.warn(
                f"df_hvdc_min/df_hvdc_max not provided; {fallback_action}",
                UserWarning,
                stacklevel=2,
            )
            p_min_static, p_max_static = _hvdc_static_box(hvdc)
            if temporal_assembly == "vectorized":
                hvdc_inputs = HVDCInputs(
                    p_min_static,
                    p_max_static,
                    temporal_class="static",
                    vectorized_assembly=True,
                )
            else:
                df_hvdc_min = pd.DataFrame(
                    np.broadcast_to(p_min_static[np.newaxis, :], (T, len(hvdc)))
                )
                df_hvdc_max = pd.DataFrame(
                    np.broadcast_to(p_max_static[np.newaxis, :], (T, len(hvdc)))
                )
        elif df_hvdc_min is None or df_hvdc_max is None:
            raise ValueError("df_hvdc_min and df_hvdc_max must be provided together.")
        else:
            mins = _parse_hvdc_timeseries(df_hvdc_min, hvdc, T, "df_hvdc_min")
            maxs = _parse_hvdc_timeseries(df_hvdc_max, hvdc, T, "df_hvdc_max")
            if np.any(mins > maxs):
                bad = np.argwhere(mins > maxs)
                t_bad, k_bad = bad[0]
                raise ValueError(
                    f"df_hvdc_min[{t_bad},{k_bad}] = {mins[t_bad, k_bad]:.4g} > "
                    f"df_hvdc_max[{t_bad},{k_bad}] = {maxs[t_bad, k_bad]:.4g}; "
                    f"box invariant p_min <= p_max violated."
                )
            aligned_ids = [link.device_id for link in hvdc]
            if temporal_assembly == "vectorized":
                hvdc_inputs = HVDCInputs(
                    mins,
                    maxs,
                    temporal_class="interval",
                    vectorized_assembly=True,
                )
                df_hvdc_min = None
                df_hvdc_max = None
            else:
                df_hvdc_min = pd.DataFrame(mins, columns=aligned_ids)
                df_hvdc_max = pd.DataFrame(maxs, columns=aligned_ids)
    elif not hvdc and (df_hvdc_min is not None or df_hvdc_max is not None):
        warnings.warn(
            "df_hvdc_min/df_hvdc_max are ignored because no HVDC links were provided.",
            UserWarning,
            stacklevel=2,
        )
        df_hvdc_min = None
        df_hvdc_max = None

    normalized_case = (
        _case_with_generators(case, generators) if generators is not None else case
    )
    selected_builders = (
        _get_vectorized_multistep_builders()
        if temporal_assembly == "vectorized"
        else builders
    )
    vectorized_inputs = (
        {"nd_inputs": nd_inputs, "hvdc_inputs": hvdc_inputs}
        if temporal_assembly == "vectorized"
        else {}
    )
    return _build_formulation(
        selected_builders, formulation, options, temporal_assembly, ac_initialization, case=normalized_case,
        df_P=df_P, df_Q=df_Q, T=T, coupling_constraints=coupling_constraints,
        storage=storage, delta=delta, nondispatchable=nondispatchable, df_nd=df_nd,
        hvdc=hvdc, lossy_storage=lossy_storage, df_hvdc_min=df_hvdc_min, df_hvdc_max=df_hvdc_max,
        generators=generators, loads=loads, load_inputs=load_inputs,
        load_participates_when_empty=explicit_load_mode, **vectorized_inputs,
    )


# ---------------------------------------------------------------------------
# Deprecated aliases
# ---------------------------------------------------------------------------


def build_acopf(
    case: dict[str, Any],
    *,
    options: OPFOptions | None = None,
) -> OPFBuild:
    """
    Deprecated. Use build_opf(case, formulation='ac') instead.

    .. deprecated::
        build_acopf will be removed in a future release.
        Use build_opf(case, formulation='ac', options=options) instead.
    """
    warnings.warn(
        "build_acopf is deprecated and will be removed in a future release. "
        "Use build_opf(case, formulation='ac') instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return build_opf(case, formulation="ac", options=options)


def build_acopf_multistep(
    case: dict[str, Any],
    df_P: pd.DataFrame,
    df_Q: pd.DataFrame,
    *,
    T: int,
    options: OPFOptions | None = None,
    coupling_constraints: list[cp.Constraint] | None = None,
) -> OPFBuild:
    """
    Deprecated. Use build_opf_multistep(..., formulation='ac') instead.

    .. deprecated::
        build_acopf_multistep will be removed in a future release.
        Use build_opf_multistep(..., formulation='ac') instead.
    """
    warnings.warn(
        "build_acopf_multistep is deprecated and will be removed in a "
        "future release. "
        "Use build_opf_multistep(..., formulation='ac') instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return build_opf_multistep(
        case,
        df_P,
        df_Q,
        T=T,
        formulation="ac",
        options=options,
        coupling_constraints=coupling_constraints,
    )
