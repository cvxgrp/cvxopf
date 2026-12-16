"""Replay econ_001, matched wide64 controls and direct AC without any solves.

One row per starting point and policy. Total time estimates add the historical
prefix once to measured correction wall, including the separate fourth call
where applicable. Each prefix includes a single SOCP initializer.
"""

import json
import sys

import numpy as np
from cvxopf import build_opf_multistep

from ..adaptive import report as audit
from ..correction.method import POWER, voltage
from . import batch, economics, fourth, seed
from .geometry_report import STATUSES, metrics


def read(path):
    return json.loads(path.read_text())


def network(case, v):
    """Direct terminal currents including taps, charging and bus shunts."""
    base = case["baseMVA"]
    buses = case["bus"]
    idx = {int(bus): i for i, bus in enumerate(buses[:, 0])}
    power = (buses[:, 4] - 1j * buses[:, 5]) * abs(v) ** 2
    losses = power.real.sum(axis=1)
    excess = np.zeros((2, len(v)))
    for line in case["branch"]:
        if not line[10]:
            continue
        i, j = idx[line[0]], idx[line[1]]
        tap = (line[8] or 1.0) * np.exp(1j * np.deg2rad(line[9]))
        f, t = v[:, i] / tap, v[:, j]
        y = 1 / complex(line[2], line[3])
        current = y * (f - t)
        losses += base * y.real * abs(f - t) ** 2
        for side, (bus, u, amps) in enumerate(((i, f, current), (j, t, -current))):
            s = base * u * (amps + 0.5j * line[4] * u).conj()
            power[:, bus] += s
            if line[5] > 0:
                excess[side] = np.maximum(excess[side], abs(s) - line[5])
    return power, excess, losses


def direct(kw, point, evidence):
    """Cross-check the physical audit independently of the CVXOPF network."""
    case = kw["case"]
    idx = {int(bus): i for i, bus in enumerate(case["bus"][:, 0])}
    balance, excess, _ = network(case, voltage(point))
    for group, p, q in (
        ("generators", "Pg", "Qg"),
        ("storage", "b", "b_q"),
        ("nondispatchable", "p_nd", "q_nd"),
    ):
        injection = np.asarray(point[p]) + 1j * np.asarray(point[q])
        for j, unit in enumerate(kw[group]):
            balance[:, idx[unit.bus]] -= injection[:, j]
    shed = np.asarray(point["load_shed_fraction"])
    ens = 0.0
    for j, load in enumerate(kw["loads"]):
        demand = (
            kw["df_load_p"][load.device_id].to_numpy()
            + 1j * kw["df_load_q"][load.device_id].to_numpy()
        )
        balance[:, idx[load.bus]] += demand * (1 - shed[:, j])
        ens += kw["delta"] * demand.real @ shed[:, j]
    for key, values in (
        ("p_balance", abs(balance.real).max(axis=1)),
        ("q_balance", abs(balance.imag).max(axis=1)),
        ("branch_from", excess[0]),
        ("branch_to", excess[1]),
    ):
        audit.match(values, evidence["residuals"][key]["by_interval"])
    pg = np.asarray(point["Pg"])
    a, b, c = case["gencost"][:, 4:7].T
    (battery,) = kw["storage"]
    audit.match(ens, evidence["ens_mwh"])
    audit.match(
        dict(
            generator_cost=kw["delta"] * ((a * pg + b) * pg + c).sum(),
            storage_cost=kw["delta"] * battery.aging_weight * np.abs(point["b"]).sum(),
            load_shedding_cost=1e4 * ens,
        ),
        evidence["components"],
    )


def economic_step(build, kw, step, center, policy):
    """Check each tangent's price and omitted aggregate MW, not just its endpoint."""
    point = step["candidate"]
    d = voltage(point) - voltage(center)
    actual = max(abs(d.real).max(), abs(d.imag).max())
    audit.match(actual, step["max_step"])
    if actual > step["radius"] + 1e-7 or abs(d[:, build.data["ref"]].imag).max() > 1e-7:
        raise ValueError("Wrong box or reference")
    result = audit.checked(build, kw, point, step["audit"])
    direct(kw, point, result)
    _, _, omitted = network(kw["case"], d)
    audit.match(omitted, step["omitted_mw"])
    objective = result["cost"]
    price = None
    if policy == "loss":
        a, b = kw["case"]["gencost"][:, 4:6].T
        price = np.median(2 * a * np.asarray(center["Pg"]) + b, axis=1)
        objective += kw["delta"] * price @ omitted
    audit.match(price, step["price"])
    audit.match(objective, step["objective"])
    if step["outcome"] != ("passed" if result["passed"] else "miss"):
        raise ValueError("Inconsistent physical gate")


