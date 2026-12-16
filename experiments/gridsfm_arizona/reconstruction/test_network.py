"""Solver-free regression checks for the independent Arizona network."""

import csv
from hashlib import sha256
import json
import math
from pathlib import Path

import pytest

from . import network as net


@pytest.fixture(scope="module")
def raw():
    if not all((net.inputs.INPUT_DIR / v[0]).exists() for v in net.SOURCES.values()):
        pytest.skip("fetch both raw network models for the Arizona regressions")
    return net.read_sources(net.inputs.INPUT_DIR)


def test_only_network_inputs_in_isolated_directory(raw, tmp_path, monkeypatch):
    source = tmp_path / "inputs"
    source.mkdir()
    allowed = []
    for name, _, _ in net.SOURCES.values():
        path = source / name
        path.write_bytes((net.inputs.INPUT_DIR / name).read_bytes())
        allowed.append(path)

    # Neither an AC outcome nor any cached allocation may be opened, even if
    # it is present at a hard-coded path outside this directory.
    original = Path.open

    def check(path, *args, **kwargs):
        if path.resolve().is_relative_to(net.inputs.INPUT_DIR.parents[1]):
            raise AssertionError(f"access outside isolated inputs: {path}")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as guard:
        guard.setattr(Path, "open", check)
        bare = net.rebuild(source, tmp_path / "bare")
    for name in (
        "BLOCKS.json",
        "SOLAR_PLANTS_2024.csv",
        "AZ_COUNTIES.json",
        "WEEK_INPUTS.json",
        "arizona_ac_results.json",
    ):
        (source / name).write_text("invalid cached assignment")
    repeated = net.rebuild(source, tmp_path / "repeat", verify=True)
    assert bare == repeated
    for filename, digest in repeated["sha256"].items():
        for sub in ("bare", "repeat"):
            assert (
                sha256((tmp_path / sub / filename).read_bytes()).hexdigest() == digest
            )
    for path in allowed:
        old = path.read_bytes()
        path.write_bytes(old + b" ")
        with pytest.raises(ValueError, match="SHA-256"):
            net.read_sources(source, fetch=True)
        path.write_bytes(old)


def test_legacy_operating_data_have_no_effect(raw):
    expected = net.assemble(raw)
    for drop in (False, True):
        altered = {}
        for hour, model in raw.items():
            altered[hour] = m = dict(model)
            for key in set(model) - {
                "baseMVA",
                "per_unit",
                "bus",
                "branch",
                "shunt",
                "interface",
                "switch",
                "dcline",
            }:
                if drop:
                    del m[key]
                else:
                    m[key] = "unusable"
            m["bus"] = {}
            for k, row in reversed(model["bus"].items()):
                m["bus"][k] = {
                    f: v for f, v in row.items() if f in (*net.BUS, "vmin", "vmax")
                }
                if not drop:
                    m["bus"][k].update(
                        bus_type=-8, va=math.nan, vm=None, pd=1e10, qd=-91, weights=None
                    )
            m["branch"] = {
                k: {**r, "pf": -999, "old_generator": 42}
                for k, r in reversed(model["branch"].items())
            }
        assert net.assemble(altered) == expected


def test_settings_are_not_equipment(raw):
    source = raw["16h"]
    core = net.extract(source)
    assert set(core) == {"baseMVA", "per_unit", "bus", "branch"}
    assert all(
        set(r) == {"bus_i", "index", "name", "lat", "lon", "base_kv"}
        for r in core["bus"].values()
    )
    assert net.extract(core) == core
    assert net.extract(raw["04h"]) == core
    # Voltage bounds are role-dependent. The review record must keep them,
    # but removing the entire review layer must not change the physical graph.
    assert {k for k, r in source["bus"].items() if r["vmax"] == 1.1} == {
        k for k, r in source["bus"].items() if r["bus_type"] in (2, 3)
    }
    summary, data = net.assemble(raw)
    assert data["network.json"] == net.canonical(core)
    settings = json.loads(data["snapshot_settings.json"])
    assert summary["source_shunts"]["changed"] == 667
    assert summary["source_shunts"]["reversed_sign"] == 20
    assert summary["source_shunts"]["absolute_changes_mvar_at_1pu"] == pytest.approx(
        1527.130078, abs=1e-6
    )
    for hour, model in raw.items():
        assert model["_warm_start"]["n_dc_shunts"] == len(model["shunt"]) == 667
        for k, row in model["shunt"].items():
            assert settings["synthetic_shunts_pu"][k][f"bs_{hour}"] == row["bs"]
    assert settings["internal_interface"]["signed_from_branch_ids"] == [
        "89",
        "92",
        "107",
        "122",
        "123",
        "125",
        "195",
        "318",
    ]
    assert summary["internal_interface"]["symmetric_limit_mw"] == 2100


