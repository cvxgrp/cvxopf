"""Storage inventory checks without any prior operating case or solver."""

from collections import Counter
import csv
from math import fsum

import pytest

from . import fleet, storage


def review(name):
    with (storage.HERE / name).open() as source:
        return list(csv.DictReader(source))


def test_inventory_and_dates():
    rows = review("STORAGE.csv")
    assert len({(r["plant_code"], r["generator_id"]) for r in rows}) == len(rows) == 80
    batteries = [r for r in rows if r["prime_mover"] == "BA"]
    assert Counter(r["sheet"] for r in batteries) == {
        "Operable": 33,
        "Proposed": 44,
        "Retired and Canceled": 1,
    }
    active = [r for r in batteries if r["july_scope"] == "operating"]
    assert len(active) == 28 and {r["chemistry"] for r in active} == {"LIB"}
    assert {r["plant_code"] for r in batteries if r["july_scope"] == "unresolved"} == {
        "66333",
        "61861",
    }
    assert Counter(r["coupling"] for r in active) == {"AC": 23, "DC": 1, "": 4}
    assert [
        fsum(float(r[k]) for r in active)
        for k in (
            "charge_mw",
            "discharge_mw",
            "nameplate_mwh",
            "nameplate_mvar",
        )
    ] == [1772, 1774, 6537.2, 652.8]
    assert [r["plant_code"] for r in active if r["charge_mw"] != r["discharge_mw"]] == [
        "61197"
    ]
    assert [
        (r["plant_code"], r["unmatched_az_ids"])
        for r in active
        if r["unmatched_az_ids"]
    ] == [
        ("57997", "57991:PV2"),
    ]


def test_plant_energy_and_hybrid_links():
    rows = review("STORAGE_PLANTS.csv")
    assert Counter(r["prime_mover"] for r in rows) == {"BA": 32, "CP": 1, "PS": 3}
    assert len({r["row_923"] for r in rows}) == len(rows)
    ba = {r["plant_code"]: r for r in rows if r["prime_mover"] == "BA"}
    assert ba["60964"]["generator_ids"] == "AEPB1;TRIB1"
    assert float(ba["60964"]["linked_pv_summer_mw"]) == 20
    assert ba["66716"]["same_code_july_pv"] == ""
    assert ba["66716"]["linked_july_pv"] == "63476:SAINT"
    assert ba["57997"]["linked_july_pv"] == "57997:PV1"
    assert ba["57997"]["same_code_july_pv"] == "57997:PV1;57997:PV2"
    candidates = [
        r
        for r in ba.values()
        if r["july_scope"] == "operating" and float(r["candidate_pv_summer_mw"])
    ]
    assert len(candidates) == 24
    assert fsum(float(r["candidate_pv_summer_mw"]) for r in candidates) == 1681.2
    assert ba["62964"]["july_input_mwh"] == ""
    assert ba["60964"]["july_input_mwh"] == "0"
    assert ba["66333"]["first_nonzero_month_2024"] == "7"
    populated = [r for r in ba.values() if r["july_net_mwh"]]
    assert len(populated) == 29
    assert [
        sum(int(r[k]) for r in populated)
        for k in (
            "july_input_mwh",
            "july_gross_mwh",
            "july_net_mwh",
        )
    ] == [193987, 167972, -26016]
    assert ba["66716"]["gross_minus_input_minus_net_mwh"] == "1"


def test_bad_keys_fail_closed():
    with pytest.raises(ValueError, match="incomplete"):
        storage.support_keys(
            {"Direct Support Plant ID 1": 1, "Direct Support Gen ID 1": None}
        )
    with pytest.raises(ValueError, match="missing 3_4"):
        storage.devices([dict(plant_code=1, generator_id="01", prime_mover="BA")], [])
    with pytest.raises(ValueError, match="unmatched 923"):
        storage.plants([], [], [{"Plant Id": 1, "Reported Prime Mover": "PS"}])


def test_cached_rebuild():
    if not all((fleet.RESULTS / path).exists() for path in fleet.SOURCES):
        pytest.skip("2024 EIA archives not cached")
    pytest.importorskip("openpyxl")
    for name, rows in storage.build().items():
        assert fleet.encode(rows) == (storage.HERE / name).read_bytes()
