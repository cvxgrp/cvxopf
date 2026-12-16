"""Verify timing, stressed starts, restoration and reconstructed resets, without solves."""

import argparse
from collections import defaultdict
from datetime import datetime
from itertools import product

import numpy as np
from cvxopf import build_opf_multistep

from ..adaptive import report as audit
from ..adaptive.run import infeasible
from ..correction.method import SOLVER, voltage
from . import batch, cold, economics, radius, replay_cold as replay, timing
from .audit_economic import direct, network, read


def archive(run, base, order, policy):
    """Check the historical execution sources, not the reporting machine."""
    root = batch.RESULTS / (run + "_001")
    setup = read(root / "setup.json")
    keys = list(map(tuple, setup["order"]))
    saved = setup["base"]
    names = {batch.record(root, key) for key in keys}
    if (
        keys != list(order)
        or setup["policy"] != policy
        or saved["hashes"] != base["hashes"]
        or saved["solver"] != SOLVER
        or saved["source"] != "early_001"
        or any(
            saved["execution"][k] != base["execution"][k]
            for k in ("inputs", "sources", "model_sha256")
        )
        or set(saved["threads"].values()) != {"1"}
        or any(
            batch.fingerprint(batch.ROOT / "trust" / k) != h
            for k, h in setup["code"].items()
        )
        or any(root.glob("*.started"))
        or set(root.glob("*.json")) != names | {root / "setup.json"}
    ):
        raise ValueError(f"Changed {run} setup or roster")
    rows = {}
    previous_end = -np.inf
    for key in keys:
        row = read(batch.record(root, key))
        if tuple(row["key"]) != key or not row["steps"] or row["setup_s"] <= 0:
            raise ValueError("Incorrect retained path")
        started = datetime.fromisoformat(row["started"]).timestamp()
        if started < previous_end:
            raise ValueError("Overlapping trials or changed execution order")
        previous_end = started + row["wall_s"]
        replay.validate_clocks(row)
        for s in row["steps"]:
            prep = s["bind_s"] if run == "timing" else s["build_s"]
            if prep < 0 or ("candidate" in s and s["audit_s"] < 0):
                raise ValueError("Inconsistent phase clocks")
            if "native" in s:
                elapsed = s["native"]["solve_time"]
            else:
                if min(s["compilation_s"], s["solver_s"]) < 0:
                    raise ValueError("Negative solver clock")
                elapsed = s["compilation_s"] + s["solver_s"]
            if not 0 < elapsed <= s["solve_s"]:
                raise ValueError("Inconsistent nested clocks")
        rows[key] = row
    return rows


def anchor(kw, build, v):
    """Verify historical angle via flat-voltage derivative, not a new angle solve."""
    pg, price, battery = cold.merit_order(kw)
    audit.match(
        battery,
        [
            (u.initial_soc - u.terminal_soc) / (kw["T"] * kw["delta"])
            for u in kw["storage"]
        ],
    )
    case = kw["case"]
    slope = 2 * case["gencost"][:, 4]
    gen = case["gen"]
    audit.match(
        pg,
        np.clip((price[:, None] - case["gencost"][:, 5]) / slope, gen[:, 9], gen[:, 8]),
    )
    idx = {bus: i for i, bus in enumerate(case["bus"][:, 0])}
    theta = np.deg2rad(v["Va_deg"])
    desired = np.zeros_like(theta)
    for units, values in (
        (kw["generators"], pg),
        (kw["storage"], np.broadcast_to(battery, (len(pg), len(battery)))),
        (kw["nondispatchable"], kw["df_nd"].values),
        (kw["loads"], -kw["df_load_p"].values),
    ):
        for j, unit in enumerate(units):
            desired[:, idx[unit.bus]] += values[:, j]
    audit.match(desired.sum(axis=1), 0)
    audit.match(v["Vm"], np.ones_like(theta))
    mask = np.arange(theta.shape[1]) != build.data["ref"]
    audit.match(theta[:, ~mask], 0)
    # Direct MATPOWER powers are quadratic in rectangular V.
    linear = network(case, np.ones_like(theta))[0]
    for sign in (1, -1):
        linear += sign * 0.5 * network(case, 1 + sign * 1j * theta)[0]
    audit.match(linear.real[:, mask], desired[:, mask])
    return price


