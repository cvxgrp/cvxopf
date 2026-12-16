"""July 15–21 in Arizona: reconstruct 168 hourly inputs, without filling or repeating."""

from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from . import day_inputs as day
from . import snapshots
from .day_inputs import _anchor, _check, _unique

FROZEN = Path(__file__).with_name("WEEK_INPUTS.json")
SHA256 = "9d1cd4c9b4e52f2e4d2aec9cef53f4e5b161fa381fc4f409a7e7d72379e741e8"
RAW = FROZEN.parent / "results" / "week_inputs"
EIA = (
    "https://api.eia.gov/v2/electricity/rto/region-data/data/?frequency=hourly&data[0]=value"
    "&facets[respondent][]=AZPS&facets[respondent][]=PACE&facets[type][]=D"
    "&start=2024-07-15T08&end=2024-07-22T07&length=336"
)
POWER = (
    "https://power.larc.nasa.gov/api/temporal/hourly/point?parameters=ALLSKY_SFC_SW_DWN"
    "&community=RE&longitude=-112.0740&latitude=33.4484&start=20240715&end=20240722"
    "&time-standard=UTC&format=JSON"
)
HOURS = [day.START + timedelta(hours=i) for i in range(169)]
UTC = [t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in HOURS]


def _series(eia, power):
    """Retain one row per physical hour, EIA ending and POWER beginning."""
    demand = {}
    _check(eia["response"]["frequency"] == "hourly", "EIA frequency")
    for row in eia["response"]["data"]:
        key = (row["period"], row["respondent"])
        _check(key not in demand, "duplicate EIA demand")
        _check(
            row["type"] == "D" and row["value-units"] == "megawatthours",
            "EIA units/type",
        )
        _check(row["value"] is not None, "missing EIA value")
        demand[key] = float(row["value"])
    ends = [t.strftime("%Y-%m-%dT%H") for t in HOURS[1:]]
    _check(
        set(demand) == {(t, ba) for t in ends for ba in ("AZPS", "PACE")}, "EIA hours"
    )

    field = "ALLSKY_SFC_SW_DWN"
    _check(power["header"]["time_standard"] == "UTC", "POWER clock")
    _check(power["parameters"][field]["units"] == "Wh/m^2", "POWER units")
    _check(power["geometry"]["coordinates"][:2] == [-112.074, 33.448], "POWER location")
    ghi = power["properties"]["parameter"][field]
    starts = [t.strftime("%Y%m%d%H") for t in HOURS[:-1]]
    _check(all(t in ghi for t in starts), "POWER hours")
    _check(all(ghi[t] != power["header"]["fill_value"] for t in starts), "POWER fill")
    return [
        [UTC[i], UTC[i + 1], demand[end, "AZPS"], demand[end, "PACE"], ghi[starts[i]]]
        for i, end in enumerate(ends)
    ]


def _derive(rows):
    _check(
        [r[:2] for r in rows] == [list(t) for t in zip(UTC, UTC[1:])], "UTC intervals"
    )
    values = np.asarray([r[2:] for r in rows], dtype=float)
    _check(
        values.shape == (168, 3) and np.isfinite(values).all() and (values >= 0).all(),
        "invalid hourly data",
    )
    # load_day validates the 04h and 16h models, including P and Q ratios for
    # every load, and binds the external IDs. Reuse that spatial assignment.
    first = day.load_day()
    ids = {k: v for k, v in first.items() if k.endswith("_ids")}
    pm = snapshots.load_model("16h")
    loads = [pm["load"][str(k)] for k in ids["load_ids"]]
    _check([r["load_bus"] for r in loads] == ids["bus_ids"], "bus ordering")
    azps, pace, ghi = values.T
    is_pace = np.isin(ids["load_ids"], ids["pace_load_ids"])
    # Use the original 16h BA-local group totals, not synchronized HE16.
    hourly = np.stack((azps, 0.1111 * pace), axis=1)
    scale = (hourly / [6860, 0.1111 * 8656])[:, is_pace.astype(int)]
    p = scale * np.array([r["pd"] * pm["baseMVA"] for r in loads])
    q = scale * np.array([r["qd"] * pm["baseMVA"] for r in loads])
    nameplate = np.array(
        [pm["gen"][str(k)]["pmax_nameplate"] for k in ids["solar_ids"]]
    )
    caps = nameplate[:, None] * np.minimum(1, ghi / 1000)
    _check(
        np.array_equal(p[:24], first["pd_mw"])
        and np.array_equal(q[:24], first["qd_mvar"])
        and np.array_equal(caps[:, :24], first["solar_pu"]),
        "changed first day",
    )
    _anchor(p.sum(axis=1), hourly.sum(axis=1), "hourly demand")
    _anchor(p.sum(), 1141252.9577, "week MWh")
    _anchor(ghi.sum(), 51729.27, "week irradiation")
    _check(
        not ghi.reshape(7, 24)[:, [0, 1, 2, 3, 4, 20, 21, 22, 23]].any(), "night solar"
    )
    _anchor(caps.sum() * pm["baseMVA"], 114895.881597, "available solar MWh")
    arrays = dict(pd_mw=p, qd_mvar=q, solar_pu=caps)
    hashes = {
        k: sha256(v.astype("<f8", copy=False).tobytes()).hexdigest()
        for k, v in arrays.items()
    }
    return dict(
        utc_start=UTC[:-1], utc_end=UTC[1:], array_sha256=hashes, **ids, **arrays
    )


def from_raw(directory=RAW):
    """Regenerate the tracked record from the cached original API responses."""
    a = (directory / "eia.json").read_bytes()
    b = (directory / "power.json").read_bytes()
    eia = json.loads(a, object_pairs_hook=_unique)
    power = json.loads(b, object_pairs_hook=_unique)
    rows = _series(eia, power)
    week = _derive(rows)
    return dict(
        dates=["2024-07-15", "2024-07-21"],
        timezone="America/Phoenix",
        day_inputs_sha256=day.SHA256,
        eia=dict(
            query=EIA,
            sha256=sha256(a).hexdigest(),
            api=eia["apiVersion"],
            clock="UTC hour ending",
            units="MWh",
            form="EIA-930",
        ),
        power=dict(
            query=POWER,
            sha256=sha256(b).hexdigest(),
            header=power["header"],
            geometry=power["geometry"],
            clock="UTC hour beginning",
            units="Wh/m^2",
        ),
        columns=day.COLUMNS,
        rows=rows,
        device_ids={k: v for k, v in week.items() if k.endswith("_ids")},
        array_sha256=week["array_sha256"],
    )


def load_week():
    """Read the tracked week, day and verified models, without network access."""
    raw = FROZEN.read_bytes()
    _check(sha256(raw).hexdigest() == SHA256, "WEEK_INPUTS.json SHA-256 mismatch")
    record = json.loads(raw, object_pairs_hook=_unique)
    _check(record["day_inputs_sha256"] == day.SHA256, "changed reference day")
    _check(record["columns"] == day.COLUMNS, "week columns/units")
    week = _derive(record["rows"])
    _check(
        record["device_ids"] == {k: v for k, v in week.items() if k.endswith("_ids")},
        "week device IDs",
    )
    _check(record["array_sha256"] == week["array_sha256"], "week array hashes")
    return week
