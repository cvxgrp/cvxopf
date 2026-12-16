"""Map the pinned 4 p.m. Arizona PowerModels snapshot to CVXOPF.

This is an experiment adapter, not a general PowerModels importer. The caller
verifies the source files and supplies the separately reconstructed reactors.
Building the case neither solves it nor uses the published AC point as a start.
"""

from dataclasses import replace
from typing import Any

import cvxpy as cp
import numpy as np

from cvxopf import OPFBuild, OPFOptions, build_opf


def _rows(model: dict[str, Any], table: str) -> list[dict[str, Any]]:
    """PowerModels JSON is keyed by stringified IDs; preserve *numeric* order."""
    return sorted(model[table].values(), key=lambda row: row["index"])


def matpower_case(model: dict[str, Any], reactors: dict[int, float]) -> dict:
    """Convert without mutating the model. Reactor inputs are added Bs in p.u.

    Keys in `reactors` are external bus IDs; negative susceptance absorbs
    reactive power. An empty mapping gives the uncorrected comparison case.
    Buses, generators and branches are in ascending source-index order.
    """
    if model["per_unit"] is not True or any(
        model[key] for key in ("dcline", "storage", "switch")
    ):
        raise ValueError("expected the per-unit Arizona AC-only snapshot")
    base = float(model["baseMVA"])
    buses = _rows(model, "bus")
    branches = _rows(model, "branch")
    generators = _rows(model, "gen")
    bus_row = {row["bus_i"]: i for i, row in enumerate(buses)}

    # MATPOWER bus rows use MW/MVAr for loads and for shunts at 1 p.u.
    # GridSFM keeps both in separate tables; bus.pd and bus.qd are placeholders.
    bus = np.array(
        [
            [
                r["bus_i"],
                r["bus_type"],
                0,
                0,
                0,
                0,
                r["area"],
                r["vm"],
                np.rad2deg(r["va"]),
                r["base_kv"],
                r["zone"],
                r["vmax"],
                r["vmin"],
            ]
            for r in buses
        ],
        dtype=float,
    )
    for load in _rows(model, "load"):
        if load["status"]:
            bus[bus_row[load["load_bus"]], 2:4] += base * np.array(
                [load["pd"], load["qd"]]
            )
    for shunt in _rows(model, "shunt"):
        if shunt["status"]:
            bus[bus_row[shunt["shunt_bus"]], 4:6] += base * np.array(
                [shunt["gs"], shunt["bs"]]
            )
    for bus_id, bs in reactors.items():
        if bus_id not in bus_row or not np.isfinite(bs) or bs >= 0:
            raise ValueError(f"invalid reconstructed reactor at bus {bus_id}: {bs}")
        bus[bus_row[bus_id], 5] += base * bs

    # CVXOPF splits BR_B equally between the terminals and uses the fixed
    # MATPOWER TAP/SHIFT, so the source branch ends must admit that model.
    branch = np.empty((len(branches), 13))
    for i, r in enumerate(branches):
        if r["g_fr"] != 0 or r["g_to"] != 0 or r["b_fr"] != r["b_to"]:
            raise ValueError(f"unsupported terminal shunts on branch {r['index']}")
        branch[i] = [
            r["f_bus"],
            r["t_bus"],
            r["br_r"],
            r["br_x"],
            r["b_fr"] + r["b_to"],
            base * r["rate_a"],
            base * r["rate_b"],
            base * r["rate_c"],
            r["tap"],
            np.rad2deg(r["shift"]),
            r["br_status"],
            np.rad2deg(r["angmin"]),
            np.rad2deg(r["angmax"]),
        ]

    gen = np.zeros((len(generators), 21))
    gencost = np.zeros((len(generators), 7))
    for i, g in enumerate(generators):
        gen[i, :10] = [
            g["gen_bus"],
            base * g["pg"],
            base * g["qg"],
            base * g["qmax"],
            base * g["qmin"],
            g["vg"],
            g["mbase"],
            g["gen_status"],
            base * g["pmax"],
            base * g["pmin"],
        ]
        if g["model"] != 2 or g["ncost"] != len(g["cost"]) or len(g["cost"]) > 3:
            raise ValueError(f"unsupported polynomial on generator {g['index']}")
        # The empty polynomial represents identically zero cost. All other
        # coefficients multiply powers of Pg in p.u.; MATPOWER uses Pg in MW.
        coeff = g["cost"] or [0.0]
        n = len(coeff)
        gencost[i, :4] = [2, g["startup"], g["shutdown"], n]
        gencost[i, 4 : 4 + n] = np.asarray(coeff) / base ** np.arange(n - 1, -1, -1)

    return {
        "baseMVA": base,
        "bus": bus,
        "branch": branch,
        "gen": gen,
        "gencost": gencost,
    }


def add_network_limits(build: OPFBuild, model: dict[str, Any]) -> OPFBuild:
    """Apply the Arizona angle and signed interface limits independently per hour."""
    branches = _rows(model, "branch")
    branch_row = {row["index"]: i for i, row in enumerate(branches)}
    bus_row = {row["bus_i"]: i for i, row in enumerate(_rows(model, "bus"))}
    # Standard PowerModels AC OPF bounds the raw from-minus-to voltage angle.
    # MATPOWER columns retain the degree values but the CVXOPF graph needs the
    # rows explicitly. All branches are in service in the published snapshot.
    if not all(r["br_status"] == 1 for r in branches):
        raise ValueError("Arizona angle overlay expects all branches in service")
    theta = build.variables["theta"]
    lo = np.array([r["angmin"] for r in branches])
    hi = np.array([r["angmax"] for r in branches])
    if build.temporal_assembly == "vectorized":
        lo, hi = lo[:, None], hi[:, None]
    else:
        theta = theta[:, 0]
    angle = (
        theta[[bus_row[r["f_bus"]] for r in branches]]
        - theta[[bus_row[r["t_bus"]] for r in branches]]
    )
    # GridSFM's L0 interface row sums signed *from-end* real powers over its
    # eight listed branches, with no reorientation and no scaling in MW.
    if len(model["interface"]) != 1:
        raise ValueError("expected the single Arizona interface")
    iface = next(iter(model["interface"].values()))
    members = [branch_row[int(k)] for k in iface["branch_ids"]]
    interface = cp.sum(build.expressions["branch_p_from_pu"][members], axis=0)
    constraints = [
        angle >= lo,
        angle <= hi,
        interface >= -iface["limit"],
        interface <= iface["limit"],
    ]
    return replace(
        build,
        prob=cp.Problem(build.prob.objective, [*build.prob.constraints, *constraints]),
        expressions={
            **build.expressions,
            "gridsfm_angle_difference_rad": angle,
            "gridsfm_interface_p_from_pu": interface,
        },
    )


def build_case(model: dict[str, Any], reactors: dict[int, float]) -> OPFBuild:
    """Build one snapshot. Angles use radians, voltage and powers are per unit."""
    build = build_opf(
        matpower_case(model, reactors),
        formulation="ac",
        options=OPFOptions(enforce_vset=False, enforce_branch_limits=True),
    )
    return add_network_limits(build, model)
