"""Assigned-state checks for Arizona's day and week models, without an optimizer."""

import cvxpy as cp
import numpy as np
import pytest

from . import inputs
from .day_model import (
    BATTERY_IDS,
    LOSS_PARAMETERS,
    battery_capacity_mwh,
    build_day,
    build_week,
)
from .shunts import reconstruct_reactors
from .snapshots import load_model


def _rows(build, *names):
    return [
        c
        for c in build.prob.constraints
        if {v.name() for v in c.variables()} == set(names)
    ]


def _error(build, *names):
    return max(float(np.max(c.violation())) for c in _rows(build, *names))


@pytest.fixture
def source(monkeypatch):
    if not (inputs.INPUT_DIR / inputs.MODEL).exists():
        pytest.skip("16h model not cached")
    monkeypatch.setattr(
        cp.Problem, "solve", lambda *a, **kw: pytest.fail("unexpected solve")
    )
    model = load_model("16h")
    generators = [model["gen"][k] for k in sorted(model["gen"], key=int)]
    # Vary both coordinates so a transposition or a row permutation is visible.
    demand = np.arange(24 * 730).reshape(24, 730) / 1000.0
    solar = np.array(
        [g["pmax_nameplate"] for g in generators if g["fuel_type"] == "solar"]
    )
    day = dict(
        pd_mw=demand, qd_mvar=0.3 * demand, solar_pu=solar[:, None] * np.arange(24) / 24
    )
    return model, generators, day


def test_duration_assignments():
    short, long = [battery_capacity_mwh(arm) for arm in ("short", "long")]
    assert BATTERY_IDS == (37, 40, 51, 57, 60, 63, 65, 71, 73, 74, 75, 84)
    np.testing.assert_array_equal(
        short, [164, 105, 100, 30, 25, 50, 1040, 400, 300, 360, 100, 20]
    )
    np.testing.assert_array_equal(
        (long - short) / 2, [0, 0, 150, 0, 37.5, 0, 0, 0, 0, 0, 150, 0]
    )
    assert (short.sum(), long.sum()) == (2694, 3369)


def _week(day):
    week = dict(
        pd_mw=np.tile(day["pd_mw"], (7, 1)),
        qd_mvar=np.tile(day["qd_mvar"], (7, 1)),
        solar_pu=np.tile(day["solar_pu"], (1, 7)),
    )
    # Distinguish the last hour of the week from a tiled first-day profile.
    week["solar_pu"][:, -1] *= 0.5
    return week


@pytest.mark.parametrize("arm,unit75_mwh", [("short", 100), ("long", 400)])
def test_week_eia_ratings(source, arm, unit75_mwh):
    model, gens, day = source
    b = build_week(arm, model, reconstruct_reactors(model), _week(day), eia=True)
    assert model == load_model("16h")
    battery = [i for i, g in enumerate(gens) if g["fuel_type"] == "battery"]
    capacity = np.array(
        [164, 105, 60, 30, 100, 50, 1040, 400, 300, 360, unit75_mwh, 20]
    )
    np.testing.assert_array_equal(battery_capacity_mwh(arm, eia=True), capacity)
    energy = b.variables["E_mwh"]
    energy.value = np.repeat(capacity[:, None] / 2, 169, axis=1)
    assert _error(b, "E_mwh") == 0
    energy.value[:, 24] = capacity
    assert _error(b, "E_mwh") == 0
    for i in range(len(battery)):
        energy.value[i, 24] += 1
        assert _error(b, "E_mwh") == 1
        energy.value[i, 24] -= 1

    # Check actual charge/discharge rows at the two limits and just outside.
    pg = b.variables["Pg"]
    pg.value = np.tile([g["pmin"] for g in gens], (168, 1)).T
    limit = np.array([41, 35, 30, 15, 25, 50, 260, 100, 100, 90, 100, 20]) / 100
    pg.value[battery, 0] = -limit
    pg.value[battery, 1] = limit
    assert _error(b, "Pg") < 1e-12
    for row in battery:
        for t, delta in ((0, -0.01), (1, 0.01)):
            pg.value[row, t] += delta
            assert _error(b, "Pg") == pytest.approx(0.01)
            pg.value[row, t] -= delta
    for key, bound in (("Qgmin", "qmin"), ("Qgmax", "qmax")):
        np.testing.assert_allclose(b.data[key], [g[bound] for g in gens])
    b.variables["D_pu"].value = np.maximum(pg.value[battery], 0)
    assert "battery_throughput_cost" not in b.expressions
    assert b.expressions["battery_discharge_cost"].value == pytest.approx(
        sum(np.polyval(gens[i]["cost"], p) for i, p in zip(battery, limit, strict=True))
    )