def stressed(case, kind, angle, ref):
    if kind == "flat":
        return dict(Vm=np.ones_like(angle["Vm"]), Va_deg=np.zeros_like(angle["Va_deg"]))
    seed = 3000 + ("case9", "tree9", "case14", "case30").index(case.split("_")[0])
    scale = {"mild": 0.04, "strong": 0.10}[kind]
    errors = np.random.default_rng(seed).uniform(-1, 1, (2, *np.shape(angle["Vm"])))
    dv, da = scale * errors
    da[:, ref] = 0
    return dict(Vm=angle["Vm"] + dv, Va_deg=angle["Va_deg"] + np.rad2deg(2 * da))


def elastic(build, kw, step, center):
    if step["price"] is not None:
        raise ValueError("Elastic price")
    if step["outcome"] == "solver_failure":
        replay.verify_step(build, kw, step, center, None)
        return
    if (
        step["native"]["status"] not in ("Solved", "AlmostSolved")
        or replay.STATUSES[step["native"]["status"]] != step["status"]
        or step["outcome"] != "restored_center"
    ):
        raise ValueError("Unexpected elastic disposition")
    p = step["candidate"]
    direct(kw, p, audit.checked(build, kw, p, step["audit"]))
    v = voltage(p)
    d = v - voltage(center)
    tangent = radius.residuals(build, center, d, p)
    audit.match(tangent, step["tangent"])
    audit.match(tangent["actual"], step["max_step"])
    if (
        tangent["shed"] > 1e-7
        or tangent["ref"] > 1e-8
        or any(
            value > step["audit"]["residuals"][name]["tolerance"]
            for name, value in tangent["maxima"].items()
            if name not in ("p_balance", "q_balance")
        )
    ):
        raise ValueError("Changed hard constraints")
    case = kw["case"]
    idx = {bus: i for i, bus in enumerate(case["bus"][:, 0])}
    # For a homogeneous quadratic, tangent S(v-d;d) = S(v) - S(d).
    quadratic, _, losses = network(case, d)
    audit.match(losses, step["omitted_mw"])
    mismatch = network(case, v)[0] - quadratic
    for group, a, b in (
        ("generators", "Pg", "Qg"),
        ("storage", "b", "b_q"),
        ("nondispatchable", "p_nd", "q_nd"),
    ):
        power = np.asarray(p[a]) + 1j * np.asarray(p[b])
        for j, unit in enumerate(kw[group]):
            mismatch[:, idx[unit.bus]] -= power[:, j]
    for j, unit in enumerate(kw["loads"]):
        demand = (
            kw["df_load_p"][unit.device_id].values
            + 1j * kw["df_load_q"][unit.device_id].values
        )
        mismatch[:, idx[unit.bus]] += demand * (
            1 - np.asarray(p["load_shed_fraction"])[:, j]
        )
    mismatch /= case["baseMVA"]
    audit.match(np.stack([mismatch.real, mismatch.imag]), step["optimized_residual_pu"])
    audit.match((abs(d) ** 2 + abs(mismatch) ** 2).sum(), step["objective"])