def load(run, key, src, build, kw):
    row = read(batch.record(batch.RESULTS / run, key))
    batch.validate(row, key, src)
    audit.checked(build, kw, src["origin"], row["initial"])
    clocks = [row["setup_s"]]
    for step in row["steps"]:
        clocks.extend([step["build_s"], step["solve_s"]])
        status = step["native"]["status"]
        if step["outcome"] == "solver_failure":
            if (
                "candidate" in step
                or step["status"] is not None
                or status not in ("NumericalError", "InsufficientProgress")
                or status not in step["exception"]
            ):
                raise ValueError("Inconsistent failure evidence")
        else:
            if "exception" in step or step["status"] != STATUSES[status]:
                raise ValueError("Inconsistent solver status")
            clocks.append(step["audit_s"])
    if min(clocks) < 0 or not 0 < sum(clocks) <= row["wall_s"] < np.inf:
        raise ValueError("Omitted attempt time")
    return row["steps"], row["wall_s"]


def replay(build, kw, case, n, src, policy):
    prox = policy == "proximity"
    run = ("trust_002" if n else "trust_003") if prox else "econ_001"
    key = (case, n, "wide64" if prox else policy)
    steps, wall = load(run, key, src, build, kw)
    limit = 3 if prox else economics.CAP
    if prox and not n and case == "case30_ramp":
        # The sole three-call miss has its own charged follow-up, not a rerun.
        if len(steps) != 3 or steps[-1]["outcome"] != "miss":
            raise ValueError("Missing three-call miss")
        extra, extra_wall = load("trust_004", (case, n, "fourth"), src, build, kw)
        steps += extra
        wall += extra_wall
        limit = 4
    center = origin = src["origin"]
    for i, step in enumerate(steps):
        if (step["center"], step["radius"]) != (i, 0.064):
            raise ValueError("Changed center or box")
        if step["outcome"] != "solver_failure":
            if prox:
                result, _ = audit.check_step(build, kw, step, center, origin, 0.064)
                direct(kw, step["candidate"], result)
            else:
                economic_step(build, kw, step, center, policy)
            center = step["candidate"]
        again = step["outcome"] == "miss" and i + 1 < limit
        if again != (i + 1 < len(steps)):
            raise ValueError("Wrong stopping point")
    return steps, wall


def report():
    base, starts, refs = seed.all_starts()
    expected = economics.settings(base, starts)
    archived = read(batch.RESULTS / "econ_001/setup.json")
    # Match sources and inputs, not the reporting checkout or host.
    for setup in (archived, expected):
        execution = setup["base"]["execution"]
        setup["base"]["execution"] = {
            k: execution[k] for k in ("sources", "model_sha256", "inputs")
        }
    if archived != expected:
        raise ValueError("Changed economic setup")
    prev = read(batch.RESULTS / "trust_004/setup.json")["policy"]["previous"]
    if prev != batch.fingerprint(fourth.PREVIOUS):
        raise ValueError("Changed continuation source")
    rows = []
    for case in batch.history.CASES:
        kw = batch.history.fixture(case)
        build = build_opf_multistep(**kw)
        ref = refs[case]
        ip = read(batch.history.SOURCE / f"{case}_ipopt.json")
        ip_point = ip["candidate"]
        direct(kw, ip_point, audit.checked(build, kw, ip_point, ip["audit"]))
        seed_record = read(seed.SEED / f"{case}.json")
        info = seed_record["info"]
        if (
            not info["relaxation_passed"]
            or info["ac_feasible"]
            or info["exact_products"]
        ):
            raise ValueError("Unexpected seed evidence")
        direct(kw, info["point"], info["audit"])
        for n in (0, *batch.history.BUDGETS):
            src = starts[case, n]
            for policy in ("proximity", *economics.POLICIES):
                steps, wall = replay(build, kw, case, n, src, policy)
                stats = metrics(steps, wall, ref["cost"])
                ok = stats["outcome"] == "passed"
                total = src["initial_s"] + wall
                row = dict(
                    case=case,
                    budget=n,
                    selected=src["call"],
                    policy=policy,
                    **stats,
                    pass3=ok and len(steps) <= 3,
                    pass4=ok and len(steps) <= 4,
                    paid_calls=1 + n + len(steps),
                    initial_s=src["initial_s"],
                    est_total_s=total,
                    ipopt_s=ref["total_s"],
                    time_ratio=total / ref["total_s"],
                    ipopt_cost=ref["cost"],
                )
                if ok:
                    a = steps[-1]["audit"]
                    res = a["residuals"]
                    row.update(
                        **a["components"],
                        p_mw=res["p_balance"]["maximum"],
                        q_mvar=res["q_balance"]["maximum"],
                        thermal_mva=max(
                            res[k]["maximum"] for k in ("branch_from", "branch_to")
                        ),
                        terminal_mwh=res["storage_terminal"]["maximum"],
                        ens_mwh=a["ens_mwh"],
                    )
                    for field in (*POWER, "soc", "Vm", "Va_deg"):
                        diff = (
                            np.asarray(steps[-1]["candidate"][field]) - ip_point[field]
                        )
                        row[f"max_abs_delta_{field}"] = abs(diff).max()
                rows.append(row)
    return rows


if __name__ == "__main__":
    audit.write(report(), sys.stdout)
