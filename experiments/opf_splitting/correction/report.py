"""Verify archived corrections without solving; emit one row per case."""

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

from .method import POWER, TRUST, LIMIT, audit, movement, voltage
from .run import ROOT, config, fixture, inputs


def direct(kw, point, residuals):
    """Use the original external bus IDs and actual voltages, bypassing recovery."""
    v = voltage(point)
    case, idx = reindex_case_to_consecutive(kw["case"])
    base = case["baseMVA"]
    injection = np.zeros_like(v)
    for group, p, q in (
        ("generators", "Pg", "Qg"),
        ("storage", "b", "b_q"),
        ("nondispatchable", "p_nd", "q_nd"),
    ):
        for k, u in enumerate(kw[group]):
            injection[:, idx[u.bus]] += (
                np.array(point[p])[:, k] + 1j * np.array(point[q])[:, k]
            )
    for k, load in enumerate(kw["loads"]):
        demand = (
            kw["df_load_p"][load.device_id].to_numpy()
            + 1j * kw["df_load_q"][load.device_id].to_numpy()
        )
        injection[:, idx[load.bus]] -= demand * (
            1 - np.array(point["load_shed_fraction"])[:, k]
        )
    mismatch = base * v * np.conj(v @ make_ybus_matpower(case).T) - injection
    adm = make_branch_admittance(case)
    vf, vt = v[:, adm.from_bus], v[:, adm.to_bus]
    sf = base * vf * np.conj(adm.yff * vf + adm.yft * vt)
    st = base * vt * np.conj(adm.ytf * vf + adm.ytt * vt)
    mask = adm.status & (adm.rate_a_mva > 0) & np.isfinite(adm.rate_a_mva)
    for key, values in (
        ("p_balance", abs(mismatch.real)),
        ("q_balance", abs(mismatch.imag)),
        ("branch_from", np.maximum(abs(sf[:, mask]) - adm.rate_a_mva[mask], 0)),
        ("branch_to", np.maximum(abs(st[:, mask]) - adm.rate_a_mva[mask], 0)),
    ):
        np.testing.assert_allclose(
            np.max(values, axis=1), residuals[key]["by_interval"], rtol=0, atol=1e-9
        )


def verify(name, src, row):
    if (row["case"], row["source"]) != (name, src["archive"]) or not 1 <= len(
        row["steps"]
    ) <= LIMIT:
        raise ValueError("Unexpected case or step count")
    kw = fixture(name)
    b = build_opf_multistep(**kw)
    origin = center = src["point"]

    def checked(point, saved):
        result = audit(b, kw, point)
        if (
            result["passed"] != saved["passed"]
            or result["tolerances"] != saved["tolerances"]
        ):
            raise ValueError("Changed acceptance")
        for k, item in result["residuals"].items():
            np.testing.assert_allclose(
                item["by_interval"],
                saved["residuals"][k]["by_interval"],
                rtol=0,
                atol=1e-9,
            )
        for k, value in result["components"].items():
            np.testing.assert_allclose(value, saved["components"][k], rtol=0, atol=1e-8)
        direct(kw, point, result["residuals"])
        return result

    before = checked(origin, row["initial"])
    steps = row["steps"]
    final = {}
    for j, s in enumerate(steps, 1):
        if s["outcome"] != "miss" and j != len(steps):
            raise ValueError("Continued past terminal result")
        if s["outcome"] in ("solver_failure", "unusable_primal"):
            final = {}
            break
        if (s["status"], s["native"]["status"]) not in (
            ("optimal", "Solved"),
            ("optimal_inaccurate", "AlmostSolved"),
        ):
            raise ValueError("Unusable subproblem status")
        point = s["candidate"]
        diff = voltage(point) - voltage(center)
        if max(np.max(abs(diff.real)), np.max(abs(diff.imag))) > TRUST + 1e-7:
            raise ValueError("Exceeded local step box")
        np.testing.assert_allclose(diff[:, b.data["ref"]].imag, 0, atol=1e-7)
        after = checked(point, s["audit"])
        if s["outcome"] != ("passed" if after["passed"] else "miss"):
            raise ValueError("Inconsistent step")
        delta = movement(origin, point)
        for k, val in delta.items():
            np.testing.assert_allclose(s["movement"][k], val, rtol=0, atol=1e-12)
        dist = (
            np.linalg.norm(b.data["baseMVA"] * (voltage(point) - voltage(origin))) ** 2
        )
        dist += sum(
            np.linalg.norm(np.asarray(point[k]) - origin[k]) ** 2
            for k in (*POWER, "soc")
        )
        np.testing.assert_allclose(dist, s["distance_squared"], atol=1e-12, rtol=1e-6)
        center = point
        final = dict(
            after_cost=after["cost"],
            delta_cost=after["cost"] - before["cost"],
            ens_mwh=after["ens_mwh"],
            terminal_mwh=after["residuals"]["storage_terminal"]["maximum"],
            **{"delta_" + k: v for k, v in delta.items()},
        )
    if s["outcome"] == "miss" and len(steps) != LIMIT:
        raise ValueError("Stopped before budget")
    for label, record in [("before", before)] + ([("after", after)] if final else []):
        r = record["residuals"]
        final[label + "_p_mw"] = r["p_balance"]["maximum"]
        final[label + "_q_mvar"] = r["q_balance"]["maximum"]
        final[label + "_branch_mva"] = max(
            r["branch_from"]["maximum"], r["branch_to"]["maximum"]
        )
    return dict(
        case=name,
        source_call=src["call"],
        prior_pass=before["passed"],
        steps=len(steps),
        outcome=s["outcome"],
        status=s.get("native", {}).get("status"),
        before_cost=before["cost"],
        wall_s=row["wall_s"],
        solve_s=sum(x["solve_s"] for x in steps),
        **final,
    )


def report(path):
    cases, current = inputs()
    setup = json.loads((path / "setup.json").read_text())
    now = config(cases, current)
    for key in (
        "arms",
        "source",
        "setup_sha256",
        "solver",
        "max_steps",
        "trust",
        "sources",
    ):
        if setup[key] != now[key]:
            raise ValueError(f"Changed {key}")
    return [
        verify(name, src, json.loads((path / f"{name}.json").read_text()))
        for name, src in cases.items()
    ]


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
