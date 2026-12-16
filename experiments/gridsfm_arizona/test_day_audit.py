"""Solver-free AC and storage controls for the Arizona day and week audit."""

from copy import deepcopy
from types import SimpleNamespace

import cvxpy as cp
import numpy as np
import pytest

from . import inputs, replay
from .day_audit import audit_day
from .day_model import build_day
from .shunts import reconstruct_reactors


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    monkeypatch.setattr(
        cp.Problem, "solve", lambda *a, **kw: pytest.fail("unexpected solve")
    )


@pytest.fixture
def repeated(monkeypatch):
    """Tile a published operating point, not the chronological test inputs."""
    if not (inputs.INPUT_DIR / inputs.REFERENCE).exists():
        pytest.skip("fetch the Arizona 16h reference to exercise the day audit")
    model, ac = inputs.load_inputs(inputs.INPUT_DIR)
    reactors = reconstruct_reactors(model)
    primal = {}
    assign_graph = replay._assign_graph

    def tile(build, values):
        for key, value in values.items():
            primal[key] = np.repeat(value.reshape(-1, 1), 24, axis=1)
        return assign_graph(build, values)

    monkeypatch.setattr(replay, "_assign_graph", tile)
    replay.replay(model, ac, reactors)
    loads = sorted(model["load"].values(), key=lambda r: r["load_bus"])
    solar = [
        model["gen"][k]["pmax"]
        for k in sorted(model["gen"], key=int)
        if model["gen"][k]["fuel_type"] == "solar"
    ]
    day = dict(
        pd_mw=np.tile([100 * r["pd"] for r in loads], (24, 1)),
        qd_mvar=np.tile([100 * r["qd"] for r in loads], (24, 1)),
        solar_pu=np.tile(solar, (24, 1)).T,
        utc_start=[f"step-{h}" for h in range(24)],
    )
    return model, reactors, day, primal, 24 * ac["objective"]


def test_full_day_replay_and_perturbations(repeated):
    model, reactors, day, x, cost = repeated
    build = build_day("generator", model, reactors, day)

    def check():
        return audit_day("generator", model, reactors, day, build, x, cost)

    result = check()
    assert not result["failed"]
    with pytest.raises(ValueError, match="EIA sensitivity requires a storage week"):
        audit_day("generator", model, reactors, day, build, x, cost, eia=True)
    assert result["cost"] == pytest.approx(cost, abs=1e-6)
    assert result["battery_net_mwh"] == pytest.approx(22464, abs=1e-3)
    assert result["battery_energy_range_mwh"] is None
    assert result["interface_min_mw"] == pytest.approx(127.266593, abs=1e-6)
    assert result["peak_loading_fraction"] == pytest.approx(0.7377, abs=1e-4)
    assert result["peak_loading_utc_start"] == "step-0"
    assert result["hourly"]["battery_q_mvar"][0] == pytest.approx(79.18752, abs=1e-4)
    cost += 2
    assert check()["failed"] == ["cost"]
    cost -= 2

    # Change the source inputs after graph construction. A graph-only audit
    # would miss these violations: missing compensation, wrong night caps,
    # binding thermal/interface/angle constraints and load at the final hour.
    reactors.clear()
    day["solar_pu"][:, -1] = 0
    day["pd_mw"][-1, 0] += 1
    model["interface"]["1"]["limit"] = 1
    model["branch"]["515"]["rate_a"] = 0.5
    model["branch"]["515"]["angmin"] = 1
    assert set(check()["failed"]) == {
        "balance_mw",
        "balance_mvar",
        "pg_mw",
        "interface_mw",
        "thermal_mva",
        "angle_rad",
    }
    x["theta"] += 0.001
    x["branch_q_to_pu"][0, -1] += 1e-4
    x["branch_p_from_pu"][1, 2] += 1e-4
    x["Qg"][1, -1] = 20
    x["v"][0, 11] = 1.5
    assert {
        "graph",
        "leaf",
        "voltage_pu",
        "reference_rad",
        "qg_mvar",
        "terminal_mw",
        "terminal_mvar",
    } <= set(check()["failed"])
    x["Pg"][0, 2] = np.nan
    with pytest.raises(ValueError, match="invalid variable Pg"):
        check()


