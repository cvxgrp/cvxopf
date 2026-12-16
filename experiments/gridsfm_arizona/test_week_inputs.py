"""Arizona week: physical times, spatial identities and rejected inputs. No solves."""

from hashlib import sha256
import json

import numpy as np
import pytest

from . import day_inputs as day
from . import inputs, snapshots
from . import week_inputs as week


@pytest.fixture
def record():
    raw = week.FROZEN.read_bytes()
    assert sha256(raw).hexdigest() == week.SHA256
    return json.loads(raw)


@pytest.fixture
def models():
    if not all(
        (inputs.INPUT_DIR / k).exists() for k in (inputs.MODEL, snapshots.MORNING)
    ):
        pytest.skip("fetch the Arizona models first")


def test_first_day_and_last_interval(record):
    rows = record["rows"]
    assert len(rows) == 168
    prior = json.loads(day.FROZEN.read_bytes())
    assert rows[:24] == prior["rows"]
    assert record["device_ids"] == prior["device_ids"]
    assert rows[-1] == ["2024-07-22T06:00:00Z", "2024-07-22T07:00:00Z", 4672, 6384, 0]
    assert all(a[1] == b[0] for a, b in zip(rows, rows[1:]))


def test_reconstruct_from_downloads(record, models):
    if not all((week.RAW / name).exists() for name in ("eia.json", "power.json")):
        pytest.skip("original weekly public responses not cached")
    assert week.from_raw() == record
    eia = json.loads((week.RAW / "eia.json").read_bytes())
    power = json.loads((week.RAW / "power.json").read_bytes())
    power["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]["2024072206"] = -999
    with pytest.raises(ValueError, match="POWER fill"):
        week._series(eia, power)
    data = eia["response"]["data"]
    data.append(data[0])
    with pytest.raises(ValueError, match="duplicate EIA"):
        week._series(eia, power)
    del data[-2:]
    with pytest.raises(ValueError, match="EIA hours"):
        week._series(eia, power)


def test_week_profiles(models):
    d, w = day.load_day(), week.load_week()
    assert w.keys() == d.keys()
    for k in d:
        if k.endswith("_ids"):
            assert w[k] == d[k]
    for k in ("utc_start", "utc_end", "pd_mw", "qd_mvar"):
        np.testing.assert_array_equal(w[k][:24], d[k])
    np.testing.assert_array_equal(w["solar_pu"][:, :24], d["solar_pu"])
    assert w["pd_mw"].shape == w["qd_mvar"].shape == (168, 730)
    assert w["solar_pu"].shape == (28, 168)
    np.testing.assert_allclose(
        w["pd_mw"].sum(axis=1).reshape(7, 24).sum(axis=1),
        [
            158042.7986,
            161857.1972,
            165368.6271,
            165798.2765,
            169426.6076,
            168016.3316,
            152743.1191,
        ],
        atol=1e-6,
        rtol=0,
    )
    np.testing.assert_allclose(
        w["solar_pu"].sum(axis=0).reshape(7, 24).sum(axis=1) * 100,
        [
            17445.940904,
            17303.657238,
            15954.960896,
            14345.41857,
            17334.019675,
            16436.517587,
            16075.366727,
        ],
        atol=1e-6,
        rtol=0,
    )
    # Check every device in the final hour, independent of the week builder.
    pm = snapshots.load_model("16h")
    am = snapshots.load_model("04h")
    for j, load in enumerate(w["load_ids"]):
        row = pm["load"][str(load)]
        ratio = am["load"][str(load)]["pd"] / row["pd"]
        factor = 4672 / 6860 if ratio < 0.7 else 6384 / 8656
        assert w["pd_mw"][-1, j] == pytest.approx(100 * row["pd"] * factor)
        assert w["qd_mvar"][-1, j] == pytest.approx(100 * row["qd"] * factor)


def test_reject_wrong_prefix_and_repeat(models, record):
    rows = record["rows"]
    rows[0][2], rows[1][2] = rows[1][2], rows[0][2]
    with pytest.raises(ValueError, match="changed first day"):
        week._derive(rows)
    rows[0][2], rows[1][2] = rows[1][2], rows[0][2]
    for i in range(24, 168):
        rows[i][2:] = rows[i % 24][2:]
    with pytest.raises(ValueError, match="week MWh"):
        week._derive(rows)


def test_reject_missing_or_invalid_late_hour(record):
    rows = record["rows"]
    rows[-1][3] = np.nan
    with pytest.raises(ValueError, match="invalid hourly"):
        week._derive(rows)
    rows.pop()
    with pytest.raises(ValueError, match="UTC intervals"):
        week._derive(rows)