def test_week_throughput_replaces_battery_bids(source):
    model, gens, day = source
    reactors = reconstruct_reactors(model)
    week = _week(day)
    for arm, eia in (("short", False), ("long", False), ("long", True)):
        with pytest.raises(ValueError, match="EIA short week"):
            build_week(arm, model, reactors, week, eia=eia, throughput=True)

    b = build_week("short", model, reactors, week, eia=True, throughput=True)
    cost = b.expressions["battery_throughput_cost"]
    assert cost.is_affine() and "battery_discharge_cost" not in b.expressions
    battery = [i for i, g in enumerate(gens) if g["fuel_type"] == "battery"]
    pg, discharge = b.variables["Pg"], b.variables["D_pu"]
    pg.value = np.tile([g["pmin"] for g in gens], (168, 1)).T
    discharge.value = np.zeros((12, 168))
    baseline = b.prob.objective.value
    # Unequal amounts intentionally distinguish |P| from twice discharge,
    # which would give the same total on an energy-neutral trajectory.
    pg.value[battery[0], 0] = -0.12
    pg.value[battery[1], 0] = 0.03
    pg.value[battery[0], 167] = 0.05
    discharge.value = np.maximum(pg.value[battery], 0)
    assert _error(b, "Pg") < 1e-12 and _error(b, "D_pu", "Pg") == 0
    assert cost.value == pytest.approx(0.01 * (12 + 3 + 5))
    assert b.prob.objective.value - baseline == pytest.approx(cost.value, abs=1e-7)
    # The existing epigraph must still penalize slack, not just price |P|.
    discharge.value[0, 0] += 0.01
    assert cost.value == pytest.approx(0.22)


