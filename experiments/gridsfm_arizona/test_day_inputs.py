"""No network or solver calls. Raw download checks run only with local caches."""

from copy import deepcopy
import json

import numpy as np
import pytest

from . import day_inputs as day
from . import inputs, snapshots


@pytest.fixture
def record():
    return json.loads(day.FROZEN.read_bytes())


@pytest.fixture
def models():
    if not all(
        (inputs.INPUT_DIR / k).exists() for k in (inputs.MODEL, snapshots.MORNING)
    ):
        pytest.skip("fetch the Arizona models first")
    return snapshots.load_model("16h"), snapshots.load_model("04h")


def test_frozen_hours_and_units(record):
    assert record["columns"] == [
        "utc_start",
        "utc_end",
        "AZPS_MWh",
        "PACE_MWh",
        "GHI_Wh_m2",
    ]
    rows = record["rows"]
    assert len(rows) == 24
    assert rows[0] == ["2024-07-15T07:00:00Z", "2024-07-15T08:00:00Z", 5002, 6386, 0]
    assert rows[-1] == ["2024-07-16T06:00:00Z", "2024-07-16T07:00:00Z", 5528, 6284, 0]
    assert rows[15][2:] == [6860, 8731, 713.15]  # Arizona hour ending 16, not 17
    assert all(a[1] == b[0] for a, b in zip(rows, rows[1:]))


def test_reconstruct_from_raw_responses(record, models):
    if not all((day.RAW / name).exists() for name in ("eia.json", "power.json")):
        pytest.skip("original public responses not cached")
    assert day.from_raw() == record
    eia = json.loads((day.RAW / "eia.json").read_bytes())
    power = json.loads((day.RAW / "power.json").read_bytes())
    power["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]["2024071507"] = -999
    with pytest.raises(ValueError, match="POWER fill"):
        day._series(eia, power)
    data = eia["response"]["data"]
    data.append(data[0])
    with pytest.raises(ValueError, match="duplicate EIA"):
        day._series(eia, power)
    data[0]["value-units"] = "kilowatthours"
    with pytest.raises(ValueError, match="EIA units"):
        day._series(eia, power)


def test_synchronized_day_by_external_id(models, record):
    pm, am = models
    d = day.load_day()
    p, q, caps = d["pd_mw"], d["qd_mvar"], d["solar_pu"]
    assert p.shape == q.shape == (24, 730)
    assert caps.shape == (28, 24)
    np.testing.assert_allclose(p.sum(axis=1)[[3, 15]], [5135.0449, 7830.0141])
    assert p.sum() == pytest.approx(158042.7986, abs=1e-6)
    assert d["bus_ids"] == sorted(map(int, pm["bus"]))
    # Load 611 serves bus 12. JSON insertion order and equal IDs both give wrong joins.
    assert d["load_ids"][11] == 611 and d["bus_ids"][11] == 12
    source = {r["load_bus"]: r for r in pm["load"].values()}
    for j, bus in enumerate(d["bus_ids"]):
        row = source[bus]
        morning = am["load"][str(row["index"])]
        factor = 4473 / 6860 if morning["pd"] / row["pd"] < 0.7 else 5959 / 8656
        assert p[3, j] == pytest.approx(row["pd"] * 100 * factor)
        assert q[3, j] == pytest.approx(row["qd"] * 100 * factor)
    assert d["solar_ids"] == sorted(
        r["index"] for r in pm["gen"].values() if r["fuel_type"] == "solar"
    )
    for i, gid in enumerate(d["solar_ids"]):
        assert caps[i, 15] == pytest.approx(
            0.71315 * pm["gen"][str(gid)]["pmax_nameplate"]
        )
    assert not caps[:, :5].any() and not caps[:, 20:].any()
    assert 100 * caps.sum() == pytest.approx(17445.940904, abs=1e-6)
    for table in ("load", "gen", "bus"):
        pm[table] = dict(reversed(pm[table].items()))
    assert day._derive(record["rows"], pm, am)["array_sha256"] == d["array_sha256"]


@pytest.mark.parametrize(
    "damage, reason",
    [
        (lambda r: r.pop(), "UTC intervals"),
        (lambda r: r.__setitem__(10, r[9]), "UTC intervals"),
        (lambda r: r[8].__setitem__(4, -999), "invalid hourly"),
        (lambda r: r[8].__setitem__(2, np.nan), "invalid hourly"),
        (lambda r: r[2].__setitem__(3, 5959), "EIA local"),
        (lambda r: r[0].__setitem__(4, 1), "irradiation"),
    ],
)
def test_reject_bad_interval_or_value(record, models, damage, reason):
    damage(record["rows"])
    with pytest.raises(ValueError, match=reason):
        day._derive(record["rows"], *models)


def test_reject_q_group_and_identity_mismatch(record, models):
    pm, am = models
    other = deepcopy(am)
    other["load"]["611"]["qd"] *= 1.001
    with pytest.raises(ValueError, match="P/Q demand groups"):
        day._derive(record["rows"], pm, other)
    am["load"]["611"]["load_bus"] = 13
    with pytest.raises(ValueError, match="load row"):
        day._derive(record["rows"], pm, am)


def test_reject_modified_record(monkeypatch, tmp_path, record):
    # Preserve aggregate energy but swap irradiation between adjacent daylight hours.
    a, b = record["rows"][8:10]
    a[4], b[4] = b[4], a[4]
    path = tmp_path / "edited.json"
    path.write_text(json.dumps(record))
    monkeypatch.setattr(day, "FROZEN", path)
    with pytest.raises(ValueError, match="SHA-256"):
        day.load_day()
