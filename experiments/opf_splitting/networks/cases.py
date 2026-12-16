"""Synthetic operating conditions on native MATPOWER networks, not measured profiles."""

from dataclasses import replace

import numpy as np
import pandas as pd
from cvxopf import gen_from_matpower
from cvxopf.load import loads_from_matpower
from cvxopf.testcases import case9, case14, case30
from ..oracle import fixture as original

NETWORKS = {
    "case9": (case9, 9, (5, 7)),
    "tree9": (case9, 9, (5, 7)),
    "case14": (case14, 4, (9, 14)),
    "case30": (case30, 8, (7, 21)),
}
PROFILES = {
    "ramp": ([0.75, 1, 1.25], [1, 0.5, 0]),
    "valley": ([1.15, 0.70, 1.15], [0.25, 1, 0.25]),
}
CASES = tuple(f"{network}_{profile}" for network in NETWORKS for profile in PROFILES)


def fixture(name):
    network, profile = name.split("_")
    make_case, battery_bus, nd_buses = NETWORKS[network]
    demand, available = PROFILES[profile]
    case = make_case()
    if network == "tree9":
        rows = np.all(case["branch"][:, :2] == (5, 6), axis=1)
        if rows.sum() != 1:
            raise ValueError("Expected one Case9 line 5–6")
        case["branch"] = case["branch"][~rows]

    # Reuse the battery, ND ratings and build options; never inherit the old
    # fixed generator test bounds or the original Case9 load trajectories.
    kw = original("base")
    loads = []
    for u in loads_from_matpower(case["bus"]):
        if u.p_load_mw > 0:
            loads.append(replace(u, shedding_cost_per_mwh=10000.0))
        elif u.p_load_mw or u.q_load_mvar:
            raise ValueError("This screen assumes positive-P load channels")
    nd = [
        replace(u, bus=bus, device_id=f"nd{bus}", p_available=0.0)
        for u, bus in zip(kw["nondispatchable"], nd_buses, strict=True)
    ]

    def frame(mult, units, field):
        return pd.DataFrame(
            {u.device_id: np.asarray(mult) * getattr(u, field) for u in units}
        )

    kw.update(
        case=case,
        generators=gen_from_matpower(case["gen"], case["gencost"]),
        storage=[
            replace(
                kw["storage"][0], bus=battery_bus, device_id=f"battery{battery_bus}"
            )
        ],
        loads=loads,
        df_load_p=frame(demand, loads, "p_load_mw"),
        df_load_q=frame(demand, loads, "q_load_mvar"),
        nondispatchable=nd,
        df_nd=frame(available, nd, "apparent_power_rating"),
    )
    return kw
