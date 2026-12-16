"""Recheck each network result and its best audited physical pair without solving."""

import argparse
import csv
from hashlib import sha256
import json
import sys

import numpy as np
from cvxopf import build_opf_multistep, recover_socp_voltage
from tests.socp_matched import digest, objective_components

from ..hybrid.report import check_transition, state
from ..oracle import products
from ..summarize import recheck
from .cases import CASES, fixture
from .remaining import target_stop
from .run import METHODS, ROOT


def check_partial(row, kw, build):
    """An exception ends the run before the accelerator returns its handoff."""
    trace = row["trace"]
    guard = target_stop(row)
    if row["calls"] != len(trace) + int(not guard) or any(
        t["call"] != j for j, t in enumerate(trace, 1)
    ):
        raise ValueError("Wrong failed-attempt accounting")
    selected = row["best"]
    audit = selected["audit"]
    point = audit["candidate"]
    w = np.array(audit["w_real"]) + 1j * np.array(audit["w_imag"])
    r = np.array(audit["r_real"]) + 1j * np.array(audit["r_imag"])
    v = np.array(point["Vm"]) * np.exp(1j * np.deg2rad(point["Va_deg"]))
    np.testing.assert_allclose(products(v), r, atol=1e-12, rtol=0)
    np.testing.assert_allclose(
        np.linalg.norm(w - r), selected["gap"], atol=1e-14, rtol=0
    )
    i, j = build.data["voltage_product_pairs"].T
    check = recover_socp_voltage(
        build, dict(point, w=abs(v) ** 2, W_re=r[:, i, j].real, W_im=r[:, i, j].imag)
    )
    if (
        not check["exact_product_recovery"]
        or check["ac_feasible"] != selected["ac_feasible"]
    ):
        raise ValueError("Changed partial AC result")
    residuals = check["ac_audit"]["residuals"]
    for key, result in residuals.items():
        np.testing.assert_allclose(
            result["maximum"], audit["residuals"][key]["maximum"], atol=1e-9, rtol=0
        )
    costs = objective_components(dict(case=kw["case"], kwargs=kw), point)
    cost = sum(costs.values())
    np.testing.assert_allclose(cost, selected["cost"], rtol=0, atol=1e-7)
    ens = costs["load_shedding_cost"] / 10000
    np.testing.assert_allclose(ens, audit["energy_not_served"], rtol=0, atol=1e-10)
    cut = source = None
    if row["method"] == "hybrid40":
        low = np.minimum.accumulate([t["gap"] for t in trace])
        flat = np.flatnonzero(low[40:] == low[:-40])
        if len(flat) and flat[0] + 41 < len(trace):
            cut = int(flat[0] + 41)
            source = int(np.argmin(low[:cut])) + 1
            if (
                state(trace[source - 1]) != state(trace[cut])
                or trace[cut]["diagnostics"]["broyden_memory"] != 0
            ):
                raise ValueError("Wrong replay in interrupted arm")
    for t in trace:
        first = row["method"] == "hybrid40" and (cut is None or t["call"] <= cut)
        if t["diagnostics"]["accelerator"] != ("anderson" if first else "broyden"):
            raise ValueError("Wrong accelerator in interrupted arm")
    return dict(
        case=row["case"],
        method=row["method"],
        outcome="target_guard" if guard else row["outcome"],
        prox_calls=row["calls"],
        inaccurate=row["inaccurate"],
        selected_call=selected["call"],
        selected_gap=selected["gap"],
        final_gap=trace[-1]["gap"],
        ac_feasible=check["ac_feasible"],
        p_mw=residuals["p_balance"]["maximum"],
        q_mvar=residuals["q_balance"]["maximum"],
        cost=cost,
        ens_mwh=ens,
        native_prox_s=row["native_prox_seconds"],
        seed_setup_s=row["initialization_seconds"],
        total_s=row["wall_seconds"],
        switch_after=cut,
        from_call=source,
        second_phase_calls=row["calls"] - cut if cut else 0,
        first_audited_ac_pass=next(
            (t["call"] for t in trace if t.get("ac_feasible")), None
        ),
        error=row["exception"].splitlines()[-1],
    )


def check(row, kw, build):
    # Only the prefix through the first stall is needed. Scan the realized
    # gaps for that event; no counterfactual standalone Anderson run here.
    partial = row["outcome"] == "solver_error" or target_stop(row)
    if partial:
        summary = check_partial(row, kw, build)
    else:
        summary = recheck(row, kw, build)
        summary.update(check_transition(row, row))
    trace = row["trace"]
    selected = row["best"]
    if any(selected[k] != v for k, v in trace[selected["call"] - 1].items()):
        raise ValueError("Selected record does not match trace")
    if row["outcome"] == "passed":
        if selected["call"] != len(trace):
            raise ValueError("Continued past the first joint pass")
    elif selected["call"] != min(trace, key=lambda t: t["gap"])["call"]:
        raise ValueError("Wrong minimum-gap record")
    physical = min(
        (t for t in trace if t.get("ac_feasible")), key=lambda t: t["gap"], default=None
    )
    if (physical is None) != (row["physical"] is None):
        raise ValueError("Missing or spurious physical incumbent")
    if physical is not None:
        if physical["call"] != row["physical"]["call"]:
            raise ValueError("Wrong physical incumbent")
        (check_partial if partial else recheck)(
            dict(row, best=row["physical"]), kw, build
        )
    audited = selected["audit"]
    r = np.array(audited["r_real"]) + 1j * np.array(audited["r_imag"])
    summary.update(
        seed_ac=row["seed"]["ac_feasible"],
        relative_gap=selected["gap"] / np.linalg.norm(r),
        physical_call=physical["call"] if physical else None,
        physical_gap=physical["gap"] if physical else None,
        physical_cost=physical["cost"] if physical else None,
    )
    return summary


def report(path):
    config = json.loads((path / "setup.json").read_text())
    supplement = path / "continuation.json"
    if supplement.exists():
        history = json.loads(supplement.read_text())
        if (
            sha256((ROOT / "networks/remaining.py").read_bytes()).hexdigest()
            != history["source"]
        ):
            raise ValueError("Changed continuation source")
        if any(
            sha256((path / f).read_bytes()).hexdigest() != h
            for f, h in history["before"].items()
        ):
            raise ValueError("Changed prior record")
    for name, expected in config["sources"].items():
        if sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Different experiment code: {name}")
    rows = []
    for case in CASES:
        kw = fixture(case)
        build = build_opf_multistep(**kw)
        inputs = digest(kw)
        starts = set()
        for method in METHODS:
            row = json.loads((path / f"{case}_{method}.json").read_text())
            if (row["case"], row["method"]) != (case, method) or config["inputs"][
                case
            ] != inputs:
                raise ValueError("Arm or fixture mismatch")
            if "seed" in row:
                if row["seed"]["input_sha256"] != inputs:
                    raise ValueError("Unexpected fixture")
                starts.add(row["seed"]["start_sha256"])
            if row["outcome"] == "solver_error" and not row["trace"]:
                rows.append(
                    dict(
                        case=case,
                        method=method,
                        outcome=row["outcome"],
                        prox_calls=row["calls"],
                        total_s=row["wall_seconds"],
                        error=row["exception"].splitlines()[-1],
                    )
                )
                continue
            if row["outcome"] not in (
                "passed",
                "budget",
                "solver_error",
            ) and not target_stop(row):
                raise ValueError("Stopped study")
            rows.append(check(row, kw, build))
        if len(starts) > 1:
            raise ValueError("Unequal SOCP starts")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    rows = report(ROOT / "results" / parser.parse_args().run_id)
    writer = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(rows)