@pytest.fixture
def week():
    """Use two equal-voltage buses, no net injections and a tiny graph stub.

    #40 and #75 exchange energy in hour 0 and return it only in hour 167.
    All six internal midnights differ from 50% for both devices. The graph
    stub only checks dimensions and price; the audit must detect resets.
    """
    ids = [37, 40, 51, 57, 60, 63, 65, 71, 73, 74, 75, 84]
    capacity = [164, 105, 100, 30, 25, 50, 1040, 400, 300, 360, 100, 20]
    unit = dict(
        gen_bus=1,
        gen_status=1,
        fuel_type="battery",
        pmin=0,
        pmax=1,
        qmin=-1,
        qmax=1,
        cost=[1, 0],
    )
    gen = {str(i): unit for i in ids}
    gen["85"] = dict(unit, fuel_type="solar", cost=[])
    model = {
        "baseMVA": 100,
        "gen": gen,
        "shunt": {},
        "bus": {
            str(i): dict(bus_type=3 if i == 1 else 1, vmin=0.9, vmax=1.1)
            for i in (1, 2)
        },
        "branch": {
            "1": dict(
                f_bus=1,
                t_bus=2,
                br_r=0,
                br_x=0.1,
                tap=1,
                shift=0,
                g_fr=0,
                b_fr=0,
                g_to=0,
                b_to=0,
                rate_a=1,
                angmin=-1,
                angmax=1,
            )
        },
        "interface": {"1": dict(branch_ids=["1"], limit=21)},
    }
    day = dict(
        pd_mw=np.zeros((168, 2)),
        qd_mvar=np.zeros((168, 2)),
        solar_pu=np.zeros((1, 168)),
        utc_start=[f"h{h}" for h in range(168)],
    )
    x = dict(
        Pg=np.zeros((13, 168)),
        Qg=np.zeros((13, 168)),
        v=np.ones((2, 168)),
        theta=np.zeros((2, 168)),
        E_mwh=np.tile(capacity, (169, 1)).T / 2,
    )
    for end in ("from", "to"):
        for component in ("p", "q"):
            x[f"branch_{component}_{end}_pu"] = np.zeros((1, 168))
    x["v"][:, [36, 167]] = [0.999, 1.001]
    x["Pg"][1, [0, -1]] = [0.1, -0.1]
    x["Pg"][10] = -x["Pg"][1]
    x["D_pu"] = x["Pg"][:12].clip(min=0)
    x["E_mwh"][1, 1:-1] -= 10
    x["E_mwh"][10, 1:-1] += 10
    leaves = {k: cp.Variable(v.shape, name=k) for k, v in x.items()}
    graph = cp.Problem(
        cp.Minimize(cp.sum(leaves["D_pu"])), [v >= -1 for v in leaves.values()]
    )
    build = SimpleNamespace(prob=graph)
    return model, day, build, x