def trajectory(kw, build, row, initial, angle, price, prior=None):
    """Replay all paid calls. No recentering on a failed solve."""
    mode = row["key"][-1]
    audit.match(initial, row["initial"])
    width = 0.128 if mode == "expand" else None
    center, v = 0, initial
    steps = []
    repair = prior is not None
    if repair:
        if len(prior["steps"]) != 1 or not infeasible(prior["steps"][0]):
            raise ValueError("Not a failed first tangent")
        steps.extend(prior["steps"])
        audit.match(prior["wall_s"], row["prior_s"])
    total = len(steps) + len(row["steps"])
    if total > 8:
        raise ValueError("Exceeded total attempt limit")
    for s in row["steps"]:
        slot = len(steps) + 1
        is_elastic = repair and mode == "elastic"
        if s["radius"] != width or s["center"] != (slot - 1 if is_elastic else center):
            raise ValueError("Incorrect radius or center")
        if prior and s["phase"] != ("elastic" if is_elastic else "hard"):
            raise ValueError("Incorrect restoration phase")
        steps.append(s)
        if is_elastic:
            elastic(build, kw, s, v)
            again = s["outcome"] == "restored_center"
            repair = False
            if again:
                v = s["candidate"]
        else:
            if repair:
                u = (voltage(v) + voltage(angle)) / 2
                v = dict(Vm=abs(u), Va_deg=np.angle(u, deg=True))
            current = price
            if center:
                a, b = kw["case"]["gencost"][:, 4:6].T
                current = np.median(2 * a * np.asarray(v["Pg"]) + b, axis=1)
            replay.verify_step(build, kw, s, v, current)
            repair = infeasible(s) and prior is not None and not center
            again = repair or s["outcome"] == "miss"
            if s["outcome"] == "miss":
                center, v = slot, s["candidate"]
                width = 0.128 if mode == "expand" else None
            elif infeasible(s) and width and width < 0.512:
                width *= 2
                again = True
        if (again and slot < 8) != (slot < total):
            raise ValueError("Incorrect stopping point")
    return steps


def context():
    base, _, refs = batch.archived()
    cases = sorted(refs)
    setup = dict(radius={"small": 0.032, "large": 0.128, "open": None}, cap=8)
    controls = archive(
        "box",
        base,
        economics.paired(product(cases, [0]), tuple(setup["radius"])),
        setup,
    )
    data = {}
    for case in cases:
        kw = batch.history.fixture(case)
        build = build_opf_multistep(**kw)
        ip = read(batch.history.SOURCE / f"{case}_ipopt.json")
        direct(
            kw, ip["candidate"], audit.checked(build, kw, ip["candidate"], ip["audit"])
        )
        row = controls[case, 0, "open"]
        angle = row["initial"]
        price = anchor(kw, build, angle)
        replay.check_path(kw, build, row, angle, price, "box")
        data[case] = kw, build, ip, row, price
    return base, data


def timing_report():
    base, data = context()
    setup = dict(radius=0.064, cap=8, warm_start=False, solver=SOLVER, repeats=6)
    rows = archive("timing", base, timing.rotation(data), setup)
    grouped = defaultdict(list)
    for (case, _, mode), row in rows.items():
        kw, build, ip, control, price = data[case]
        replay.check_path(kw, build, row, control["initial"], price, "reuse")
        if row["steps"][-1]["outcome"] != "passed":
            raise ValueError("Unexpected timing failure")
        grouped[case, mode].append(row)

    out = []
    for (case, mode), trials in sorted(grouped.items()):
        ip = data[case][2]
        wall = [r["wall_s"] for r in trials]
        calls = [len(r["steps"]) for r in trials]
        steps = [s for r in trials for s in r["steps"]]
        ends = [r["steps"][-1]["audit"] for r in trials]
        reused = np.median([r["wall_s"] for r in grouped[case, "reuse"]])
        record = dict(
            case=case,
            mode=mode,
            passes=len(ends),
            calls=sum(calls),
            calls_by_round="|".join(map(str, calls)),
            inaccurate=sum(s["status"] == "optimal_inaccurate" for s in steps),
            median_s=np.median(wall),
            min_s=min(wall),
            max_s=max(wall),
            setup_s=np.median([r["setup_s"] for r in trials]),
            graph_s=np.median([r["graph_s"] for r in trials]),
            ratio_reuse=np.median(wall) / reused,
            bind_s=np.median([sum(s["bind_s"] for s in r["steps"]) for r in trials]),
            solve_s=np.median([sum(s["solve_s"] for s in r["steps"]) for r in trials]),
            audit_s=np.median([sum(s["audit_s"] for s in r["steps"]) for r in trials]),
            ipopt_s=ip["total_s"],
            ratio_ipopt=np.median(wall) / ip["total_s"],
            max_abs_cost_pct=max(
                abs(100 * (a["cost"] / ip["audit"]["cost"] - 1)) for a in ends
            ),
            max_p_mw=max(a["residuals"]["p_balance"]["maximum"] for a in ends),
            max_q_mvar=max(a["residuals"]["q_balance"]["maximum"] for a in ends),
            max_thermal_mva=max(
                a["residuals"][key]["maximum"]
                for a in ends
                for key in ("branch_from", "branch_to")
            ),
        )
        if mode != "prepared":
            record.update(
                first_compile_s=np.median(
                    [r["steps"][0]["compilation_s"] for r in trials]
                ),
                later_compile_s=np.median(
                    [s["compilation_s"] for r in trials for s in r["steps"][1:]]
                ),
            )
        out.append(record)
    return out


