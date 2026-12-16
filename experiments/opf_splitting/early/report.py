"""Replay the early budget comparison and compute matched differences without solves."""

import argparse
import csv
import json
import sys

import numpy as np
from cvxopf import build_opf_multistep
from cvxopf.network import (
    make_branch_admittance,
    make_ybus_matpower,
    reindex_case_to_consecutive,
)
from tests.socp_matched import digest

from ..correction.method import TRUST, audit, voltage
from ..correction.report import direct, verify
from ..hybrid.report import check_transition, state
from ..oracle import GAP, USABLE, products
from .run import BUDGETS, CASES, ROOT, fixture, manifest


def same_prefix(a, b):
    def key(t):
        return (
            state(t),
            t["diagnostics"]["accelerator"],
            t["gap"],
            t["cost"],
            t["status"],
        )

    return a["seed"]["start_sha256"] == b["seed"]["start_sha256"] and all(
        key(x) == key(y) for x, y in zip(a["trace"], b["trace"])
    )


def selected(row):
    trace = row["trace"]
    if (
        row["calls"] != len(trace)
        or len(trace) != row["arm"]
        or any(
            t["call"] != j or t["status"] not in USABLE for j, t in enumerate(trace, 1)
        )
    ):
        raise ValueError("Not the declared proximal budget")
    first = next(
        (t["call"] for t in trace if t["gap"] < GAP and t.get("ac_feasible")), None
    )
    best = row["best"]
    if first != row["first_pass"] or min(trace, key=lambda t: t["gap"]) != {
        k: v for k, v in best.items() if k != "audit"
    }:
        raise ValueError("Wrong first pass or noncausal selection")
    retained = best["audit"]
    point = retained["candidate"]
    w = np.array(retained["w_real"]) + 1j * np.array(retained["w_imag"])
    r = np.array(retained["r_real"]) + 1j * np.array(retained["r_imag"])
    np.testing.assert_allclose(products(voltage(point)), r, atol=1e-12, rtol=0)
    np.testing.assert_allclose(np.linalg.norm(w - r), best["gap"], atol=1e-14, rtol=0)
    return dict(archive=digest(point), call=best["call"], point=point)


def required_step(kw, point):
    """Post hoc necessary step size from fixed nodal P/Q, not a sufficiency test."""
    case, idx = reindex_case_to_consecutive(kw["case"])
    base = case["baseMVA"]
    y = make_ybus_matpower(case)
    n = y.shape[0]
    nd = kw["nondispatchable"]
    control = {idx[u.bus] for u in kw["generators"] + kw["storage"]}
    free_q = control | {idx[u.bus] for u in nd}
    load = np.zeros((kw["T"], n), dtype=complex)
    for u in kw["loads"]:
        load[:, idx[u.bus]] += (
            kw["df_load_p"][u.device_id].to_numpy()
            + 1j * kw["df_load_q"][u.device_id].to_numpy()
        )
    directions = np.hstack([np.eye(n), 1j * np.eye(n)])
    lower = 0.0
    for t, v in enumerate(voltage(point)):
        # Zero renewable availability fixes P but need not fix Q.
        free_p = control | {
            idx[u.bus] for u in nd if kw["df_nd"][u.device_id].iloc[t] > 0
        }
        fixed = [j not in free for free in (free_p, free_q) for j in range(n)]
        current = y @ v
        jac = base * (
            directions * current.conj()[:, None] + v[:, None] * (y @ directions).conj()
        )
        residual = -load[t] - base * v * current.conj()
        a = np.vstack([jac.real, jac.imag])[fixed]
        rhs = np.r_[residual.real, residual.imag][fixed]
        # For any h and feasible d, |h rhs| = |h A d| <= ||h A||_1 ||d||_inf.
        h = np.linalg.pinv(a)
        lower = max(
            lower, np.max(abs(h @ rhs) / np.maximum(1e-14, abs(h @ a).sum(axis=1)))
        )
    return lower


def thermal_obstruction(kw, point):
    """Post hoc lower bound on first-step terminal MVA, ignoring other constraints."""
    case, _ = reindex_case_to_consecutive(kw["case"])
    adm = make_branch_admittance(case)
    v = voltage(point)
    f, t = adm.from_bus, adm.to_bus
    best = {}
    for side, a, b, y, h in (
        ("from", v[:, f], v[:, t], adm.yff, adm.yft),
        ("to", v[:, t], v[:, f], adm.ytt, adm.ytf),
    ):
        current = y * a + h * b
        power = a * current.conj()
        # Support the MVA disk in the current flow direction. The step
        # box allows at most TRUST * ||directional derivative||_1 relief.
        unit = np.exp(-1j * np.angle(power))
        gradient = [d * current.conj() + a * np.conj(y * d) for d in (1, 1j)]
        gradient += [a * np.conj(h * d) for d in (1, 1j)]
        relief = TRUST * sum(abs((unit * g).real) for g in gradient)
        bound = case["baseMVA"] * (abs(power) - relief)
        rating = adm.rate_a_mva
        excess = np.where(adm.status & (rating > 0), bound - rating, -np.inf)
        hour, k = np.unravel_index(np.argmax(excess), excess.shape)
        if excess[hour, k] > best.get("unavoidable_mva", 0):
            line = kw["case"]["branch"][k]
            best = dict(
                hour=hour + 1,
                line=f"{int(line[0])}-{int(line[1])}",
                side=side,
                rating_mva=rating[k],
                bound_mva=bound[hour, k],
                unavoidable_mva=excess[hour, k],
            )
    return best


