"""Map the matched SOCP relaxation's recovered primal into standalone AC."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Callable, Iterator

import cvxpy as cp
import numpy as np

from cvxopf._cvxpy_dispatch import sparse_dispatch_policy
from cvxopf._numerical_preparation import NumericalPreparation, clear_prepared_result
from cvxopf.results import extract_results
from cvxopf.socp_diagnostics import SOCPAuditTolerances, _storage_start_values, recover_socp_voltage
from cvxopf.storage_lossy import SimultaneousOperationError

if TYPE_CHECKING:
    from cvxopf.problem import OPFBuild, OPFOptions


class SOCPInitializer:
    """An opt-in donor recipe; construct a fresh donor for each AC solve."""

    def __init__(
        self, build: OPFBuild, builder: Callable[..., OPFBuild],
        options: OPFOptions, inputs: dict[str, Any],
    ) -> None:
        self._problem = build.prob
        self._assembly = build.temporal_assembly
        self._builder = builder
        self._inputs = inputs
        self._parameters = tuple((p, deepcopy(p.value)) for p in build.prob.parameters())
        preparation = options.numerical_preparation
        self._options = replace(
            options, loss_weight=1.0,
            numerical_preparation=NumericalPreparation(
                normalize_device_limits=preparation.normalize_device_limits,
                exact_fixed_boxes=preparation.exact_fixed_boxes,
            ),
        )

    @contextmanager
    def seed(self, build: OPFBuild, kwargs: dict[str, Any]) -> Iterator[None]:
        if build.prob is not self._problem:
            raise ValueError("SOCP initialization requires the original AC build, without extra constraints")
        if (kwargs.get("solver", cp.IPOPT) != cp.IPOPT or kwargs.get("nlp", True) is not True
                or kwargs.get("solver_path") is not None or kwargs.get("gp") or kwargs.get("qcp")):
            raise ValueError("SOCP initialization requires an IPOPT DNLP solve")
        if kwargs.get("warm_start", False) or kwargs.get("warm_start_init_point", "no") != "no":
            raise ValueError("SOCP initialization is a primal start; do not also request IPOPT warm start")
        # A donor or solver failure must not publish a seed or a previous result.
        clear_prepared_result(build, clear_variables=False)
        build._preparation_evidence = None
        try:
            if any(not np.array_equal(p.value, value) for p, value in self._parameters):
                raise ValueError(
                    "SOCP initialization requires unchanged problem parameters; rebuild with the new inputs"
                )
            self._assign(build, verbose=kwargs.get("verbose", False))
            yield
        except BaseException:
            clear_prepared_result(build)
            raise

    def _assign(self, build: OPFBuild, *, verbose: bool) -> None:
        with sparse_dispatch_policy(True):
            donor = self._builder(options=self._options, **deepcopy(self._inputs))
            donor.temporal_assembly = self._assembly
        try:
            donor.solve(solver=cp.CLARABEL, warm_start=False, verbose=verbose)
            recovered = recover_socp_voltage(donor, extract_results(donor))
        except (cp.error.SolverError, SimultaneousOperationError) as error:
            raise cp.error.SolverError(f"SOCP initialization failed before IPOPT: {error}") from error
        if not recovered["available"]:
            raise cp.error.SolverError(
                f"SOCP initialization found no usable donor ({donor.prob.status}): {recovered['reason']}"
            )
        # Recovery is a starting point, not an AC feasibility certificate.
        _assign_primal(build, recovered["candidate"], recovered["ac_audit"])


def _initial_energy(data, candidate, prefix):
    """Keep known inventory; use the donor only for free boundary values."""
    key = f"{prefix}_initial_soc"
    if not np.any(data[f"{prefix}_terminal_constraint"] == "cyclic"):
        return data[key]
    try:
        initial, violation = _storage_start_values(data, candidate, prefix)
    except (TypeError, ValueError) as exc:
        raise cp.error.SolverError(f"SOCP initialization has invalid {key}") from exc
    if np.any(violation > SOCPAuditTolerances().energy):
        raise cp.error.SolverError(f"SOCP initialization has invalid {key}")
    return initial


def _assign_primal(build: OPFBuild, candidate: dict[str, Any], network: dict[str, Any]) -> None:
    """Translate time-first engineering results and fill every physical leaf."""
    data = build.data
    base = data["baseMVA"]
    horizon = data.get("T", 1)
    multi = "T" in data
    shape = (horizon, data["nb"])
    vm = np.asarray(candidate["Vm"], dtype=float)
    va = np.asarray(candidate["Va_deg"], dtype=float)
    if vm.shape != (shape if multi else shape[1:]) or va.shape != vm.shape:
        raise cp.error.SolverError("SOCP initialization returned incompatible voltage shapes")
    mag, angle = vm.reshape(shape), np.deg2rad(va).reshape(shape)
    voltage = mag * np.exp(1j * angle)
    rows, cols = data["E"]
    terms = voltage[:, rows] * (data["Ybus"][rows, cols] * voltage[:, cols]).conj()
    if "P_vec" in build.variables:
        p_name, q_name = "P_vec", "Q_vec"
    else:
        dense = np.zeros((horizon, data["nb"], data["nb"]), dtype=complex)
        dense[:, rows, cols] = terms
        terms = dense
        p_name, q_name = "P", "Q"

    nodal = network["nodal_power_mva"] / base
    values = {"v": mag, "theta": angle, p_name: terms.real, q_name: terms.imag,
              "p": nodal.real, "q": nodal.imag}
    destinations = dict(build.variables)
    if data["nl"]:
        for end in ("from", "to"):
            power = network[f"branch_{end}_mva"] / base
            for kind, array in (("p", power.real), ("q", power.imag)):
                key = f"branch_{kind}_{end}_pu"
                values[key] = array
                destinations[key] = build.expressions[key]

    for key in build.variables.keys() - values.keys():
        if key not in candidate:
            raise cp.error.SolverError(f"SOCP initialization has no donor values for {key!r}")
        value = np.asarray(candidate[key], dtype=float)
        if key in {"Pg", "Qg"}:
            value = value / base
        values[key] = value if multi else value[np.newaxis, ...]

    assignments: list[tuple[cp.Variable, np.ndarray]] = []

    def stage(variable: cp.Variable, value: np.ndarray) -> None:
        if not np.isfinite(value).all() or value.size != variable.size:
            raise cp.error.SolverError(f"SOCP initialization has invalid values for {variable.name()!r}")
        value = value.reshape(variable.shape)
        projected = variable.project(value)
        if not np.allclose(projected, value, atol=1e-7, rtol=0):
            raise cp.error.SolverError(f"SOCP initialization is outside the bounds of {variable.name()!r}")
        assignments.append((variable, np.asarray(projected).copy()))

    for key, target in destinations.items():
        value = values[key]
        if value.shape[:1] != (horizon,):
            raise cp.error.SolverError(f"SOCP initialization has the wrong horizon for {key!r}")
        if not multi:
            stage(target, value[0])
        elif build.temporal_assembly == "stepwise":
            for variable, row in zip(target, value, strict=True):
                stage(variable, row)
        else:
            if key in {"soc", "ls_soc"}:
                prefix = "storage" if key == "soc" else "ls"
                value = np.vstack((_initial_energy(data, candidate, prefix), value))
            stage(target, value.reshape(len(value), -1).T)

    leaf_ids = {v.id for v in build.prob.variables()}
    if {v.id for v, _ in assignments} != leaf_ids or len(assignments) != len(leaf_ids):
        raise cp.error.SolverError("SOCP initialization does not cover the full AC variable layout")
    # Do not change any AC values until every channel has passed validation.
    for variable, value in assignments:
        variable.value = value
