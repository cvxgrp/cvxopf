"""Read-only admission of existing Arizona AC trajectories; no CVXPY build."""

from hashlib import sha256
from types import SimpleNamespace
import numpy as np

from cvxopf.network import (
    make_branch_admittance,
    make_ybus_matpower,
    reindex_case_to_consecutive,
)
from experiments.gridsfm_arizona import day_run as dr, day_model as dm, adapter

STUDIES = {
    s.root.name: s
    for s in (
        dr.DAY,
        dr.WEEK,
        dr.EIA_WEEK,
        dr.PRICING_WEEK,
        dr.LOSSY_WEEK,
        dr.CYCLIC_WEEK,
    )
}


def load(name, arm):
    study = dr.WEEK_LONG if (name, arm) == ("week001", "long") else STUDIES[name]
    if arm not in study.arms:
        raise ValueError("Unregistered trajectory")
    folder = study.root / arm
    result = dr.accepted(folder)
    request = dr.run.read(folder / "request.json")
    ident = request["identity"]
    model, reactors, h = dr.case_data(study)
    ids = {k: sorted(model[k], key=int) for k in ("bus", "branch", "gen")}
    arrays = {
        k: sha256(np.asarray(h[k], dtype="<f8").tobytes()).hexdigest()
        for k in ("pd_mw", "qd_mvar", "solar_pu")
    }
    if (
        request["arm"] != arm
        or ident["ids"] != ids
        or arrays != ident["arrays"]
        or ident["reactors"] != {str(i): b for i, b in reactors.items()}
        or ident["hours"] != list(h["utc_start"])
        or ident["models"]["16h"] != dr.inputs.SHA256[dr.inputs.MODEL]
        or ident.get("fleet")
        != (dr.revised_fleet(model, throughput=study.throughput) if study.eia else None)
        or study.lossy != ("battery_losses" in ident)
        or study.cyclic != ("energy_boundary" in ident)
        or (study.cyclic and ident["energy_boundary"] != "free_cyclic_per_battery")
    ):
        raise ValueError("Model/trajectory mismatch")
    if study.lossy and ident["battery_losses"] != dm.LOSS_PARAMETERS:
        raise ValueError("Unrecognized losses")
    case, idx = reindex_case_to_consecutive(adapter.matpower_case(model, reactors))
    M = int(model["baseMVA"])
    T = len(h["utc_start"])
    gens = adapter._rows(model, "gen")
    branches = adapter._rows(model, "branch")
    bat = np.array(
        [
            j
            for j, g in enumerate(gens)
            if g["fuel_type"] == "battery" and arm != "generator"
        ],
        int,
    )
    solar = [j for j, g in enumerate(gens) if g["fuel_type"] == "solar"]

    def col(k):
        return np.tile([g[k] for g in gens], (T, 1)).astype(float)

    lo, hi = col("pmin"), col("pmax")
    hi[:, solar] = h["solar_pu"].T
    caps = np.zeros(0)
    if len(bat):
        assert tuple(gens[j]["index"] for j in bat) == dm.BATTERY_IDS
        caps = dm.battery_capacity_mwh(arm, eia=study.eia)
        if study.eia:
            hi[:, ids["gen"].index("51")] = 0.3
        lo[:, bat] = -hi[:, bat]
    cost = np.array([([0.0] * (3 - len(g["cost"])) + g["cost"]) for g in gens], float)
    v, objective = dr.read_point(folder)
    iface = model["interface"]["1"]
    (ref,) = np.flatnonzero(case["bus"][:, 1] == 3)
    assert M == 100 and T == (168 if study.weekly else 24) and np.all(cost[:, 0] >= 0)
    assert all(g["gen_status"] == 1 for g in gens) and all(
        g["br_status"] == 1 for g in branches
    )
    assert len(gens) == 78 and len(idx) == 730 and len(branches) == 1356
    assert np.all(lo <= hi) and abs(result["audit"]["cost"] - objective) < 0.1
    return SimpleNamespace(
        name=name,
        arm=arm,
        study=study,
        case=case,
        M=M,
        T=T,
        Y=make_ybus_matpower(case),
        adm=make_branch_admittance(case),
        ref=int(ref),
        p=v["Pg"].T,
        q=v["Qg"].T,
        z=(v["v"] * np.exp(1j * v["theta"])).T,
        pd=h["pd_mw"],
        qd=h["qd_mvar"],
        pmin=lo,
        pmax=hi,
        qmin=col("qmin"),
        qmax=col("qmax"),
        cost=cost,
        bat=bat,
        caps=caps,
        energy=v["E_mwh"].T if len(bat) else None,
        iface=np.array([ids["branch"].index(str(k)) for k in iface["branch_ids"]]),
        rate=np.array([r["rate_a"] for r in branches]),
        limit=iface["limit"],
        angmin=np.array([r["angmin"] for r in branches]),
        angmax=np.array([r["angmax"] for r in branches]),
        obj=result["audit"]["cost"],
        artifacts=result["artifacts"],
        hours=ident["hours"],
        arrays=arrays,
        buses=np.array([idx[g["gen_bus"]] for g in gens]),
        request=request,
    )
