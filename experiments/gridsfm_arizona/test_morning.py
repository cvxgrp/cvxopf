"""Solver-free checks for the fixed-fleet morning comparison."""

import hashlib
import json
from copy import deepcopy

import pytest

from . import inputs
from .morning import prepare_morning


def test_pinned_morning_changes_only_demand_and_solar_availability():
    path = inputs.INPUT_DIR / "arizona_04h_model.json"
    if not path.exists():
        pytest.skip("04h Arizona model not cached")
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == (
        "054d32e6b257989e17388e93e9d92c1f5527819692778d4f0d6ee1d11503ab5b"
    )
    am = json.loads(raw)
    raw_pm = (inputs.INPUT_DIR / inputs.MODEL).read_bytes()
    assert hashlib.sha256(raw_pm).hexdigest() == inputs.SHA256[inputs.MODEL]
    pm = json.loads(raw_pm)
    result = prepare_morning(pm, am)

    assert pm == json.loads(raw_pm) and am == json.loads(raw)
    assert result["load"] == am["load"]
    base = result["baseMVA"]
    loads = result["load"].values()
    assert base * sum(r["pd"] for r in loads) == pytest.approx(5162.931)
    assert base * sum(r["qd"] for r in loads) == pytest.approx(2199.399396)
    assert len(result["gen"]) == 78 and "85" not in am["gen"]
    solar = [g for g in result["gen"].values() if g["fuel_type"] == "solar"]
    assert len(solar) == 28
    assert base * sum(g["pmax"] for g in solar) == pytest.approx(22.211)
    assert len(result["shunt"]) == 667
    assert result["shunt"] != am["shunt"]

    # Reverse just the permitted substitutions; every other field must match.
    result["load"] = pm["load"]
    for g in solar:
        old = pm["gen"][str(g["index"])]
        assert g["capacity_factor"] == 0.01
        assert g["pmax"] == am["gen"][str(g["index"])]["pmax"]
        g.update(pmax=old["pmax"], capacity_factor=old["capacity_factor"])
    assert result == pm


@pytest.fixture
def pair():
    pm = {
        "target_datetime": "2024-07-15T16:00",
        "name": "arizona",
        "baseMVA": 100.0,
        "per_unit": True,
        "branch": {},
        "interface": {},
        "bus": {},
        "shunt": {},
        "load": {"3": {"index": 3, "load_bus": 8, "pd": 1, "qd": 0}},
        "gen": {
            "85": {"index": 85, "fuel_type": "nuclear"},
            "7": {
                "index": 7,
                "gen_bus": 12,
                "fuel_type": "solar",
                "pmax_nameplate": 1,
                "capacity_factor": 0.52,
                "pmax": 0.52,
            },
        },
    }
    am = deepcopy(pm)
    am["target_datetime"] = "2024-07-15T04:00"
    del am["gen"]["85"]
    return pm, am


def test_reject_unmatched_ids_and_changed_device_identity(pair):
    pm, am = pair
    am["gen"]["8"] = am["gen"].pop("7")
    with pytest.raises(ValueError, match="gen IDs"):
        prepare_morning(pm, am)
    am["gen"]["7"] = am["gen"].pop("8")
    am["load"]["3"]["load_bus"] = 9
    with pytest.raises(ValueError, match="load row 3"):
        prepare_morning(pm, am)


def test_reject_inconsistent_solar_capacity(pair):
    pm, am = pair
    am["gen"]["7"]["capacity_factor"] = 0.01
    with pytest.raises(ValueError, match="solar availability"):
        prepare_morning(pm, am)