def test_geometry_and_source_units(raw):
    model = raw["16h"]
    grid = net.extract(model)
    assert len(grid["bus"]) == 730
    assert max(map(int, grid["bus"])) == 843
    assert len(net.components(grid)) == 1
    assert len(net.station_groups(grid)) == 604
    assert (
        len(grid["branch"])
        == len({r["circuit_key"] for r in grid["branch"].values()})
        == 1356
    )
    for k, r in grid["branch"].items():
        assert r == model["branch"][k]
        kv = grid["bus"][str(r["f_bus"])]["base_kv"]
        degrees = 60 if r["transformer"] else 45 if kv == 69 else 30
        assert r["angmin"] == -r["angmax"] == -math.radians(degrees)
        assert r["rate_b"] == pytest.approx(1.10 * r["rate_a"])
        assert r["rate_c"] == pytest.approx(1.25 * r["rate_a"])
        assert r["shift"] == 0
        if r["transformer"]:
            assert (r["tap_min"], r["tap_max"]) == (0.9, 1.1)
            assert r["b_fr"] == r["b_to"] == 0
        else:
            assert r["tap"] == 1
    assert sum(
        100 * (r["b_fr"] + r["b_to"]) for r in grid["branch"].values()
    ) == pytest.approx(5886.396922, abs=1e-6)


def test_mismatched_endpoints_are_questions_only(raw):
    grid = net.extract(raw["16h"])
    questions = list(csv.DictReader(net.circuit_questions(grid).decode().splitlines()))
    assert len(questions) == 40
    assert (
        sum(
            bool(r["from_site_buses_at_key_kV"] and r["to_site_buses_at_key_kV"])
            for r in questions
        )
        == 28
    )
    low = {r["branch"]: r for r in questions if r["source_type"] == "line"}
    assert set(low) == {"280", "282", "348"}
    for k, r in low.items():
        assert (float(r["from_kV"]), float(r["to_kV"]), float(r["key_kV"])) == (
            69,
            69,
            230,
        )
        assert grid["branch"][k]["f_bus"] == int(r["from_bus"])
        assert grid["branch"][k]["t_bus"] == int(r["to_bus"])
        assert r["from_site_buses_at_key_kV"] != r["from_bus"]
    assert (
        low["280"]["from_site_buses_at_key_kV"],
        low["280"]["to_site_buses_at_key_kV"],
    ) == ("165", "167")


def test_missing_or_different_circuit_cannot_pass(raw):
    am = raw["04h"]
    for change in (
        dict(br_r=math.nan),
        dict(rate_a=-1),
        dict(f_bus=9999),
        dict(b_to=1),
        dict(br_r=0.4),
        dict(circuit_key=am["branch"]["2"]["circuit_key"]),
    ):
        changed = {
            **am,
            "branch": {**am["branch"], "1": {**am["branch"]["1"], **change}},
        }
        with pytest.raises(ValueError):
            net.assemble({**raw, "04h": changed})


def test_component_screen_excludes_open_branches():
    grid = {
        "bus": {"1": {}, "12": {}, "23": {}, "88": {}},
        "branch": {
            "8": {"f_bus": 1, "t_bus": 23, "br_status": 1},
            "9": {"f_bus": 23, "t_bus": 88, "br_status": 0},
        },
    }
    assert net.components(grid) == [[1, 23], [12], [88]]
