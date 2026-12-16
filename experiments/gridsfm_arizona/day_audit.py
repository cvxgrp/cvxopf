"""Audit the Arizona day or week from the source network, not the builder's matrices."""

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
}

# A separate transcription of the plan, keyed by source generator, not bus.
# In particular, #40 and #75 share a bus but have independent inventories.
SHORT_MWH = {
    37: 164,
    40: 105,
    51: 100,
    57: 30,
    60: 25,
    63: 50,
    65: 1040,
    71: 400,
    73: 300,
    74: 360,
    75: 100,
    84: 20,
}
LONG_MWH = {**SHORT_MWH, 51: 400, 60: 100, 75: 400}


def _assign(build, primal):
    """Restore the actual point, including all auxiliaries, without projection."""
    variables = build.prob.variables()
    leaves = {v.name(): v for v in variables}
    if len(leaves) != len(variables) or leaves.keys() != primal.keys():
        raise ValueError("incomplete or ambiguous day point")
    leaf = 0.0
    values = {}
    for name, var in leaves.items():
        x = np.asarray(primal[name], dtype=float)
        if x.shape != var.shape or not np.isfinite(x).all():
            raise ValueError(f"invalid variable {name}")
        if var.bounds is not None:
            leaf = max(leaf, _box_error(x, *var.bounds))
        if var.attributes["nonneg"]:
            leaf = max(leaf, float(-x.min()))
        var.save_value(x)
        values[name] = x
    graph = np.max([_max_abs(c.violation()) for c in build.prob.constraints])
    return values, {"graph": float(graph), "leaf": leaf}


def _network(model, reactors, day, x, bus, gen, branch):
    """Compute complex terminal flows, shunt withdrawals and residuals in MVA."""
    base = model["baseMVA"]
    row = {int(k): i for i, k in enumerate(bus)}
    vm, va = x["v"], x["theta"]
    voltage = vm * np.exp(1j * va)
    # Reuse the independently checked source pi model for each column.
    hours = vm.shape[1]
    sf, st = (np.empty((len(branch), hours), complex) for _ in range(2))
    for hour in range(hours):
        f, t, cols, sf[:, hour], st[:, hour] = terminal_flows(
            model, bus, branch, voltage[:, hour]
        )
    balance = -(day["pd_mw"] + 1j * day["qd_mvar"]).T / base
    for i, k in enumerate(gen):
        g = model["gen"][k]
        balance[row[g["gen_bus"]]] += g["gen_status"] * (x["Pg"][i] + 1j * x["Qg"][i])
    for s in model["shunt"].values():
        i = row[s["shunt_bus"]]
        balance[i] -= s["status"] * complex(s["gs"], -s["bs"]) * vm[i] ** 2
    for key, bs in reactors.items():
        balance[row[key]] += 1j * bs * vm[row[key]] ** 2
    errors = []
    for end, idx, flow in (("from", f, sf), ("to", t, st)):
        np.add.at(balance, idx, -flow)
        errors.append(flow - x[f"branch_p_{end}_pu"] - 1j * x[f"branch_q_{end}_pu"])
    error = np.stack(errors)
    iface = model["interface"]["1"]
    signed = sf.real[[branch.index(k) for k in iface["branch_ids"]]].sum(axis=0)
    angles = va[f] - va[t]
    lo, hi = cols["angmin"][:, None], cols["angmax"][:, None]
    reference = [i for i, k in enumerate(bus) if model["bus"][k]["bus_type"] == 3]
    mva_pu = np.abs(np.stack((sf, st)))
    rate = cols["rate_a"][:, None]
    residuals = dict(
        balance_mw=base * _max_abs(balance.real),
        balance_mvar=base * _max_abs(balance.imag),
        terminal_mw=base * _max_abs(error.real),
        terminal_mvar=base * _max_abs(error.imag),
        voltage_pu=_box_error(
            vm, *(_field(model["bus"], bus, key)[:, None] for key in ("vmin", "vmax"))
        ),
        thermal_mva=base * max(0.0, float(np.max(mva_pu - rate))),
        interface_mw=base * max(0.0, _max_abs(signed) - iface["limit"]),
        angle_rad=_box_error(angles, lo, hi),
        reference_rad=_max_abs(va[reference]),
    )
    loading = mva_pu / rate
    end, line, hour = np.unravel_index(loading.argmax(), loading.shape)
    times = day["utc_start"]
    summary = dict(
        min_vm=float(vm.min()),
        max_vm=float(vm.max()),
        min_vm_utc_start=times[vm.argmin() % hours],
        max_vm_utc_start=times[vm.argmax() % hours],
        peak_loading_fraction=float(loading.max()),
        peak_loading_branch=branch[line],
        peak_loading_terminal=("from", "to")[end],
        peak_loading_utc_start=times[hour],
        angle_margin_deg=float(np.rad2deg(np.minimum(angles - lo, hi - angles).min())),
        interface_min_mw=base * float(signed.min()),
        interface_max_mw=base * float(signed.max()),
        interface_min_utc_start=times[signed.argmin()],
        interface_max_utc_start=times[signed.argmax()],
    )
    return residuals, summary, base * (sf + st).real.sum(axis=0), base * signed