@pytest.mark.parametrize("cyclic", [False, True])
def test_week_lossy_storage(source, cyclic):
    model, gens, day = source
    reactors = reconstruct_reactors(model)
    week = _week(day)
    with pytest.raises(ValueError, match="require the lossy week"):
        build_week(
            "short", model, reactors, week, eia=True, throughput=True, cyclic=True
        )
    for arm, eia, price in (
        ("short", True, False),
        ("short", False, True),
        ("long", True, True),
    ):
        with pytest.raises(ValueError, match="throughput pricing"):
            build_week(
                arm,
                model,
                reactors,
                week,
                eia=eia,
                throughput=price,
                lossy=True,
                cyclic=cyclic,
            )

    b = build_week(
        "short",
        model,
        reactors,
        week,
        eia=True,
        throughput=True,
        lossy=True,
        cyclic=cyclic,
    )
    assert LOSS_PARAMETERS == dict(
        charge_efficiency=0.95, discharge_efficiency=0.95, self_discharge_per_month=0.02
    )
    assert b.prob.is_dnlp()
    assert len(b.prob.variables()) == 14
    assert "battery_discharge_cost" not in b.expressions
    cost = b.expressions["battery_throughput_cost"]
    assert cost.is_affine() and b.prob.objective.is_dcp()
    # All rows involving the storage device leaves remain affine, including
    # the rectangular P/Q limits and the single pair of nodal injections.
    for row in b.prob.constraints:
        if {"Pg", "Qg", "E_mwh", "D_pu"} & {v.name() for v in row.variables()}:
            assert row.is_dcp() and row.expr.is_affine()
    assert len(_rows(b, "p", "Pg")) == len(_rows(b, "q", "Qg")) == 1
    for key, bound in (("Qgmin", "qmin"), ("Qgmax", "qmax")):
        np.testing.assert_allclose(b.data[key], [g[bound] for g in gens])

    battery = [i for i, g in enumerate(gens) if g["fuel_type"] == "battery"]
    pg, energy, discharge = (b.variables[k] for k in ("Pg", "E_mwh", "D_pu"))
    assert energy.shape == (12, 169) and discharge.shape == (12, 168)
    pg.value = np.tile([g["pmin"] for g in gens], (168, 1)).T
    discharge.value = np.zeros((12, 168))
    baseline = b.prob.objective.value
    # Each device discharges 2 MW, charges 1 MW, idles for 165 hours, then
    # restores its own initial energy in the final hour. Compute independently.
    r = 0.98 ** (1 / 730)
    capacity = battery_capacity_mwh("short", eia=True)
    initial = capacity * (np.linspace(0.26, 0.8, 12) if cyclic else 0.5)
    e = np.empty((12, 169))
    e[:, 0] = e[:, -1] = initial
    e[:, 1] = r * initial - 2 / 0.95
    e[:, 2:168] = (r * e[:, 1] + 0.95)[:, None] * r ** np.arange(166)
    recharge = (initial - r * e[:, 167]) / 0.95
    energy.value = e
    pg.value[battery, 0] = 0.02
    pg.value[battery, 1] = -0.01
    pg.value[battery, -1] = -recharge / 100
    discharge.value[:, 0] = 0.02
    dynamic = ("E_mwh", "D_pu", "Pg")
    for names in (("Pg",), ("E_mwh",), ("D_pu",), ("D_pu", "Pg"), dynamic):
        assert _error(b, *names) < 1e-12
    assert cost.value == pytest.approx(0.01 * (12 * 3 + recharge.sum()))
    assert b.prob.objective.value - baseline == pytest.approx(cost.value, abs=1e-7)

    # One MW of overlap at unchanged net power incurs both losses and cost.
    original = cost.value
    discharge.value[0, 24] = 0.01
    assert _error(b, *dynamic) == pytest.approx(1 / 0.95 - 0.95)
    assert cost.value - original == pytest.approx(0.02)
    for t in (0, 168):
        energy.value[:2, t] += [1, -1]
        assert _error(b, "E_mwh") == pytest.approx(1)
        energy.value[:2, t] -= [1, -1]
    if cyclic:
        # Keep the endpoints equal while violating every box in turn,
        # including the newly free initial coordinates.
        boxes = [
            c for c in _rows(b, "E_mwh") if isinstance(c, cp.constraints.Inequality)
        ]
        assert len(boxes) == 2
        for level in (-1, capacity[:, None] + 1):
            energy.value = np.broadcast_to(level, energy.shape)
            violation = np.maximum(*[c.violation() for c in boxes])
            np.testing.assert_array_equal(violation, np.ones((12, 169)))


