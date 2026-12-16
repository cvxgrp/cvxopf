"""Inventory checks from raw EIA data, with no legacy plant selection."""

from collections import Counter
import json
from math import fsum
from pathlib import Path

import pytest

from . import fleet


def test_month_boundaries_and_missing_values():
    r = {"Operating Year": 2024, "Operating Month": 7, "Status": "OP"}
    assert fleet.scope("Operable", r) == ("unresolved", "july_start")
    assert fleet.scope("Proposed", r)[0] == "excluded"
    r.update({"Status": "RE", "Retirement Year": 2024, "Retirement Month": 7})
    assert fleet.scope("Retired and Canceled", r) == ("unresolved", "july_retirement")
    assert fleet.complete_sum([{"july_net_mwh": 0}]) == 0
    assert fleet.complete_sum([{"july_net_mwh": 1}, {"july_net_mwh": None}]) is None
    with pytest.raises(ValueError, match="Duplicate"):
        fleet.unique([{"id": "01"}] * 2, "id")


@pytest.fixture(scope="module")
def tables():
    sources = {fleet.RESULTS / k for k in fleet.SOURCES}
    if not all(p.exists() for p in sources):
        pytest.skip("requires EIA-860 and EIA-923 archives")
    pytest.importorskip("openpyxl")
    original = Path.open

    def check(path, *args, **kwargs):
        if path.resolve().is_relative_to(fleet.RESULTS.parent) and path not in sources:
            raise AssertionError(f"Unexpected source: {path}")
        return original(path, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "open", check)
        return fleet.build()


def test_inventory(tables):
    assert fleet.manifest(tables) == json.loads(
        Path(__file__).with_name("FLEET.json").read_bytes()
    )
    components = tables["components"]
    assert len(fleet.unique(components, *fleet.KEY)) == 552
    assert len(tables["owners"]) == 116
    assert Counter(r["july_scope"] for r in components) == dict(
        operating=382, unresolved=20, excluded=150
    )
    assert {r["plant_code"] for r in components if r["reason"] == "july_start"} == {
        66110,
        66333,
    }
    operating = [r for r in components if r["july_scope"] == "operating"]
    blocks = tables["blocks"]
    assert len(blocks) == 347
    assert Counter(
        (b["plant_code"], gen) for b in blocks for gen in b["generator_ids"].split(";")
    ) == Counter((r["plant_code"], r["generator_id"]) for r in operating)
    for field in ("nameplate_mw", "summer_mw"):
        assert fsum(b[field] for b in blocks) == pytest.approx(
            fsum(u[field] for u in operating)
        )
        for report in ("by_sheet", "by_plant", "by_technology", "by_county"):
            assert fsum(b[field] for b in tables[report]) == pytest.approx(
                fsum(u[field] for u in components)
            )
    cc = [b for b in blocks if "CA" in b["movers"]]
    assert len(cc) == 21
    assert sum(b["page4_matches"] for b in cc) == 56
    assert sum(b["page4_july_net_mwh"] for b in cc) == 5619117
    assert {
        b["block_id"]: (b["summer_mw"], b["page4_july_net_mwh"])
        for b in cc
        if b["plant_code"] == 55455
    } == {"55455/unit/CC1": (437, 229229), "55455/unit/CC2": (437, 268397)}
    with pytest.raises(ValueError, match="Incomplete"):
        fleet.accounting_blocks(
            [
                r
                for r in operating
                if (r["plant_code"], r["generator_id"]) != (55455, "ST2")
            ],
            [],
        )


def test_energy_populations(tables):
    p1 = tables["page1"]
    assert len(p1) == 260 and len(tables["page4"]) == 84
    assert sum(r["july_net_mwh"] is None for r in p1) == 10
    numeric = [r for r in p1 if r["july_net_mwh"] is not None]
    assert fleet.complete_sum(numeric) == 12620223.736
    assert (
        fleet.complete_sum([r for r in numeric if r["plant_code"] == 99999])
        == 34075.505
    )
    checks = fleet.unique(tables["production_check"], "plant_code", "prime_mover")
    assert checks[160, "GT"]["page1_july_net_mwh"] == 46677
    assert checks[160, "GT"]["page1_summer_utilization"] is None
    assert checks[117, "GT"]["page1_july_net_mwh"] is None
    assert checks[56616, "ST"]["page1_summer_utilization"] > 1
    assert checks[66110, "WT"]["page1_july_net_mwh"] == 34386
    assert checks[66333, "BA"]["page1_july_net_mwh"] == -1049