def measure(row, kw, b):
    name, arm = row["case"], row["arm"]
    out = dict(case=name, arm=arm, outcome=row["outcome"], total_s=row["total_s"])
    if not np.isfinite(row["total_s"]) or row["total_s"] <= 0:
        raise ValueError("Missing wall time")
    if arm == "ipopt":
        if "candidate" not in row:
            if row["outcome"] not in ("unusable_primal", "solver_failure"):
                raise ValueError("Missing reference")
            return out
        if row["solver"] != "IPOPT" or row["status"] not in USABLE:
            raise ValueError("Unusable IPOPT result")
        point = row["candidate"]
        evidence = audit(b, kw, point)
        direct(kw, point, evidence["residuals"])
        np.testing.assert_allclose(
            row["solver_cost"], evidence["cost"], rtol=1e-8, atol=1e-6
        )
        out.update(solve_s=row["solve_s"], status=row["status"])
    else:
        if row["outcome"] == "split_failure":
            return out
        if row["input"] != row["seed"]["input_sha256"]:
            raise ValueError("Changed seed inputs")
        src = selected(row)
        switch = check_transition(dict(row, method="hybrid40"), row)["switch_after"]
        correction = row["correction"]
        summary = verify(name, src, correction)
        if summary["outcome"] != row["outcome"]:
            raise ValueError("Inconsistent final outcome")
        np.testing.assert_allclose(
            summary["before_cost"], row["best"]["cost"], atol=1e-7, rtol=0
        )
        out.update(
            calls=row["calls"],
            selected=src["call"],
            gap=row["best"]["gap"],
            seed_s=row["seed_s"],
            split_s=row["initial_s"] - row["seed_s"],
            first_pass=row["first_pass"],
            switch=switch,
            steps=summary["steps"],
            correction_s=correction["wall_s"],
            status=summary["status"],
            pre_ac=correction["initial"]["feasible"],
            before_p_mw=summary["before_p_mw"],
            before_q_mvar=summary["before_q_mvar"],
            before_branch_mva=summary["before_branch_mva"],
        )
        if not 0 < row["seed_s"] < row["initial_s"] < row["total_s"] or (
            row["initial_s"] + correction["wall_s"] > row["total_s"]
        ):
            raise ValueError("Overlapping or omitted clocks")
        last = correction["steps"][-1]
        out.update(thermal_obstruction(kw, src["point"]))
        out["step_lower_pu"] = required_step(kw, src["point"])
        if (
            "unavoidable_mva" in out or out["step_lower_pu"] > TRUST + 1e-7
        ) and "candidate" in correction["steps"][0]:
            raise ValueError("Necessary bound contradicts first step")
        if "candidate" not in last:
            if (
                last["status"] == "infeasible"
                and summary["status"] != "PrimalInfeasible"
            ):
                raise ValueError("Contradictory infeasibility status")
            return out
        evidence = audit(b, kw, last["candidate"])
    if evidence["passed"] != (row["outcome"] == "passed"):
        raise ValueError("Changed acceptance")
    r = evidence["residuals"]
    out.update(
        p_mw=r["p_balance"]["maximum"],
        q_mvar=r["q_balance"]["maximum"],
        branch_mva=max(r[k]["maximum"] for k in ("branch_from", "branch_to")),
        terminal_mwh=r["storage_terminal"]["maximum"],
        ens_mwh=evidence["ens_mwh"],
    )
    if evidence["passed"]:
        out.update(cost=evidence["cost"], **evidence["components"])
    return out


def report(path):
    setup = json.loads((path / "setup.json").read_text())
    now = manifest()
    for key in (
        "sources",
        "inputs",
        "model_sha256",
        "arms",
        "order",
        "correction",
        "gap",
        "options",
    ):
        if setup[key] != now[key]:
            raise ValueError(f"Different {key}")
    rows = []
    for case in CASES:
        kw = fixture(case)
        b = build_opf_multistep(**kw)
        old = ROOT / f"results/networks_001/{case}_hybrid40.json"
        history = json.loads(old.read_text()) if old.exists() else None
        previous = None
        for arm in ("ipopt", *BUDGETS):
            row = json.loads((path / f"{case}_{arm}.json").read_text())
            if (row["case"], row["arm"], row["input"]) != (
                case,
                arm,
                setup["inputs"][case],
            ):
                raise ValueError("Wrong case or budget")
            x = measure(row, kw, b)
            rows.append(x)
            if arm == "ipopt":
                reference = x
                continue
            if row["outcome"] != "split_failure":
                if previous is not None and not same_prefix(row, previous):
                    raise ValueError("Different within-case prefix")
                previous = row
                if history is not None:
                    x["historical_match"] = same_prefix(row, history)
            x["ipopt_total_s"] = reference["total_s"]
            x["time_ratio"] = x["total_s"] / reference["total_s"]
            if "cost" in x and "cost" in reference:
                x["ipopt_cost"] = reference["cost"]
                for field in (
                    "cost",
                    "generator_cost",
                    "storage_cost",
                    "load_shedding_cost",
                ):
                    x["delta_" + field] = x[field] - reference[field]
                x["delta_pct"] = 100 * x["delta_cost"] / abs(reference["cost"])
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    rows = report(ROOT / "results" / parser.parse_args().run_id)
    writer = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for x in rows for k in x)),
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(rows)