def _capacity(arm, ids, *, eia):
    capacities = SHORT_MWH if arm == "short" else LONG_MWH
    if eia:
        # The two candidate sites are common to both arms; only #75 varies.
        capacities = {**capacities, 51: 60, 60: 100}
    return np.array([capacities[int(k)] for k in ids])[:, None]


def _ideal_energy(cap, e, mw, discharge):
    # Reconstruct once from the prescribed start, with no resets at midnight.
    # A sequence of small recurrence errors can otherwise hide large drift.
    return dict(
        epigraph_mw=_max_abs(discharge - np.maximum(mw, 0)),
        recurrence_mwh=_max_abs(np.diff(e, axis=1) + mw),
        trajectory_mwh=_max_abs(e[:, 1:] - (cap / 2 - np.cumsum(mw, axis=1))),
        energy_box_mwh=_box_error(e, 0, cap),
        endpoint_mwh=_max_abs(e[:, [0, -1]] - cap / 2),
        net_energy_mwh=_max_abs(mw.sum(axis=1)),
    )


def _lossy_energy(cap, e, mw, charge, discharge, *, cyclic):
    """Check one-hour intervals independently of the model's storage helpers."""
    retention = 0.98 ** (1 / 730)
    change = 0.95 * charge - discharge / 0.95
    conversion = 0.05 * charge + (1 / 0.95 - 1) * discharge
    standing = (1 - retention) * e[:, :-1]

    # The cyclic week chooses each battery's starting energy. Both policies
    # must return to their own starts after 168 hours, without daily resets.
    start = e[:, :1] if cyclic else cap / 2
    expected = np.empty_like(e)
    expected[:, :1] = start
    for t in range(mw.shape[1]):
        expected[:, t + 1] = retention * expected[:, t] + change[:, t]

    # Positive net injection exports energy. Close each inventory separately,
    # including the two devices on one bus whose errors could cancel.
    closure = e[:, -1] - e[:, 0] + (mw + conversion + standing).sum(axis=1)
    overlap = np.minimum(charge, discharge)
    residuals = dict(
        split_nonnegative_mw=max(0.0, float(-overlap.min())),
        split_mw=max(0.0, float(overlap.max())),
        recurrence_mwh=_max_abs(e[:, 1:] - retention * e[:, :-1] - change),
        trajectory_mwh=_max_abs(e[:, 1:] - expected[:, 1:]),
        energy_box_mwh=_box_error(e, 0, cap),
        endpoint_mwh=_max_abs(e[:, [0, -1]] - start),
        energy_closure_mwh=_max_abs(closure),
    )
    return residuals, {
        "battery_conversion_loss": conversion.sum(axis=0),
        "battery_self_discharge": standing.sum(axis=0),
    }