def test_week_carries_energy_across_each_midnight(week):
    model, day, build, x = week
    ids = sorted(
        int(k) for k, row in model["gen"].items() if row["fuel_type"] == "battery"
    )

    def check():
        return audit_day("short", model, {}, day, build, x, 0.2)

    result = check()
    assert result["failed"] == []
    assert result["min_vm_utc_start"] == "h36" and result["max_vm_utc_start"] == "h167"
    assert result["hourly"]["cost"] == [0.1] + [0] * 166 + [0.1]

    # Translate all 169 boundaries by half the additional energy capacity.
    # Only the three anonymous units change, including #75 but not #40.
    shift = {51: 150, 60: 37.5, 75: 150}
    offsets = np.array([shift.get(k, 0) for k in ids])[:, None]
    mapped = dict(x, E_mwh=x["E_mwh"] + offsets)
    long = audit_day("long", model, {}, day, build, mapped, 0.2)
    assert long["failed"] == [] and long["hourly"] == result["hourly"]
    assert long["fleet_energy_range_mwh"] == [1684.5, 1684.5]
    assert long["battery_energy_range_mwh"]["75"] == [200, 210]
    for endpoint in (0, -1):
        bad = dict(mapped, E_mwh=mapped["E_mwh"].copy())
        bad["E_mwh"][:, endpoint] = x["E_mwh"][:, endpoint]
        rejected = audit_day("long", model, {}, day, build, bad, 0.2)
        assert "endpoint_mwh" in rejected["failed"]
        assert rejected["residuals"]["endpoint_mwh"] == 150

    x["E_mwh"][:, 24:-1:24] = x["E_mwh"][:, :1]
    reset = check()
    assert set(reset["failed"]) == {"trajectory_mwh", "recurrence_mwh"}
    assert reset["residuals"]["trajectory_mwh"] == 10
    x["E_mwh"][1, -1] -= 1
    assert "endpoint_mwh" in check()["failed"]
    day["solar_pu"] = day["solar_pu"][:, :24]
    with pytest.raises(ValueError, match="solar_pu"):
        check()


def test_eia_week_limits_and_translation(week):
    model, day, build, x = week
    # Replace the test exchange with a full 30 MW discharge and recharge
    # for #51, balanced by #75, leaving all other units at half capacity.
    x["Pg"][:] = 0
    x["Pg"][2, [0, -1]] = [0.3, -0.3]
    x["Pg"][10] = -x["Pg"][2]
    x["D_pu"] = x["Pg"][:12].clip(min=0)
    x["E_mwh"][1] = 52.5
    x["E_mwh"][2] = 30
    x["E_mwh"][2, 1:-1] = 0
    x["E_mwh"][4] = 50
    x["E_mwh"][10, 1:-1] = 80
    x["Qg"][2] = 0.32
    x["Qg"][10] = -0.32

    def check(arm):
        return audit_day(arm, model, {}, day, build, x, 0.6, eia=True)

    short = check("short")
    assert not short["failed"]
    assert short["cost_by_generator"]["51"] == pytest.approx(0.3)
    assert short["fleet_energy_range_mwh"] == [1364.5, 1364.5]
    assert "endpoint_mwh" in audit_day("short", model, {}, day, build, x, 0.6)["failed"]
    x["E_mwh"][10] += 150
    long = check("long")
    assert not long["failed"] and long["hourly"] == short["hourly"]
    assert long["fleet_energy_range_mwh"] == [1514.5, 1514.5]
    assert model["gen"]["51"]["pmax"] == 1
    for t, p in ((0, 0.31), (-1, -0.31)):
        x["Pg"][2, t] = p
        assert check("long")["residuals"]["pg_mw"] == pytest.approx(1)
        x["Pg"][2, t] = np.sign(p) * 0.3