@pytest.mark.parametrize("arm", ["short", "long"])
def test_week_carries_energy_across_all_six_midnights(source, arm):
    model, gens, day = source
    reactors = reconstruct_reactors(model)
    week = _week(day)
    with pytest.raises(ValueError, match="short or long"):
        build_week("generator", model, reactors, week)
    with pytest.raises(ValueError, match="week array shape"):
        build_week(arm, model, reactors, week | {"solar_pu": day["solar_pu"]})
    with pytest.raises(ValueError, match="day array shape"):
        build_day(arm, model, reactors, week)

    b = build_week(arm, model, reactors, week)
    assert b.prob.is_dnlp()
    assert b.expressions["gridsfm_angle_difference_rad"].shape == (1356, 168)
    assert b.expressions["gridsfm_interface_p_from_pu"].shape == (168,)
    solar = [i for i, g in enumerate(gens) if g["fuel_type"] == "solar"]
    bat = [i for i, g in enumerate(gens) if g["fuel_type"] == "battery"]
    pg, energy, discharge = (b.variables[k] for k in ("Pg", "E_mwh", "D_pu"))
    assert energy.shape == (12, 169) and discharge.shape == (12, 168)
    pg.value = np.tile([g["pmin"] for g in gens], (168, 1)).T
    pg.value[solar] = week["solar_pu"]
    # Charge 1 MW in the last hour of July 15, hold through the following
    # six midnights, and discharge in the last hour of July 21.
    pg.value[bat, 23] = -0.01
    pg.value[bat, 167] = 0.01
    discharge.value = np.maximum(pg.value[bat], 0)
    energy.value = np.repeat(battery_capacity_mwh("short")[:, None] / 2, 169, axis=1)
    energy.value[:, 24:168] += 1
    if arm == "long":
        # Map the same dispatch to long: shift *all* boundaries by half the
        # added capacity, independently of the builder's duration table.
        assert _error(b, "E_mwh") == pytest.approx(150)
        for unit, shift in ((51, 150), (60, 37.5), (75, 150)):
            energy.value[BATTERY_IDS.index(unit), :] += shift
    half = battery_capacity_mwh(arm) / 2
    np.testing.assert_array_equal(energy.value[:, 0], half)
    np.testing.assert_array_equal(energy.value[:, 168], half)
    assert b.prob.objective.value == pytest.approx(
        sum(
            np.polyval(g["cost"], np.maximum(pg.value[i], 0)).sum()
            for i, g in enumerate(gens)
            if g["cost"]
        )
    )
    for names in (("Pg",), ("E_mwh",), ("E_mwh", "Pg"), ("D_pu", "Pg")):
        assert _error(b, *names) < 1e-12

    pg.value[solar[0], 167] += 0.01
    assert _error(b, "Pg") == pytest.approx(0.01)
    energy.value[0, 24] -= 1
    assert _error(b, "E_mwh", "Pg") == pytest.approx(1.0)
    # A fleet-neutral change still violates each device's endpoint.
    for boundary in (0, 168):
        energy.value[:2, boundary] += [1, -1]
        assert _error(b, "E_mwh") == pytest.approx(1.0)
        energy.value[:2, boundary] -= [1, -1]