def _ranges(e):
    return [float(np.min(e)), float(np.max(e))]


def audit_day(
    arm,
    model,
    reactors,
    day,
    build,
    primal,
    objective,
    *,
    eia=False,
    throughput=False,
    lossy=False,
    cyclic=False,
):
    """Check every hour of one original or mapped primal. No solves or clipping."""
    if arm not in ("generator", "short", "long") or not math.isfinite(objective):
        raise ValueError("invalid day arm or objective")
    if cyclic and not lossy:
        raise ValueError("cyclic endpoints require lossy storage")
    if lossy and not throughput:
        raise ValueError("lossy storage requires throughput pricing")
    if throughput and not (eia and arm == "short"):
        raise ValueError("throughput pricing requires the short EIA week")
    x, residuals = _assign(build, primal)
    storage = arm != "generator"
    if ("E_mwh" in x) != storage or ("D_pu" in x) != storage:
        raise ValueError("arm and energy coordinates differ")
    bus, gen, branch = (sorted(model[k], key=int) for k in ("bus", "gen", "branch"))
    base = model["baseMVA"]
    units = model["gen"]
    fuels = np.array([units[k]["fuel_type"] or "unspecified" for k in gen])
    battery = fuels == "battery"
    solar = fuels == "solar"
    ids = [k for k, is_battery in zip(gen, battery, strict=True) if is_battery]
    if base != 100 or list(map(int, ids)) != sorted(SHORT_MWH):
        raise ValueError("unexpected system base or battery IDs")
    pg, qg = x["Pg"], x["Qg"]
    hours = pg.shape[-1]
    if hours != 24 and not (storage and hours == 168):
        raise ValueError("unexpected horizon for Arizona arm")
    if eia and hours != 168:
        raise ValueError("EIA sensitivity requires a storage week")
    if any(
        value.ndim != 2 or value.shape[1] != hours
        for k, value in x.items()
        if k != "E_mwh"
    ):
        raise ValueError("inconsistent time dimensions")
    for key, shape in (
        ("pd_mw", (hours, len(bus))),
        ("qd_mvar", (hours, len(bus))),
        ("solar_pu", (solar.sum(), hours)),
        ("utc_start", (hours,)),
    ):
        if np.shape(day[key]) != shape:
            raise ValueError(f"unexpected {key} dimensions")
    pmin, pmax = (
        np.repeat(_field(units, gen, key)[:, None], hours, axis=1)
        for key in ("pmin", "pmax")
    )
    pmax[solar] = day["solar_pu"]
    mw = base * pg[battery]
    charge_mw = np.maximum(-mw, 0)
    discharge_mw = np.maximum(mw, 0)
    battery_losses = {}
    limits = LIMITS.copy()
    if storage:
        if eia:
            # Override only the local MW box. Preserve GridSFM Q and bids.
            pmax[gen.index("51")] = 30 / base
        pmin[battery] = -pmax[battery]
        cap = _capacity(arm, ids, eia=eia)
        e = x["E_mwh"]
        if e.shape != (len(ids), hours + 1) or x["D_pu"].shape != mw.shape:
            raise ValueError("invalid energy or discharge coordinates")
        if lossy:
            # D is physical gross discharge, not an ideal cost epigraph.
            discharge_mw = base * x["D_pu"]
            charge_mw = base * (x["D_pu"] - pg[battery])
            energy, battery_losses = _lossy_energy(
                cap, e, mw, charge_mw, discharge_mw, cyclic=cyclic
            )
        else:
            energy = _ideal_energy(cap, e, mw, base * x["D_pu"])
        residuals.update(energy)
        limits.update(dict.fromkeys(energy, 1e-4))
        if lossy:
            limits["split_mw"] = 1e-3  # CVXOPF simultaneous-operation threshold
    residuals["pg_mw"] = base * _box_error(pg, pmin, pmax)
    residuals["qg_mvar"] = base * _box_error(
        qg, *(_field(units, gen, key)[:, None] for key in ("qmin", "qmax"))
    )
    network, summary, losses, interface = _network(
        model, reactors, day, x, bus, gen, branch
    )
    residuals.update(network)

    # Reprice every unit. The throughput fee applies to both gross flows,
    # even when a small simultaneous split is below the rejection threshold.
    costs = np.empty_like(pg)
    for i, k in enumerate(gen):
        if not (throughput and battery[i]):
            power = np.maximum(pg[i], 0) if storage and battery[i] else pg[i]
            costs[i] = np.polyval(units[k]["cost"], power)
    if throughput:
        costs[battery] = 0.01 * (charge_mw + discharge_mw)
    cost = math.fsum(costs.flat)
    graph_cost = float(build.prob.objective.value)
    if not math.isfinite(graph_cost) or not math.isfinite(cost):
        raise ValueError("nonfinite day cost")
    residuals["cost"] = max(abs(cost - objective), abs(cost - graph_cost))
    limits["cost"] = max(0.01, 1e-7 * abs(cost))
    if throughput:
        # The total generation bill allows dollar-scale error. Check the
        # battery term itself and its inclusion in each total to one cent.
        component = float(build.expressions["battery_throughput_cost"].value)
        battery_cost = math.fsum(costs[battery].flat)
        other = math.fsum(costs[~battery].flat)
        summary["battery_throughput_cost"] = battery_cost
        residuals["battery_throughput_cost"] = max(
            abs(battery_cost - part)
            for part in (component, objective - other, graph_cost - other)
        )
        limits["battery_throughput_cost"] = 0.01

    dispatch = {
        fuel: base * pg[fuels == fuel].sum(axis=0)
        for fuel in sorted(set(fuels.tolist()))
    }
    charge = charge_mw.sum(axis=0)
    discharge = discharge_mw.sum(axis=0)
    curtail = base * (pmax[solar] - pg[solar]).sum(axis=0)
    demand = day["pd_mw"].sum(axis=1)
    q = base * qg[battery]
    return dict(
        **summary,
        **{k + "_mwh": float(v.sum()) for k, v in battery_losses.items()},
        residuals=residuals,
        limits=limits,
        failed=[k for k, v in residuals.items() if not 0 <= v <= limits[k]],
        cost=cost,
        cost_by_generator={k: float(costs[i].sum()) for i, k in enumerate(gen)},
        demand_mwh=float(demand.sum()),
        dispatch_mwh={k: float(v.sum()) for k, v in dispatch.items()},
        branch_loss_mwh=float(losses.sum()),
        solar_dispatched_mwh=float(dispatch["solar"].sum()),
        solar_curtailed_mwh=float(curtail.sum()),
        battery_charge_mwh=float(charge.sum()),
        battery_discharge_mwh=float(discharge.sum()),
        battery_net_mwh=float(mw.sum()),
        battery_energy_range_mwh={k: _ranges(x["E_mwh"][i]) for i, k in enumerate(ids)}
        if storage
        else None,
        fleet_energy_range_mwh=_ranges(x["E_mwh"].sum(axis=0)) if storage else None,
        battery_q_mvar_by_gen={k: q[i].tolist() for i, k in enumerate(ids)},
        hourly=dict(
            **{k + "_mw": v.tolist() for k, v in battery_losses.items()},
            utc_start=list(day["utc_start"]),
            cost=costs.sum(axis=0).tolist(),
            demand_mw=demand.tolist(),
            dispatch_mw={k: v.tolist() for k, v in dispatch.items()},
            branch_loss_mw=losses.tolist(),
            solar_curtailed_mw=curtail.tolist(),
            battery_charge_mw=charge.tolist(),
            battery_discharge_mw=discharge.tolist(),
            generation_q_mvar=(base * qg.sum(axis=0)).tolist(),
            battery_q_mvar=q.sum(axis=0).tolist(),
            interface_mw=interface.tolist(),
        ),
    )
