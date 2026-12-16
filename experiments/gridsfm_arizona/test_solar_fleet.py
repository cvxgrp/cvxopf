"""Solver-free checks on the Arizona solar census and proposed connections."""

from collections import Counter
import csv
from pathlib import Path

import pytest

from . import inputs, snapshots

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "generator_sources"


def read(table):
    with (DATA / f"SOLAR_{table}_2024.csv").open(newline="") as stream:
        return list(csv.DictReader(stream))


def test_inventory_and_vintage():
    units = read("UNITS")
    sites = read("PLANTS")
    assert len({(r["plant"], r["unit"]) for r in units}) == len(units) == 150
    assert len({r["plant"] for r in sites}) == len(sites) == 109
    assert {r["plant"] for r in units} == {r["plant"] for r in sites}
    assert Counter(r["july"] for r in units) == dict(
        in_scope=144, later_start=3, out_of_service=3
    )
    active = [u for u in units if u["status"] == "OP" and u["start"] < "2024-07"]
    assert [u for u in units if u["july"] == "in_scope"] == active
    assert {r["plant"] for r in units if r["july"] == "later_start"} == {
        "60572",
        "66637",
        "67799",
    }
    assert Counter(r["mover"] for r in active) == {"PV": 142, "CP": 2}
    assert {r["plant"] for r in active if r["mover"] == "CP"} == {"56812"}
    assert sum(float(u["nameplate_mw"]) for u in active) == pytest.approx(4657.2)
    assert sum(bool(u["reported_930a"]) for u in active) == 130
    assert sum(
        float(u["nameplate_mw"]) for u in active if u["old_gen"]
    ) == pytest.approx(609.1)
    for p in sites:
        members = [u for u in active if u["plant"] == p["plant"]]
        assert int(p["july_units"]) == len(members)
        assert float(p["july_nameplate_mw"]) == pytest.approx(
            sum(float(u["nameplate_mw"]) for u in members)
        )
        assert p["old_solar_gens"] == ";".join(
            sorted(u["old_gen"] for u in members if u["old_gen"])
        )


def test_project_ratings_and_screening():
    july = {r["plant"]: r for r in read("PLANTS") if int(r["july_units"])}
    assert len(july) == 106
    assert {
        i: float(p["july_equipment_mw"])
        for i, p in july.items()
        if p["july_equipment_mw"] != p["july_nameplate_mw"]
    } == {"57373": 290, "64426": 100, "65956": 88, "66627": 260}
    assert sum(float(p["july_equipment_mw"]) for p in july.values()) == pytest.approx(
        4305.5
    )
    assert {i for i, p in july.items() if p["site_source"] == "EIA"} == {
        "141",
        "57775",
        "67964",
        "56812",
    }
    assert {
        i for i, p in july.items() if p["disposition_923_direct_only"] == "True"
    } == {"62643", "64404"}
    assert {i for i, p in july.items() if not p["bus"]} == {"57790", "63349"}
    assert sum(
        float(p["july_equipment_mw"]) for p in july.values() if p["bus"]
    ) == pytest.approx(4258.1)
    assert july["60827"]["original_buses"] == "769" and july["60827"]["bus"] == "518"
    assert july["60467"]["original_buses"] == "239" and july["60467"]["bus"] == "218"
    assert july["66263"]["nearest"] != "608" and july["66263"]["bus"] == "608"
    assert july["66627"]["other_gens"] == "65" and not july["66627"]["old_solar_gens"]


def test_actual_buses_and_units():
    if not (inputs.INPUT_DIR / inputs.MODEL).exists():
        pytest.skip("requires original GridSFM input")
    model = snapshots.load_model("16h")
    generators = {
        g["index"]: g for g in model["gen"].values() if g["fuel_type"] == "solar"
    }
    previously_matched = {
        int(u["old_gen"]): (u["plant"], u["unit"])
        for u in read("UNITS")
        if u["old_gen"]
    }
    assert previously_matched == {
        i: (g["eia_plant_id"], g["eia_generator_id"])
        for i, g in generators.items()
        if g.get("eia_generator_id")
    }
    assert len(generators) == 28 and len(previously_matched) == 10
    for p in read("PLANTS"):
        if p["bus"]:
            b = model["bus"][p["bus"]]
            assert b["bus_i"] == int(p["bus"]) and b["base_kv"] == float(p["bus_kv"])
            assert b["bus_type"] != 4 and float(p["km"]) <= 15
        else:
            assert p["mapping"] == "unresolved" and float(p["nearest_km"]) > 15


def test_reconstruct_fleet():
    paths = (
        "battery_sources/eia8602024.zip",
        "generator_sources/f923_2024.zip",
        "solar_inputs/az_projects.json",
        "generator_sources/EIA_930A_2024.xlsx",
        "inputs/arizona_model.json",
    )
    if not all((ROOT / "results" / p).exists() for p in paths):
        pytest.skip("requires the solar inventory source archives")
    pytest.importorskip("openpyxl")
    from .generator_sources import solar_fleet as fleet

    sites, units = fleet.build()
    for name, rows in (("PLANTS", sites), ("UNITS", units)):
        assert fleet.encode(rows) == (DATA / f"SOLAR_{name}_2024.csv").read_bytes()
    with pytest.raises(ValueError, match="ambiguous"):
        fleet.unique(units + [units[0]], lambda u: (u["plant"], u["unit"]))
    with pytest.raises(ValueError, match="missing tie"):
        fleet.connection(
            66627,
            (33, -112),
            [500],
            dict(bus={"710": dict(bus_type=1, lat=33, lon=-112)}, branch={}),
            [],
        )
