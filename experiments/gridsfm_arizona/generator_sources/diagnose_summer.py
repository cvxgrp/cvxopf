"""Read-only redispatch accounting for the matched Arizona summer comparison."""

import numpy as np

from .. import day_run, day_audit
from . import summer


def screen(model, day):
    """Simultaneous lower bound on discharge, ignoring losses and congestion."""
    caps = summer.summer_limits(model)
    nonbattery = {
        k: 100 * g["pmax"]
        for k, g in model["gen"].items()
        if g["fuel_type"] not in ("solar", "battery")
    }
    net = day["pd_mw"].sum(axis=1) - 100 * day["solar_pu"].sum(axis=0)
    for label, supply in [("Original", nonbattery), ("Summer", nonbattery | caps)]:
        lower = np.maximum(0, net - sum(supply.values()))
        print(
            f"{label}: {sum(supply.values()):.3f} MW non-solar generation; "
            f"at least {np.count_nonzero(lower > 1e-6)} discharge hours, "
            f"{lower.sum():.2f} MWh, {lower.max():.2f} MW peak before losses."
        )
    return caps


def diagnose():
    """Only the archived rejected point. Never admit it to the runner."""
    study = day_run.SUMMER_WEEK
    folder = study.root / "short"
    control = day_run.CYCLIC_WEEK.root / "short"
    run = day_run.run
    if (
        run.sha256_path(folder / "result.json")
        != "b685b1d591da98aa71c9aac14f60e398f6c42073745cd1ad0e43da97af7878d2"
    ):
        raise ValueError("Expected the archived rejected week006 result")
    result = run.read(folder / "result.json")
    for name, digest in result["artifacts"].items():
        if run.sha256_path(folder / name) != digest:
            raise ValueError(f"Archive mismatch: {name}")
    sup = run.read(folder / "supervision.json")
    if (
        sup["disposition"] != "exited"
        or sup["returncode"] != 0
        or not sup["child_reaped"]
        or result["outcome"] != "audit_rejection"
        or result["metrics"]["native_status"] != 0
    ):
        raise ValueError("Not the expected solver-success/audit-rejection pair")
    manifest = run.read(folder / "request.json")["identity"]
    if manifest["cyclic_reference"] != day_run.summer_reference(manifest):
        raise ValueError("Unmatched control")
    day_run.compare_starts(control, folder)
    first = day_run.check_point(control, study=day_run.CYCLIC_WEEK)
    point, cost = day_run.read_point(folder)
    data = day_run.case_data(study)
    graph = day_run.fresh_build("short", data, study)
    audit = day_audit.audit_day(
        "short",
        *data,
        graph,
        point,
        cost,
        eia=True,
        throughput=True,
        lossy=True,
        cyclic=True,
    )
    if (
        audit["failed"] != ["graph"]
        or abs(audit["cost"] - result["audit"]["cost"]) > 0.01
    ):
        raise ValueError("Did not reproduce the archived rejection")
    print("DIAGNOSTIC ONLY: week006 rejected; full audit", audit["residuals"])
    d = graph.data
    # Reconstruct Q entries independently using complex voltage and Ybus.
    v = point["v"] * np.exp(1j * point["theta"])
    row, col = d["rows"], d["cols"]
    y = (d["G_vec"] + 1j * d["B_vec"])[:, None]
    q = np.imag(v[row] * np.conj(y * v[col]))
    err = point["Q_vec"] - q
    if not np.isclose(
        np.abs(err).max(), audit["residuals"]["graph"], rtol=1e-5, atol=1e-10
    ):
        raise ValueError("Largest graph error not explained by Q entries")
    bus = {i: k for k, i in d["ext_to_int"].items()}
    print("Q entries over tolerance: (from, to), hour UTC, term pu, signed error pu")
    for i, h in np.argwhere(np.abs(err) > audit["limits"]["graph"]):
        print((bus[row[i]], bus[col[i]]), data[2]["utc_start"][h], q[i, h], err[i, h])
    print("Max absolute bus sum of Q errors, MVAr:", 100 * np.abs(d["Rp"] @ err).max())
    return first, audit


def compare():
    first, second = diagnose()
    model, _, day = day_run.case_data(day_run.CYCLIC_WEEK)
    caps = screen(model, day)
    ids = sorted(model["gen"], key=int)
    a, b = (
        day_run.read_point(s.root / "short")[0]
        for s in (day_run.CYCLIC_WEEK, day_run.SUMMER_WEEK)
    )
    old, new = 100 * a["Pg"], 100 * b["Pg"]
    ix = [ids.index(k) for k in caps]
    exceed = np.maximum(old[ix] - np.array(list(caps.values()))[:, None], 0)
    print(
        f"Reference above summer ceilings: {exceed.sum():.2f} MWh over "
        f"{np.count_nonzero(exceed.sum(axis=0) > 1e-6)} h."
    )
    # The 11 equivalents straddle the original gas and gas_turbine labels.
    groups = {}
    for i, k in enumerate(ids):
        g = model["gen"][k]
        category = g.get("fuel_type") or "other"
        if k in caps:
            category = "combined-cycle"
        elif k == "70":
            category = "Copper Crossing"
        elif g.get("prime_mover") == "GT":
            category = "simple-cycle GT"
        groups.setdefault(category, []).append(i)
    print("Net injection (MWh) by group: original, summer, change")
    for name, rows in groups.items():
        v, w = old[rows].sum(), new[rows].sum()
        print(f"{name:>16s} {v:12.2f} {w:12.2f} {w - v:+11.2f}")
    for key in (
        "cost",
        "battery_discharge_mwh",
        "battery_charge_mwh",
        "branch_loss_mwh",
        "solar_curtailed_mwh",
        "peak_loading_fraction",
        "interface_max_mw",
    ):
        v, w = first[key], second[key]
        print(f"{key}: {v:.6f} -> {w:.6f} ({w - v:+.6f})")
    e0, e1 = a["E_mwh"].sum(axis=0), b["E_mwh"].sum(axis=0)
    print(f"Max |fleet energy change|: {np.max(np.abs(e1 - e0)):.2f} MWh")
    print("Fleet energy (MWh): start, minimum, maximum, end")
    for label, e in [("Original", e0), ("Summer", e1)]:
        print(
            label,
            *(round(float(value), 3) for value in [e[0], e.min(), e.max(), e[-1]]),
        )


if __name__ == "__main__":
    compare()
