"""Replay the published Arizona 16h AC point without calling an optimizer."""

import math

import numpy as np

from .adapter import build_case


def _max_abs(x):
    return float(np.max(np.abs(x)))


def _require_at_most(label, value, limit):
    if not math.isfinite(value) or value > limit:
        raise ValueError(f"{label}: {value!r} exceeds {limit}")


def _field(table, ids, name):
    values = np.array([table[key][name] for key in ids], dtype=float)
    if not np.isfinite(values).all():
        raise ValueError(f"nonfinite {name} in AC point")
    return values


def _box_error(values, lower, upper):
    return max(0.0, float(np.max(lower - values)), float(np.max(values - upper)))


def _stored_flow_balances(model, sol, bus_ids, reactors):
    """Supply minus withdrawals, shunts, and outgoing terminal flows, in MVA."""
    vm2 = {int(k): sol["bus"][k]["vm"] ** 2 for k in bus_ids}
    residual = dict.fromkeys(vm2, 0j)
    for key, g in model["gen"].items():
        values = sol["gen"][key]
        residual[g["gen_bus"]] += g["gen_status"] * complex(values["pg"], values["qg"])
    for load in model["load"].values():
        residual[load["load_bus"]] -= load["status"] * complex(load["pd"], load["qd"])
    for shunt in model["shunt"].values():
        bus = shunt["shunt_bus"]
        residual[bus] -= shunt["status"] * complex(shunt["gs"], -shunt["bs"]) * vm2[bus]
    for key, br in model["branch"].items():
        flow = sol["branch"][key]
        residual[br["f_bus"]] -= complex(flow["pf"], flow["qf"])
        residual[br["t_bus"]] -= complex(flow["pt"], flow["qt"])
    base = model["baseMVA"]
    raw = np.array([residual[int(k)] * base for k in bus_ids])
    for bus, bs in reactors.items():
        residual[bus] += 1j * bs * vm2[bus]
    corrected = np.array([residual[int(k)] * base for k in bus_ids])
    # With just the serialized equipment, exactly these external buses have
    # a Q discrepancy exceeding 0.01 MVAr. This is an independent negative
    # control; the AC point is not used to estimate the reactor coefficients.
    discrepant = {
        k: float(q) for k, q in zip(bus_ids, raw.imag, strict=True) if abs(q) > 0.01
    }
    expected = {74, 102, 154, 226, 367, 724}
    if {int(k) for k in discrepant} != expected or set(reactors) != expected:
        raise ValueError(
            "raw Q discrepancies or reconstructed reactors differ from six buses"
        )
    _require_at_most("stored-flow P balance (MW)", _max_abs(corrected.real), 1e-6)
    _require_at_most(
        "corrected stored-flow Q balance (MVAr)", _max_abs(corrected.imag), 1e-5
    )
    return {
        "max_p_mw": _max_abs(corrected.real),
        "raw_max_q_mvar": _max_abs(raw.imag),
        "raw_q_mvar_by_bus": discrepant,
        "corrected_max_q_mvar": _max_abs(corrected.imag),
    }


def _assign_graph(build, values):
    """Set unprojected coordinates; CVXPY's leaves can carry explicit bounds."""
    leaves = {var.name(): var for var in build.prob.variables()}
    if set(leaves) != set(values):
        raise ValueError(f"unexpected AC variable names: {set(leaves) ^ set(values)}")
    leaf_bound_error = 0.0
    for name, leaf in leaves.items():
        value = values[name]
        if value.shape != leaf.shape or not np.isfinite(value).all():
            raise ValueError(f"wrong shape or nonfinite value for {name}")
        if leaf.bounds is not None:
            lo, hi = leaf.bounds
            leaf_bound_error = max(
                leaf_bound_error, float(np.max(lo - value)), float(np.max(value - hi))
            )
        # Unlike project_and_assign(), save_value() leaves small discrepancies
        # at bounds visible in both the objective and the residual checks.
        leaf.save_value(value)
    errors = [_max_abs(c.violation()) for c in build.prob.constraints]
    # No mixed-unit tolerance is used for physical reporting below; this
    # check additionally exercises every row of the assembled CVXPY graph.
    constraint_error = float(np.max(errors))
    _require_at_most("CVXOPF explicit constraint", constraint_error, 5e-7)
    _require_at_most("CVXOPF leaf bound", leaf_bound_error, 5e-7)
    return {
        "constraint_count": len(errors),
        "max_constraint_violation": constraint_error,
        "max_leaf_bound_violation": leaf_bound_error,
    }