def test_throughput_prices_each_direction_and_checks_the_small_component(week):
    model, day, build, x = week
    x["E_mwh"][2] = 30
    x["E_mwh"][4] = 50
    # Add a large nonbattery cost so omitting the battery charge passes
    # the aggregate relative tolerance, but fails component accounting.
    model["gen"]["85"]["cost"] = [125_000]
    other = 168 * 125_000
    leaves = {v.name(): v for v in build.prob.variables()}
    term = cp.sum(2 * leaves["D_pu"] - leaves["Pg"][:12])
    build.expressions = {"battery_throughput_cost": term}
    build.prob = cp.Problem(cp.Minimize(other + term), build.prob.constraints)

    def check(total=other + 0.4):
        return audit_day(
            "short", model, {}, day, build, x, total, eia=True, throughput=True
        )

    result = check()
    assert not result["failed"]
    # Equal and opposite actions: zero net power, but 40 MWh throughput.
    assert result["battery_net_mwh"] == 0
    assert result["battery_throughput_cost"] == pytest.approx(0.4)
    assert result["cost_by_generator"]["40"] == pytest.approx(0.2)
    assert result["cost_by_generator"]["75"] == pytest.approx(0.2)
    assert result["hourly"]["cost"] == [125_000.2] + [125_000] * 166 + [125_000.2]
    assert check(other)["failed"] == ["battery_throughput_cost"]
    build.expressions["battery_throughput_cost"] = cp.sum(leaves["D_pu"])
    assert check()["failed"] == ["battery_throughput_cost"]
    build.expressions["battery_throughput_cost"] = term
    x["D_pu"][1, 0] += 2e-6  # 0.0002 MW, despite negligible cost error.
    assert check()["failed"] == ["epigraph_mw"]

    for arm, eia in (("short", False), ("long", True), ("generator", True)):
        with pytest.raises(ValueError, match="short EIA week"):
            audit_day(arm, model, {}, day, build, x, other, eia=eia, throughput=True)


def _lossy_powers(e):
    standing = (1 - 0.98 ** (1 / 730)) * e[:, :-1]
    change = np.diff(e, axis=1) + standing
    charge = np.maximum(change, 0) / 0.95
    discharge = np.maximum(-change, 0) * 0.95
    return charge, discharge, standing


@pytest.fixture
def lossy_week(week):
    """Prescribe the #40/#75 exchange in energy, then infer the grid powers."""
    model, day, build, x = week
    e = x["E_mwh"]
    e[2] = 30  # #51
    e[4] = 50  # #60
    # One same-bus source covers all losses, with a nonzero polynomial bid.
    day["solar_pu"][:] = 1
    model["gen"]["85"]["cost"] = [2, 125_000]
    leaves = {v.name(): v for v in build.prob.variables()}
    term = cp.sum(2 * leaves["D_pu"] - leaves["Pg"][:12])
    other = 168 * 125_000 + 2 * cp.sum(leaves["Pg"][-1])
    build.expressions = {"battery_throughput_cost": term}
    build.prob = cp.Problem(cp.Minimize(other + term), build.prob.constraints)
    return model, day, build, x, *_lossy_powers(e)


def _audit_lossy(data, overlap=0, *, cyclic=False):
    model, day, build, x, charge, discharge, _ = data
    # Additional conversion in both directions leaves the energy path intact.
    c = charge + overlap / 0.95**2
    d = discharge + overlap
    x["D_pu"] = d / 100
    x["Pg"][:12] = (d - c) / 100
    x["Pg"][-1] = -x["Pg"][:12].sum(axis=0)
    total = 168 * 125_000 + 2 * x["Pg"][-1].sum() + 0.01 * (c + d).sum()
    return audit_day(
        "short",
        model,
        {},
        day,
        build,
        x,
        total,
        eia=True,
        throughput=True,
        lossy=True,
        cyclic=cyclic,
    )