def summary(row, ip, steps, initial, run, prior=None):
    """Combine whole measured invocations, including both setups for recovery."""
    before = prior["wall_s"] if prior else 0
    mode = "reset" if run == "reconstructed" else row["key"][-1]
    stats = replay.summary(dict(row, steps=steps), ip, run, before)
    stats.update(
        mode=mode,
        initial=initial,
        prior_s=before,
        current_s=row["wall_s"],
        setup_s=row["setup_s"] + (prior["setup_s"] if prior else 0),
        solve_s=sum(s["solve_s"] for s in steps),
        statuses="|".join(s["native"]["status"] for s in steps),
        last_phase=steps[-1].get("phase", "hard"),
        elastic_calls=sum(s.get("phase") == "elastic" for s in steps),
        elastic_objective=next(
            (s["objective"] for s in steps if s["outcome"] == "restored_center"), None
        ),
    )
    if stats["outcome"] == "passed":
        a = steps[-1]["audit"]
        stats.update(
            thermal_mva=max(
                a["residuals"][k]["maximum"] for k in ("branch_from", "branch_to")
            ),
            ens_mwh=a["ens_mwh"],
        )
    return stats


def stress_report():
    base, data = context()
    pairs = product(data, ("flat", "mild", "strong"))
    stress = archive(
        "stress",
        base,
        economics.paired(pairs, ("open", "expand")),
        dict(radius=0.128, max_radius=0.512, cap=8),
    )
    out = []
    donors = {}
    for key, row in stress.items():
        case, kind, mode = key
        kw, build, ip, control, price = data[case]
        angle = control["initial"]
        start = stressed(case, kind, angle, build.data["ref"])
        steps = trajectory(kw, build, row, start, angle, price)
        out.append(summary(row, ip, steps, kind, "stress"))
        if mode == "open" and steps[-1]["outcome"] != "passed":
            if len(steps) != 1 or not infeasible(steps[0]):
                raise ValueError("Unexpected failed donor")
            path = batch.record(batch.RESULTS / "stress_001", key)
            donors[case, kind] = batch.fingerprint(path)
    if len(donors) != 6:
        raise ValueError("Missing stress donors")
    restored = archive(
        "restore",
        base,
        economics.paired(donors, ("blend", "elastic")),
        dict(donors={"_".join(k): v for k, v in donors.items()}, cap=8),
    )
    for (case, kind, _), row in restored.items():
        kw, build, ip, control, price = data[case]
        prior = stress[case, kind, "open"]
        if row["source"] != donors[case, kind]:
            raise ValueError("Different failed first call")
        steps = trajectory(
            kw, build, row, prior["initial"], control["initial"], price, prior
        )
        out.append(summary(row, ip, steps, kind, "restore", prior))
    for case, kind in donors:
        _, _, ip, control, _ = data[case]
        prior = stress[case, kind, "open"]
        steps = prior["steps"] + control["steps"]
        if len(steps) > 8 or steps[-1]["outcome"] != "passed":
            raise ValueError("Invalid reset control")
        out.append(summary(control, ip, steps, kind, "reconstructed", prior))
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", choices=("timing", "stress"))
    replay.emit(
        timing_report() if parser.parse_args().table == "timing" else stress_report()
    )