def terminal_flows(model, bus_ids, branch_ids, voltage):
    # An independent check on each branch's original split-pi data. This
    # tests phase convention, transformers, and the sign at the receiving end.
    br = model["branch"]
    bus_row = {int(k): n for n, k in enumerate(bus_ids)}
    f, t = (
        np.array([bus_row[br[k][end]] for k in branch_ids])
        for end in ("f_bus", "t_bus")
    )
    cols = {
        name: _field(br, branch_ids, name)
        for name in (
            "br_r",
            "br_x",
            "tap",
            "shift",
            "g_fr",
            "b_fr",
            "g_to",
            "b_to",
            "rate_a",
            "angmin",
            "angmax",
        )
    }
    y = 1 / (cols["br_r"] + 1j * cols["br_x"])
    tap = cols["tap"] * np.exp(1j * cols["shift"])
    yf = (y + cols["g_fr"] + 1j * cols["b_fr"]) / abs(tap) ** 2
    yt = y + cols["g_to"] + 1j * cols["b_to"]
    sf = voltage[f] * np.conj(yf * voltage[f] - y * voltage[t] / np.conj(tap))
    st = voltage[t] * np.conj(yt * voltage[t] - y * voltage[f] / tap)
    return f, t, cols, sf, st


def replay(model: dict, ac: dict, reactors: dict[int, float]) -> dict:
    """Check the released solution against the corrected build and source equations."""
    build = build_case(model, reactors)
    sol = ac["solution"]
    base = float(model["baseMVA"])
    if not sol["per_unit"] or sol["baseMVA"] != base:
        raise ValueError("AC result uses a different unit system from the model")
    for table in ("bus", "gen", "branch"):
        if sol[table].keys() != model[table].keys():
            raise ValueError(f"AC result and model have different {table} IDs")
    bus_ids, gen_ids, branch_ids = (
        sorted(model[table], key=int) for table in ("bus", "gen", "branch")
    )
    vm, va = (_field(sol["bus"], bus_ids, name) for name in ("vm", "va"))
    pg, qg = (_field(sol["gen"], gen_ids, name) for name in ("pg", "qg"))
    pf, qf, pt, qt = (
        _field(sol["branch"], branch_ids, name) for name in ("pf", "qf", "pt", "qt")
    )
    balance = _stored_flow_balances(model, sol, bus_ids, reactors)

    # Bind the voltage-derived sparse Ybus products and nodal injections.
    # Bind branch variables to *published* powers, so the graph checks four
    # independent terminal equations rather than comparing them to themselves.
    voltage = vm * np.exp(1j * va)
    i, j = build.data["E"]
    ybus = build.data["Ybus"]
    terms = voltage[i] * np.conj(ybus[i, j] * voltage[j])
    net = voltage * np.conj(ybus @ voltage)
    # With shunts in Ybus, the independent device-side balance is Pg/Qg
    # minus fixed loads. Report it in physical units as well as checking
    # the actual CVXPY constraints below.
    injections = build.data["Cg"] @ (pg + 1j * qg) - (
        build.data["Pd"] + 1j * build.data["Qd"]
    )
    mismatch = base * (injections - net)
    for part, name in (
        (mismatch.real, "ybus_max_p_mw"),
        (mismatch.imag, "ybus_max_q_mvar"),
    ):
        balance[name] = _max_abs(part)
        _require_at_most(name, balance[name], 3e-5)
    graph = _assign_graph(
        build,
        {
            "theta": va[:, None],
            "v": vm[:, None],
            "Pg": pg,
            "Qg": qg,
            "P_vec": terms.real,
            "Q_vec": terms.imag,
            "p": net.real,
            "q": net.imag,
            "branch_p_from_pu": pf,
            "branch_q_from_pu": qf,
            "branch_p_to_pu": pt,
            "branch_q_to_pu": qt,
        },
    )

    f, t, cols, sf, st = terminal_flows(model, bus_ids, branch_ids, voltage)
    p_error = base * max(_max_abs(sf.real - pf), _max_abs(st.real - pt))
    q_error = base * max(_max_abs(sf.imag - qf), _max_abs(st.imag - qt))
    _require_at_most("voltage-derived branch P (MW)", p_error, 2e-5)
    _require_at_most("voltage-derived branch Q (MVAr)", q_error, 2e-5)

    # Check the cost from native polynomials in pu, independently of the
    # adapter's conversion to MW and CVXOPF's assembled objective.
    costs = [
        np.polyval(model["gen"][k]["cost"], p) for k, p in zip(gen_ids, pg, strict=True)
    ]
    published = float(ac["objective"])
    source_cost = math.fsum(costs)
    graph_cost = float(build.prob.objective.value)
    cost_error = _max_abs(costs - _field(sol["gen"], gen_ids, "pg_cost"))
    for label, error in (
        ("per-unit cost", abs(source_cost - published)),
        ("CVXOPF cost", abs(graph_cost - published)),
        ("generator cost", cost_error),
    ):
        _require_at_most(label, error, 1e-6)

    angles = va[f] - va[t]
    iface = model["interface"]["1"]
    interface_p = math.fsum(sol["branch"][k]["pf"] for k in iface["branch_ids"])
    _require_at_most(
        "angle expression",
        _max_abs(build.expressions["gridsfm_angle_difference_rad"].value - angles),
        1e-12,
    )
    _require_at_most(
        "interface expression",
        abs(
            float(build.expressions["gridsfm_interface_p_from_pu"].value) - interface_p
        ),
        1e-12,
    )
    angle_margin = float(
        np.min(np.minimum(angles - cols["angmin"], cols["angmax"] - angles))
    )
    loading = np.maximum(np.hypot(pf, qf), np.hypot(pt, qt)) / cols["rate_a"]
    _require_at_most("branch angle violation (rad)", -angle_margin, 1e-7)
    _require_at_most("branch loading", float(loading.max()), 1 + 1e-7)
    _require_at_most(
        "absolute interface flow (pu)", abs(interface_p), iface["limit"] + 1e-7
    )
    # These are measured in the source's physical units, not inferred from
    # whether a leaf or an explicit CVXPY inequality happened to bind.
    bounds = {}
    for key, values, rows, ids, lo, hi, scale, limit in (
        (
            "max_voltage_bound_error_pu",
            vm,
            model["bus"],
            bus_ids,
            "vmin",
            "vmax",
            1,
            1e-8,
        ),
        (
            "max_pg_bound_error_mw",
            pg,
            model["gen"],
            gen_ids,
            "pmin",
            "pmax",
            base,
            5e-5,
        ),
        (
            "max_qg_bound_error_mvar",
            qg,
            model["gen"],
            gen_ids,
            "qmin",
            "qmax",
            base,
            5e-5,
        ),
    ):
        error = scale * _box_error(values, _field(rows, ids, lo), _field(rows, ids, hi))
        _require_at_most(key, error, limit)
        bounds[key] = error
    return {
        "source_case": {
            "buses": len(bus_ids),
            "generators": len(gen_ids),
            "branches": len(branch_ids),
            "serialized_shunts": len(model["shunt"]),
            "additional_shunts_reported_by_producer": ac["n_shunts"],
            "termination_status_reported_by_producer": ac["termination_status"],
            "relaxation_reported_by_producer": ac["relaxation_label"],
        },
        "objective": {
            "published": published,
            "source_polynomials": source_cost,
            "cvxopf": graph_cost,
            "max_per_generator_cost_error": cost_error,
        },
        "balances": balance,
        "terminal_physics": {"max_p_error_mw": p_error, "max_q_error_mvar": q_error},
        "operating_limits": {
            **bounds,
            "max_thermal_loading_fraction": float(loading.max()),
            "max_absolute_angle_deg": float(np.rad2deg(_max_abs(angles))),
            "min_angle_margin_deg": float(np.rad2deg(angle_margin)),
            "interface_flow_mw": base * interface_p,
            "interface_limit_mw": base * iface["limit"],
        },
        "cvxopf_graph": graph,
    }
