"""Replay original cold-start AC/price/dispatch evidence with no solver."""

import csv
import sys
import numpy as np
from cvxopf import build_opf_multistep
from ..adaptive import report as audit
from ..correction import method
from . import batch, box, cold, economics as econ, reuse, seed, service
from .audit_economic import direct, network, read
from .geometry_report import STATUSES


def verify_step(build, kw, s, v, price, drop_cost=False):
    audit.match(price, s["price"])
    native = s.get("native", {}).get("status")
    if s["outcome"] == "solver_failure":
        if "candidate" in s or not (
            (s["status"] == "infeasible" and native == "PrimalInfeasible")
            or (
                s["status"] is None
                and s.get("exception")
                and (native is None or native in s["exception"])
            )
        ):
            raise ValueError("Failure evidence")
        return
    if (
        (native and STATUSES[native] != s["status"])
        or s["status"] not in ("optimal", "optimal_inaccurate")
        or "exception" in s
    ):
        raise ValueError("Status mismatch")
    p = s["candidate"]
    z = method.voltage(p) - method.voltage(v)
    step = max(abs(z.real).max(), abs(z.imag).max())
    audit.match(step, s["max_step"])
    if (s["radius"] is not None and step > s["radius"] + 1e-7) or abs(
        z[:, build.data["ref"]].imag
    ).max() > 1e-7:
        raise ValueError("Radius or reference mismatch")
    result = audit.checked(build, kw, p, s["audit"])
    direct(kw, p, result)
    _, _, loss = network(kw["case"], z)
    audit.match(loss, s["omitted_mw"])
    cost = result["cost"] - (
        result["components"]["load_shedding_cost"] if drop_cost else 0
    )
    audit.match(cost + kw["delta"] * price @ loss, s["objective"])
    if s["outcome"] != ("passed" if result["passed"] else "miss"):
        raise ValueError("Acceptance mismatch")


def validate_clocks(r):
    phases = [r["setup_s"], r.get("graph_s", 0)]
    for step in r["steps"]:
        phases.extend(
            step.get(k, 0) for k in ("build_s", "solve_s", "audit_s", "bind_s")
        )
    if min(phases) < 0 or not 0 < sum(phases) <= r["wall_s"] < np.inf:
        raise ValueError("Missing time")


def check_path(kw, build, row, v, price, run):
    key = row["key"]
    policy = key[-1]
    validate_clocks(row)
    audit.match(v, row["initial"])
    center = 0
    radius = box.MODES[policy] if run == "box" else econ.RADIUS
    if not 1 <= len(row["steps"]) <= econ.CAP:
        raise ValueError("Wrong path length")
    for j, s in enumerate(row["steps"], 1):
        if s["radius"] != radius or s["center"] != center:
            raise ValueError("Wrong center")
        if center:
            price = np.median(
                2 * kw["case"]["gencost"][:, 4] * np.asarray(v["Pg"])
                + kw["case"]["gencost"][:, 5],
                axis=1,
            )
        verify_step(build, kw, s, v, price, run == "service")
        if (
            run == "service"
            and policy == "no_var"
            and np.any(s["candidate"]["load_shed_fraction"])
        ):
            raise ValueError("Not zero")
        cont = False
        if s["outcome"] == "miss":
            center, v, cont = j, s["candidate"], True
            if run == "cold":
                radius = econ.RADIUS
        elif (
            run == "cold"
            and s["native"]["status"] == "PrimalInfeasible"
            and radius < cold.MAX_RADIUS
        ):
            radius *= 2
            cont = True
        if (cont and j < econ.CAP) != (j < len(row["steps"])):
            raise ValueError("Wrong stop")


def summary(r, ip, run, extra=0.0):
    steps = r["steps"]
    last = steps[-1]
    counts = sum(s["status"] == "optimal_inaccurate" for s in steps)
    wall = r["wall_s"] + extra
    info = dict(
        case=r["key"][0],
        batch=run,
        mode=r["key"][-1],
        outcome=last["outcome"],
        calls=len(steps),
        inaccurate=counts,
        wall_s=wall,
        ipopt_s=ip["total_s"],
        ratio=wall / ip["total_s"],
        clipped=sum(
            s["radius"] is not None and s.get("max_step", 0) >= 0.9999 * s["radius"]
            for s in steps
        ),
        largest_step=max(s.get("max_step", 0) for s in steps),
    )
    if last["outcome"] == "passed":
        a = last["audit"]
        info.update(
            cost=a["cost"],
            cost_pct=100 * (a["cost"] / ip["audit"]["cost"] - 1),
            p_mw=a["residuals"]["p_balance"]["maximum"],
            q_mvar=a["residuals"]["q_balance"]["maximum"],
        )
        p = last["candidate"]
        for k in (*method.POWER, "soc", "Vm", "Va_deg"):
            info[k + "_diff"] = np.max(abs(np.asarray(p[k]) - ip["candidate"][k]))
    return info


def archives():
    base, starts, refs = seed.all_starts()
    zeros = {k: v for k, v in starts.items() if k[1] == 0}
    configs = {
        "cold": cold.settings(base, zeros),
        "reuse": reuse.settings(),
        "service": service.settings(),
        "box": box.settings(),
    }
    for name, expected in configs.items():
        root = batch.RESULTS / (name + "_001")
        saved = read(root / "setup.json")
        if saved != expected or any(root.glob("*.started")):
            raise ValueError(f"Drift in {name}")
        if set(root.glob("*.json")) != {
            root / "setup.json",
            *(batch.record(root, k) for k in expected["order"]),
        }:
            raise ValueError("Changed roster")
    return zeros, refs, configs


def report():
    zeros, refs, configs = archives()
    out = []
    for case in sorted(refs):
        kw = batch.history.fixture(case)
        build = build_opf_multistep(**kw)
        ip = read(batch.history.SOURCE / f"{case}_ipopt.json")
        p = ip["candidate"]
        direct(kw, p, audit.checked(build, kw, p, ip["audit"]))
        for run, config in configs.items():
            for key in config["order"]:
                if key[0] != case:
                    continue
                data = read(batch.record(batch.RESULTS / (run + "_001"), key))
                if data["key"] != key:
                    raise ValueError("Changed point")
                init = key[2] if run == "cold" else "angle"
                src = zeros[case, 0]
                v, price = cold.initialize(kw, build, init, src["origin"])
                extra = 0.0
                if init == "forest":
                    extra = read(seed.SEED / f"{case}.json")["wall_s"]
                    if data["source"] != src["source"]:
                        raise ValueError("Seed drift")
                check_path(kw, build, data, v, price, run)
                out.append(summary(data, ip, run, extra))
    return out


def emit(rows):
    columns = list(dict.fromkeys(k for row in rows for k in row))
    writer = csv.DictWriter(sys.stdout, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {k: f"{v:.9g}" if isinstance(v, float) else v for k, v in row.items()}
        )


if __name__ == "__main__":
    emit(report())
