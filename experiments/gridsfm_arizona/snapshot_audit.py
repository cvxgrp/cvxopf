"""Check a saved AC primal against source equations and the original CVXPY graph."""

import math

import numpy as np

from .replay import _box_error, _field, _max_abs, terminal_flows

LIMITS = {
    "balance_mw": 1e-4,
    "balance_mvar": 1e-4,
    "terminal_mw": 1e-4,
    "terminal_mvar": 1e-4,
    "pg_mw": 1e-4,
    "qg_mvar": 1e-4,
    "thermal_mva": 1e-4,
    "interface_mw": 1e-4,
    "voltage_pu": 1e-6,
    "angle_rad": 1e-6,
    "reference_rad": 1e-6,
    "graph": 1e-6,
    "leaf": 1e-6,
    "cost_per_hour": 1e-6,
}


def audit(model, reactors, build, primal, objective):
    """Use terminal pi equations, not solver flows, for balance and ratings."""
    leaves = {v.name(): v for v in build.prob.variables()}
    if leaves.keys() != primal.keys() or not math.isfinite(objective):
        raise ValueError("incomplete AC point or nonfinite objective")
    leaf_error = 0.0
    for name, var in leaves.items():
        x = np.asarray(primal[name], dtype=float)
        if x.shape != var.shape or not np.isfinite(x).all():
            raise ValueError(f"invalid variable {name}")
        var.save_value(x)  # Never project onto bounds before auditing.
        if var.bounds is not None:
            leaf_error = max(leaf_error, _box_error(x, *var.bounds))
    values = {k: v.value.ravel() for k, v in leaves.items()}
    vm, va, pg, qg = (values[k] for k in ("v", "theta", "Pg", "Qg"))
    bus, gen, branch = (sorted(model[k], key=int) for k in ("bus", "gen", "branch"))
    row = {int(k): i for i, k in enumerate(bus)}
    base = model["baseMVA"]
    f, t, cols, sf, st = terminal_flows(model, bus, branch, vm * np.exp(1j * va))
    errors = []
    balance = np.zeros(len(bus), dtype=complex)
    for end, index, flow in (("from", f, sf), ("to", t, st)):
        np.add.at(balance, index, -flow)
        errors.append(
            base
            * (flow - values[f"branch_p_{end}_pu"] - 1j * values[f"branch_q_{end}_pu"])
        )
    error = np.concatenate(errors)
    costs = []
    dispatch = {}
    for k, p, q in zip(gen, pg, qg, strict=True):
        g = model["gen"][k]
        balance[row[g["gen_bus"]]] += g["gen_status"] * complex(p, q)
        costs.append(np.polyval(g["cost"], p))
        fuel = g["fuel_type"] or "unspecified"
        dispatch[fuel] = dispatch.get(fuel, 0.0) + base * p
    for d in model["load"].values():
        balance[row[d["load_bus"]]] -= d["status"] * complex(d["pd"], d["qd"])
    for s in model["shunt"].values():
        i = row[s["shunt_bus"]]
        balance[i] -= s["status"] * complex(s["gs"], -s["bs"]) * vm[i] ** 2
    for key, bs in reactors.items():
        balance[row[key]] += 1j * bs * vm[row[key]] ** 2

    def box(group, keys, x, lower, upper):
        return _box_error(x, _field(group, keys, lower), _field(group, keys, upper))

    angles = va[f] - va[t]
    rating = cols["rate_a"]
    loading = np.maximum(abs(sf), abs(st))
    iface = model["interface"]["1"]
    signed = math.fsum(sf[branch.index(k)].real for k in iface["branch_ids"])
    cost = math.fsum(costs)
    reference = [row[int(k)] for k in bus if model["bus"][k]["bus_type"] == 3]
    residuals = dict(
        balance_mw=base * _max_abs(balance.real),
        balance_mvar=base * _max_abs(balance.imag),
        terminal_mw=_max_abs(error.real),
        terminal_mvar=_max_abs(error.imag),
        pg_mw=base * box(model["gen"], gen, pg, "pmin", "pmax"),
        qg_mvar=base * box(model["gen"], gen, qg, "qmin", "qmax"),
        voltage_pu=box(model["bus"], bus, vm, "vmin", "vmax"),
        thermal_mva=base * max(0.0, np.max(loading - rating)),
        interface_mw=base * max(0.0, abs(signed) - iface["limit"]),
        angle_rad=_box_error(angles, cols["angmin"], cols["angmax"]),
        reference_rad=_max_abs(va[reference]),
        graph=float(np.max([_max_abs(c.violation()) for c in build.prob.constraints])),
        leaf=leaf_error,
        cost_per_hour=max(
            abs(cost - objective), abs(cost - build.prob.objective.value)
        ),
    )
    return dict(
        residuals=residuals,
        failed=[k for k, v in residuals.items() if not 0 <= v <= LIMITS[k]],
        cost_per_hour=cost,
        generation_mw=base * sum(pg),
        dispatch_mw=dispatch,
        branch_loss_mw=base * np.sum(sf.real + st.real),
        interface_mw=base * signed,
        peak_loading_fraction=np.max(loading / rating),
        angle_margin_deg=np.rad2deg(
            np.min(np.minimum(angles - cols["angmin"], cols["angmax"] - angles))
        ),
        min_vm=vm.min(),
        max_vm=vm.max(),
    )
