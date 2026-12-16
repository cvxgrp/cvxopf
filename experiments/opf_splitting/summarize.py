"""Recheck retained pairs and report results without solving a new OPF."""

import argparse
import csv
from hashlib import sha256
import json
import sys

import numpy as np

from cvxopf import build_opf_multistep, recover_socp_voltage
from tests.socp_matched import digest
from .compare import HERE, METHODS
from .oracle import GAP, fixture, products


def recheck(row, kw, build):
    trace = row["trace"]
    if row["calls"] != len(trace) or any(
        t["call"] != k for k, t in enumerate(trace, 1)
    ):
        raise ValueError("Unaccounted proximal call")
    best = row["best"]
    audit = best["audit"]
    point = audit["candidate"]
    w = np.array(audit["w_real"]) + 1j * np.array(audit["w_imag"])
    r = np.array(audit["r_real"]) + 1j * np.array(audit["r_imag"])
    v = np.array(point["Vm"]) * np.exp(1j * np.deg2rad(point["Va_deg"]))
    np.testing.assert_allclose(products(v), r, atol=1e-12, rtol=0)
    np.testing.assert_allclose(np.linalg.norm(w - r), best["gap"], atol=1e-14, rtol=0)
    if any(best[k] != val for k, val in trace[best["call"] - 1].items()):
        raise ValueError("Retained point not aligned to its evaluated pair")

    i, j = build.data["voltage_product_pairs"].T
    check = recover_socp_voltage(
        build, dict(point, w=abs(v) ** 2, W_re=r[:, i, j].real, W_im=r[:, i, j].imag)
    )
    if (
        not check["exact_product_recovery"]
        or check["ac_feasible"] != best["ac_feasible"]
    ):
        raise ValueError("Voltage recovery or AC audit mismatch")
    residuals = check["ac_audit"]["residuals"]
    for key, result in residuals.items():
        np.testing.assert_allclose(
            result["maximum"], audit["residuals"][key]["maximum"], atol=1e-9, rtol=0
        )
    passed = best["gap"] < GAP and check["ac_feasible"]
    if passed != (row["outcome"] == "passed") or (not passed and len(trace) != 1000):
        raise ValueError("Inconsistent stopping decision")

    # Independent, fixture-specific accounting. No charge for curtailment or
    # penalty for the terminal state (the battery has a hard terminal equality).
    pg = np.asarray(point["Pg"])
    gen = sum(
        np.polynomial.polynomial.polyval(pg[:, k], unit.cost_coeffs).sum()
        for k, unit in enumerate(kw["generators"])
    )
    battery = kw["storage"][0].aging_weight * np.abs(point["b"]).sum()
    shed = np.asarray(point["load_shed_fraction"]) * kw["df_load_p"].to_numpy()
    lost = np.sum(shed * [u.shedding_cost_per_mwh for u in kw["loads"]])
    np.testing.assert_allclose(
        kw["delta"] * shed.sum(), audit["energy_not_served"], atol=1e-10, rtol=0
    )
    cost = kw["delta"] * (gen + battery + lost)
    np.testing.assert_allclose(cost, best["cost"], atol=1e-7, rtol=0)
    return dict(
        case=row["case"],
        method=row["method"],
        outcome=row["outcome"],
        prox_calls=len(trace),
        inaccurate=row["inaccurate"],
        selected_call=best["call"],
        selected_gap=best["gap"],
        final_gap=trace[-1]["gap"],
        ac_feasible=check["ac_feasible"],
        p_mw=residuals["p_balance"]["maximum"],
        q_mvar=residuals["q_balance"]["maximum"],
        cost=cost,
        ens_mwh=audit["energy_not_served"],
        native_prox_s=row["native_prox_seconds"],
        seed_setup_s=row["initialization_seconds"],
        total_s=row["wall_seconds"],
    )


def summarize(run_id):
    path = HERE / "results" / run_id
    setup = json.loads((path / "setup.json").read_text())
    for name, expected in setup["sources"].items():
        if sha256((HERE / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Changed solver code: {name}")
    rows = []
    for case in ("base", "stress"):
        kw = fixture(case)
        identity = digest(kw)
        build = build_opf_multistep(**kw)
        seeds = set()
        for method in METHODS:
            src = path / f"{case}_{method}.json"
            row = json.loads(src.read_text())
            if (row["case"], row["method"]) != (case, method) or row[
                "outcome"
            ] == "error":
                raise ValueError(f"Check {src}")
            if row["seed"]["input_sha256"] != identity:
                raise ValueError(f"Fixture mismatch: {src}")
            seeds.add(row["seed"]["start_sha256"])
            rows.append(recheck(row, kw, build))
        if len(seeds) != 1:
            raise ValueError("Unequal initial voltage products")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    rows = summarize(args.run_id)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