def test_lossy_cyclic_week_checks_individual_endpoints_and_start_bounds(lossy_week):
    model, day, build, x = lossy_week[:4]
    e = x["E_mwh"]
    e[1] += 5  # #40 starts and finishes at 57.5 MWh
    e[10] -= 2  # #75 starts and finishes at 48 MWh

    def check(cyclic=True):
        # Recompute grid powers after each change to preserve the dynamics.
        return _audit_lossy((model, day, build, x, *_lossy_powers(e)), cyclic=cyclic)

    result = check()
    assert not result["failed"]
    assert result["battery_self_discharge_mwh"] == pytest.approx(
        (1 - 0.98 ** (1 / 730)) * e[:, :-1].sum()
    )
    assert {"trajectory_mwh", "endpoint_mwh"} <= set(check(False)["failed"])
    with pytest.raises(ValueError, match="lossy"):
        audit_day(
            "short", model, {}, day, build, x, 0, eia=True, throughput=True, cyclic=True
        )

    # The fleet returns to its starting energy, but neither device does.
    e[1, -1] += 0.001
    e[10, -1] -= 0.001
    assert e[:, -1].sum() == pytest.approx(e[:, 0].sum())
    mismatch = check()
    assert mismatch["failed"] == ["endpoint_mwh"]
    assert mismatch["residuals"]["endpoint_mwh"] == pytest.approx(0.001)
    assert mismatch["limits"]["endpoint_mwh"] == 1e-4

    # Only the initial boundary exceeds the 20 MWh capacity by more than
    # 1e-4 MWh; the difference between the two endpoints is within tolerance.
    e[:, -1] = e[:, 0]
    e[11] = 20
    e[11, [0, -1]] += [1.2e-4, 5e-5]
    assert check()["failed"] == ["energy_box_mwh"]


def test_lossy_week_gross_throughput_and_loss_accounting(lossy_week):
    model, day, build, x, charge, discharge, standing = lossy_week
    result = _audit_lossy(lossy_week)
    assert not result["failed"]
    assert result["battery_charge_mwh"] == pytest.approx(charge.sum())
    assert result["battery_discharge_mwh"] == pytest.approx(discharge.sum())
    assert result["hourly"]["battery_charge_mw"] == pytest.approx(charge.sum(axis=0))
    assert result["hourly"]["battery_discharge_mw"] == pytest.approx(
        discharge.sum(axis=0)
    )
    assert result["hourly"]["battery_self_discharge_mw"] == pytest.approx(
        standing.sum(axis=0)
    )
    assert result["battery_self_discharge_mwh"] == pytest.approx(standing.sum())
    conversion = (charge - discharge - standing).sum()
    assert result["battery_conversion_loss_mwh"] == pytest.approx(conversion)
    assert result["battery_net_mwh"] == pytest.approx(-conversion - standing.sum())

    # A small accepted overlap accumulates to more than one cent over the
    # fleet-week, so pricing abs(net) would fail the independent fee check.
    overlap = _audit_lossy(lossy_week, 8e-4)
    assert not overlap["failed"]
    assert overlap["residuals"]["split_mw"] == pytest.approx(8e-4 / 0.95**2)
    gross = overlap["battery_charge_mwh"] + overlap["battery_discharge_mwh"]
    assert overlap["battery_throughput_cost"] == pytest.approx(0.01 * gross)
    assert 0.01 * (gross - np.abs(100 * x["Pg"][:12]).sum()) > 0.01
    assert _audit_lossy(lossy_week, 0.0011)["failed"] == ["split_mw"]
    build.expressions["battery_throughput_cost"] = cp.Constant(0)
    assert _audit_lossy(lossy_week)["failed"] == ["battery_throughput_cost"]
    with pytest.raises(ValueError, match="throughput"):
        audit_day("short", model, {}, day, build, x, 0, eia=True, lossy=True)


def test_lossy_week_rejects_split_errors_resets_and_per_device_drift(lossy_week):
    _, _, _, x, charge, discharge, _ = lossy_week
    for power, t in ((charge, 0), (discharge, -1)):
        # #40 discharges in the first hour and charges in the last.
        assert power[1, t] == 0
        power[1, t] = -0.001
        assert "split_nonnegative_mw" in _audit_lossy(lossy_week)["failed"]
        power[1, t] = 0

    e = x["E_mwh"]
    e[1, 24] += 10
    assert {"recurrence_mwh", "trajectory_mwh"} <= set(
        _audit_lossy(lossy_week)["failed"]
    )
    e[1, 24] -= 10
    e[1, -1] = -1
    assert {"endpoint_mwh", "energy_box_mwh"} <= set(_audit_lossy(lossy_week)["failed"])
    e[1, -1] = e[1, 0]

    # Equal and opposite sub-tolerance charge errors cancel in fleet totals.
    charge[1, 1:-1] += 5e-5
    charge[10, 1:-1] -= 5e-5
    drift = _audit_lossy(lossy_week)
    assert set(drift["failed"]) == {"trajectory_mwh", "energy_closure_mwh"}
    assert drift["residuals"]["energy_closure_mwh"] == pytest.approx(166 * 5e-5 * 0.95)


