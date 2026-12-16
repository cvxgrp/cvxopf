"""Non-solving checks of the matched network and profile fixtures."""

import numpy as np
import pytest
from scipy.sparse.csgraph import connected_components

from cvxopf import gen_from_matpower
from cvxopf.testcases import case9, case14, case30
from experiments.opf_splitting.networks.cases import CASES, fixture
from tests.socp_matched import json_value

NETWORKS = {
    "case9": (case9, 1, 9, [5, 7]),
    "tree9": (case9, 0, 9, [5, 7]),
    "case14": (case14, 7, 4, [9, 14]),
    "case30": (case30, 12, 8, [7, 21]),
}
PROFILES = {
    "ramp": ([0.75, 1, 1.25], [1, 0.5, 0]),
    "valley": ([1.15, 0.70, 1.15], [0.25, 1, 0.25]),
}


@pytest.mark.parametrize("network", NETWORKS)
@pytest.mark.parametrize("profile", PROFILES)
def test_matched_fixture(network, profile):
    name = f"{network}_{profile}"
    assert name in CASES and len(CASES) == 8
    kw = fixture(name)
    source, cycles, battery_bus, renewable_buses = NETWORKS[network]
    native = source()
    if network == "tree9":
        edges = native["branch"]
        native["branch"] = edges[~np.all(edges[:, :2] == [5, 6], axis=1)]
        matched = fixture(f"case9_{profile}") | {"case": native}
        assert json_value(kw) == json_value(matched)
    assert json_value(kw["case"]) == json_value(native)
    assert kw["generators"] == gen_from_matpower(native["gen"], native["gencost"])
    graph = np.zeros((len(native["bus"]),) * 2)
    i, j = native["branch"][:, :2].astype(int).T - 1
    graph[i, j] = 1
    assert connected_components(graph, directed=False)[0] == 1
    assert len(i) - len(graph) + 1 == cycles

    demand, availability = PROFILES[profile]
    assert (kw["T"], kw["delta"]) == (3, 1)
    buses = native["bus"][native["bus"][:, 2] > 0]
    assert [u.bus for u in kw["loads"]] == buses[:, 0].tolist()
    assert all(
        u.shedding_cost_per_mwh == 10000 and u.max_shed_fraction == 1
        for u in kw["loads"]
    )
    for key, column in [("df_load_p", 2), ("df_load_q", 3)]:
        assert list(kw[key]) == [u.device_id for u in kw["loads"]]
        np.testing.assert_allclose(kw[key], np.outer(demand, buses[:, column]))
    nd = kw["nondispatchable"]
    assert [u.bus for u in nd] == renewable_buses
    assert [u.apparent_power_rating for u in nd] == [25, 15]
    assert list(kw["df_nd"]) == [u.device_id for u in nd]
    np.testing.assert_allclose(kw["df_nd"], np.outer(availability, [25, 15]))
    assert kw["df_nd"].to_numpy().sum() == 60
    (battery,) = kw["storage"]
    assert battery.bus == battery_bus
    assert (battery.apparent_power_rating, battery.capacity) == (10, 40)
    assert (battery.initial_soc, battery.terminal_soc, battery.aging_weight) == (
        20,
        18,
        0.01,
    )
    assert battery.terminal_constraint == "equality"
