"""Verify border logic without downloads, a solver, or legacy assignments."""

import csv
from collections import Counter

import pytest

from . import border


def case(lines):
    buses = {str(i) for _, f, t in lines for i in (f, t)}
    return dict(
        bus={i: dict(base_kv=230, lat=33, lon=-112) for i in buses},
        branch={
            str(i): dict(
                circuit_key=key,
                f_bus=f,
                t_bus=t,
                br_status=1,
                rate_a=5,
                rate_b=6,
                rate_c=7,
                br_r=0.1,
                br_x=0.2,
                b_fr=0,
                b_to=0,
                transformer=False,
            )
            for i, (key, f, t) in enumerate(lines)
        },
    )


def test_direction_parallel_and_regional_only_endpoints():
    az = case([("a", 1, 2), ("b", 2, 3)])
    west = case(
        [("b", 12, 13), ("a", 12, 11), ("x", 40, 11), ("y", 11, 40), ("z", 41, 40)]
    )
    state = {i: "AZ" for i in west["bus"]}
    state["40"] = "NV"
    ties = border.compare(az, west, state)
    assert set(ties) == {"x", "y", "z"}
    assert ties["x"]["az_bus"] == ties["y"]["az_bus"] == "1"
    assert ties["x"]["az_end"] == "t"
    assert ties["y"]["az_end"] == "f"
    assert ties["z"]["az_bus"] is None
    assert ties["x"]["az_connection"] == "direct"
    assert ties["z"]["az_connection"] == "separate"
    west["branch"]["9"] = dict(
        west["branch"]["0"], circuit_key="extra", f_bus=41, t_bus=11
    )
    assert border.compare(az, west, state)["z"]["az_connection"] == "via_extra"
    west["branch"]["9"]["br_status"] = 0
    assert border.compare(az, west, state)["z"]["az_connection"] == "separate"
    assert ties["z"]["rate_a_mva"] == 500


def test_ambiguous_mapping_and_duplicate_keys_fail_closed():
    single = case([("x", 1, 2)])
    with pytest.raises(ValueError, match="ambiguous"):
        border.match_buses(single, single)
    with pytest.raises(ValueError, match="duplicate"):
        border.circuits(case([("x", 1, 2), ("x", 2, 3)]))


def test_frozen_geographic_inventory():
    with (border.HERE / "BORDER.csv").open() as source:
        rows = list(csv.DictReader(source))
    assert len({r["circuit_key"] for r in rows}) == len(rows) == 40
    assert Counter(r["neighbor"] for r in rows) == {
        "CA": 15,
        "NM": 14,
        "NV": 8,
        "UT": 3,
    }
    assert sum(bool(r["az_bus"]) for r in rows) == 28
    assert Counter(r["az_connection"] for r in rows) == {
        "direct": 28,
        "via_extra": 3,
        "separate": 9,
    }
    assert len({r["az_component"] for r in rows}) == 8
    assert sum(bool(r["desert_sw_branch"]) for r in rows) == 11
    assert len({(r["western_az_bus"], r["western_far_bus"]) for r in rows}) == 35