def test_cyclic_storage_and_its_long_embedding(repeated):
    """Synthetic witness: ordinary generators supply the original battery MW.

    This keeps the known AC point exactly balanced while two batteries at
    bus 566 exchange 10 MW. They return it in the last hour. Their summed
    energy is constant but individual signed changes and costs are nonzero.
    """
    original, reactors, day, x, _ = repeated
    model = deepcopy(original)
    gen = sorted(model["gen"], key=int)
    battery = [
        i for i, k in enumerate(gen) if model["gen"][k]["fuel_type"] == "battery"
    ]
    for i in battery:
        row = model["gen"][gen[i]]
        model["gen"][str(100 + i)] = dict(
            row, index=100 + i, fuel_type="gas", cost=[], ncost=0
        )
    x["Pg"] = np.vstack((x["Pg"], x["Pg"][battery]))
    x["Qg"] = np.vstack((x["Qg"], np.zeros((12, 24))))
    x["Pg"][battery] = 0
    x["Pg"][gen.index("40"), [0, -1]] = [0.1, -0.1]
    x["Pg"][gen.index("75"), [0, -1]] = [-0.1, 0.1]
    x["D_pu"] = np.maximum(x["Pg"][battery], 0)
    capacities = [164, 105, 100, 30, 25, 50, 1040, 400, 300, 360, 100, 20]
    x["E_mwh"] = np.tile(capacities, (25, 1)).T / 2
    x["E_mwh"][1, 1:-1] -= 10
    x["E_mwh"][10, 1:-1] += 10
    cost = sum(
        np.polyval(model["gen"][k]["cost"], max(p, 0))
        for i, k in enumerate(gen)
        for p in x["Pg"][i]
    )
    build = build_day("short", model, reactors, day)

    def check():
        return audit_day("short", model, reactors, day, build, x, cost)

    short = check()
    assert short["failed"] == []
    assert short["battery_charge_mwh"] == short["battery_discharge_mwh"] == 20
    assert short["battery_net_mwh"] == 0
    assert short["battery_energy_range_mwh"]["40"] == [42.5, 52.5]
    assert short["battery_energy_range_mwh"]["75"] == [50, 60]
    assert short["fleet_energy_range_mwh"] == [1347, 1347]
    assert short["cost_by_generator"]["40"] == pytest.approx(
        np.polyval(model["gen"]["40"]["cost"], 0.1)
    )
    mapped = dict(x, E_mwh=x["E_mwh"].copy())
    mapped["E_mwh"][[2, 4, 10]] += np.array([[150], [37.5], [150]])
    long = audit_day(
        "long",
        model,
        reactors,
        day,
        build_day("long", model, reactors, day),
        mapped,
        cost,
    )
    assert long["failed"] == [] and long["cost"] == short["cost"]

    # Small recurrence errors accumulate even when the endpoints match.
    x["E_mwh"][0] += np.minimum(np.arange(25), np.arange(24, -1, -1)) * 5e-5
    drift = check()
    assert (
        "trajectory_mwh" in drift["failed"] and "recurrence_mwh" not in drift["failed"]
    )
    x["E_mwh"][0, -1] = -1
    x["D_pu"][1, -1] = 0.1
    assert {
        "epigraph_mw",
        "recurrence_mwh",
        "energy_box_mwh",
        "endpoint_mwh",
        "cost",
    } <= set(check()["failed"])