@pytest.mark.parametrize("arm", ["generator", "short", "long"])
def test_hourly_bounds_nodal_injection_and_costs(source, arm):
    model, gens, day = source
    b = build_day(arm, model, reconstruct_reactors(model), day)
    assert not b.numerical_preparation.enabled
    solar = [i for i, g in enumerate(gens) if g["fuel_type"] == "solar"]
    battery = [i for i, g in enumerate(gens) if g["fuel_type"] == "battery"]
    pg, qg = b.variables["Pg"], b.variables["Qg"]
    pg.value = np.tile([g["pmin"] for g in gens], (24, 1)).T
    pg.value[solar] = day["solar_pu"]
    # A zero cap has just one equality per unit. Daylight can exceed the
    # snapshot limit; reactive support is still available at zero real power.
    fixed = [c for c in _rows(b, "Pg") if isinstance(c, cp.constraints.Equality)]
    assert len(fixed) == 1 and fixed[0].size == 28
    assert sum(c.size for c in _rows(b, "Pg")) == 2 * (78 * 24 - 28) + 28
    assert _error(b, "Pg") < 1e-12
    for t in (0, 23):
        pg.value[solar[1], t] += 0.01
        assert _error(b, "Pg") == pytest.approx(0.01)
        pg.value[solar[1], t] -= 0.01
    for limit in ("qmin", "qmax"):
        qg.value = np.tile([g[limit] for g in gens], (24, 1)).T
        assert _error(b, "Qg") < 1e-12
        qg.value[battery[0], 0] += -0.01 if limit == "qmin" else 0.01
        assert _error(b, "Qg") == pytest.approx(0.01)

    if arm == "generator":
        original = b.prob.objective.value
        assert "D_pu" not in b.variables and "E_mwh" not in b.variables
        pg.value[battery, 0] = -0.01
        assert _error(b, "Pg") == pytest.approx(0.01)
        pg.value[battery, 0] = 0.01
        assert b.prob.objective.value - original == pytest.approx(
            sum(np.polyval(gens[i]["cost"], 0.01) for i in battery)
        )
        return

    energy, discharge = b.variables["E_mwh"], b.variables["D_pu"]
    capacity = battery_capacity_mwh(arm)
    energy.value = np.repeat(capacity[:, None] / 2, 25, axis=1)
    discharge.value = np.zeros((12, 24))
    original = b.prob.objective.value
    # Unit-specific charging and discharging, including distinct powers
    # for the two source rows at bus 566. Positive Pg depletes storage.
    mw = 1 + np.arange(12) / 2
    pg.value[battery, 0] = -mw / 100
    pg.value[battery, -1] = mw / 100
    discharge.value[:, -1] = mw / 100
    energy.value[:, 1:-1] += mw[:, None]
    assert _error(b, "Pg") < 1e-12
    assert _error(b, "E_mwh") < 1e-12
    assert _error(b, "D_pu") < 1e-12
    assert _error(b, "E_mwh", "Pg") < 1e-12
    assert _error(b, "D_pu", "Pg") < 1e-12
    assert b.prob.objective.value - original == pytest.approx(
        sum(np.polyval(gens[i]["cost"], mw[j] / 100) for j, i in enumerate(battery))
    )
    p = -day["pd_mw"].T / 100
    bus = {int(k): i for i, k in enumerate(sorted(model["bus"], key=int))}
    for i, g in enumerate(gens):
        p[bus[g["gen_bus"]]] += pg.value[i]
    b.variables["p"].value = p
    assert _error(b, "p", "Pg") < 1e-12
    energy.value[0, 1] -= 2
    assert _error(b, "E_mwh", "Pg") == pytest.approx(2.0)
    discharge.value[0, -1] = 0
    assert _error(b, "D_pu", "Pg") == pytest.approx(0.01)
    energy.value[0, -1] += 1
    assert _error(b, "E_mwh") >= 1


def test_hourly_network_overlay_and_both_thermal_ends(source):
    model, _, day = source
    b = build_day("generator", model, reconstruct_reactors(model), day)
    keys = sorted(model["branch"], key=int)
    branch = model["branch"]["89"]
    theta = b.variables["theta"]
    buses = sorted(model["bus"], key=int)
    theta.value = np.zeros((730, 24))
    theta.value[buses.index(str(branch["f_bus"])), 3] = branch["angmax"] + 0.01
    angle = b.expressions["gridsfm_angle_difference_rad"].value
    assert angle[keys.index("89"), 3] == pytest.approx(branch["angmax"] + 0.01)
    assert _error(b, "theta") >= 0.009
    for end in ("from", "to"):
        p, q = (f"branch_{k}_{end}_pu" for k in ("p", "q"))
        for name in (p, q):
            b.expressions[name].value = np.zeros((1356, 24))
        b.expressions[q].value[keys.index("89"), 22] = branch["rate_a"]
        assert _error(b, p, q) < 1e-12
        b.expressions[q].value[keys.index("89"), 22] += 0.01
        assert _error(b, p, q) > 0
    pf = b.expressions["branch_p_from_pu"]
    pf.value[keys.index("89"), [2, 8]] = [22, -23]
    pf.value[keys.index("92"), 2] = -1
    interface = b.expressions["gridsfm_interface_p_from_pu"].value
    assert interface.shape == (24,)
    assert interface[[2, 8]].tolist() == [21, -23]
    assert _error(b, "branch_p_from_pu") == pytest.approx(2)
