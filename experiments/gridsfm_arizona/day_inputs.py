"""Offline Arizona day inputs and solver-free reconstruction from public responses."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from . import inputs, snapshots
from .morning import prepare_morning

FROZEN = Path(__file__).with_name("DAY_INPUTS.json")
SHA256 = "ce3ec7d4ac961cfc6b2d34dea1c8baae728e37a1276fbf9c3c1fff82e7957d7b"
RAW = FROZEN.parent / "results" / "day_inputs"
EIA = (
    "https://api.eia.gov/v2/electricity/rto/region-data/data/?frequency=hourly&data[0]=value"
    "&facets[respondent][]=AZPS&facets[respondent][]=PACE&facets[type][]=D"
    "&start=2024-07-15T08&end=2024-07-16T07&length=48"
)
POWER = (
    "https://power.larc.nasa.gov/api/temporal/hourly/point?parameters=ALLSKY_SFC_SW_DWN"
    "&community=RE&longitude=-112.0740&latitude=33.4484&start=20240715&end=20240716"
    "&time-standard=UTC&format=JSON"
)
COLUMNS = ["utc_start", "utc_end", "AZPS_MWh", "PACE_MWh", "GHI_Wh_m2"]
START = datetime(2024, 7, 15, 7, tzinfo=timezone.utc)
HOURS = [START + timedelta(hours=i) for i in range(25)]
UTC = [t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in HOURS]


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _anchor(actual, expected, name):
    _check(np.allclose(actual, expected, atol=0.01, rtol=0), f"{name} disagrees")


def _series(eia, power):
    """Join EIA hour-ending demand with NASA hour-beginning irradiation."""
    demand = {}
    _check(eia["response"]["frequency"] == "hourly", "EIA frequency")
    for row in eia["response"]["data"]:
        key = (row["period"], row["respondent"])
        _check(key not in demand, "duplicate EIA demand")
        _check(
            row["type"] == "D" and row["value-units"] == "megawatthours",
            "EIA units/type",
        )
        demand[key] = float(row["value"])
    ends = [t.strftime("%Y-%m-%dT%H") for t in HOURS[1:]]
    _check(
        set(demand) == {(t, ba) for t in ends for ba in ("AZPS", "PACE")}, "EIA hours"
    )

    field = "ALLSKY_SFC_SW_DWN"
    _check(power["header"]["time_standard"] == "UTC", "POWER clock")
    _check(power["parameters"][field]["units"] == "Wh/m^2", "POWER units")
    ghi = power["properties"]["parameter"][field]
    starts = [t.strftime("%Y%m%d%H") for t in HOURS[:-1]]
    _check(all(t in ghi for t in starts), "POWER hours")
    _check(all(ghi[t] != power["header"]["fill_value"] for t in starts), "POWER fill")
    return [
        [UTC[i], UTC[i + 1], demand[end, "AZPS"], demand[end, "PACE"], ghi[starts[i]]]
        for i, end in enumerate(ends)
    ]


def _derive(rows, pm, am):
    """Return the 24 hourly arrays and their external coordinate identities."""
    _check(
        [r[:2] for r in rows] == [list(t) for t in zip(UTC, UTC[1:])], "UTC intervals"
    )
    values = np.array([r[2:] for r in rows], dtype=float)
    _check(
        values.shape == (24, 3) and np.isfinite(values).all() and (values >= 0).all(),
        "invalid hourly data",
    )
    azps, pace, ghi = values.T
    groups = np.stack((azps, 0.1111 * pace), axis=1)
    # Only these two reference checks use distinct BA-local clocks. In July
    # PACE's HE04 and HE16 occur an hour before the same Arizona labels.
    controls = np.stack((groups[[3, 15], 0], groups[[2, 14], 1]), axis=1)
    _anchor(controls, [[4473, 689.931], [6860, 961.6816]], "EIA local anchors")
    prepare_morning(pm, am)  # Includes the cross-snapshot ID and static-field checks.
    buses = sorted(map(int, pm["bus"]))
    loads = sorted(pm["load"].values(), key=lambda r: r["load_bus"])
    _check(
        len(buses) == 730
        and [r["load_bus"] for r in loads] == buses
        and all(r["status"] == 1 for r in loads),
        "load mapping",
    )
    load_ids = [r["index"] for r in loads]
    powers = np.array(
        [
            [
                [m["load"][str(k)][f] * m["baseMVA"] for f in ("pd", "qd")]
                for k in load_ids
            ]
            for m in (am, pm)
        ]
    )
    _check(np.isfinite(powers).all() and (powers > 0).all(), "invalid source demand")
    ratio = powers[0] / powers[1]
    # Both P and Q must identify the same group, not merely straddle a cutoff.
    membership = np.isclose(
        ratio[:, :, None], controls[0] / controls[1], atol=1e-12, rtol=0
    ).all(axis=1)
    _check(
        (membership.sum(axis=1) == 1).all()
        and membership.sum(axis=0).tolist() == [668, 62],
        "P/Q demand groups",
    )
    group = membership.argmax(axis=1)
    for g in range(2):
        _anchor(
            powers[:, group == g, 0].sum(axis=1), controls[:, g], "load group totals"
        )
    scale = groups[:, group] / controls[1, group]
    pd = scale * powers[1, :, 0]
    qd = scale * powers[1, :, 1]
    _anchor(pd.sum(), 158042.7986, "day MWh")
    _anchor(pd[[3, 15]].sum(axis=1), [5135.0449, 7830.0141], "synchronized HE04/16")

    gen_ids = sorted(map(int, pm["gen"]))
    solar = [
        pm["gen"][str(k)] for k in gen_ids if pm["gen"][str(k)]["fuel_type"] == "solar"
    ]
    _check(
        len(solar) == 28 and all(g["gen_status"] == 1 for g in solar), "solar mapping"
    )
    nameplate = np.array([g["pmax_nameplate"] for g in solar])
    _check((nameplate > 0).all(), "solar ratings")
    _anchor(nameplate.sum() * pm["baseMVA"], 2221.1, "solar MW")
    _anchor(ghi.sum(), 7854.64, "irradiation")
    caps = nameplate[:, None] * np.minimum(ghi / 1000, 1)
    _check(not caps[:, :5].any() and not caps[:, 20:].any(), "nonzero night solar")
    _anchor(caps.sum() * pm["baseMVA"], 17445.94, "available solar MWh")

    ids = dict(
        bus_ids=buses,
        load_ids=load_ids,
        gen_ids=gen_ids,
        solar_ids=[g["index"] for g in solar],
        pace_load_ids=[k for k, g in zip(load_ids, group) if g == 1],
    )
    arrays = dict(pd_mw=pd, qd_mvar=qd, solar_pu=caps)
    hashes = {
        k: sha256(v.astype("<f8", copy=False).tobytes()).hexdigest()
        for k, v in arrays.items()
    }
    return dict(
        utc_start=UTC[:-1], utc_end=UTC[1:], array_sha256=hashes, **ids, **arrays
    )


def _unique(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def from_raw(directory=RAW):
    """Recreate the compact record from the two original API downloads, no network."""
    a = (directory / "eia.json").read_bytes()
    b = (directory / "power.json").read_bytes()
    eia = json.loads(a, object_pairs_hook=_unique)
    power = json.loads(b, object_pairs_hook=_unique)
    rows = _series(eia, power)
    day = _derive(rows, snapshots.load_model("16h"), snapshots.load_model("04h"))
    return dict(
        date="2024-07-15",
        timezone="America/Phoenix",
        model_sha256={"16h": inputs.SHA256[inputs.MODEL], "04h": snapshots.SHA04},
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
        columns=COLUMNS,
        rows=rows,
        device_ids={k: v for k, v in day.items() if k.endswith("_ids")},
        array_sha256=day["array_sha256"],
    )


def load_day():
    """Read the pinned record and both case files; raw API downloads are optional."""
    raw = FROZEN.read_bytes()
    _check(sha256(raw).hexdigest() == SHA256, "DAY_INPUTS.json SHA-256 mismatch")
    record = json.loads(raw)
    _check(record["columns"] == COLUMNS, "day columns/units")
    _check(
        record["model_sha256"]
        == {"16h": inputs.SHA256[inputs.MODEL], "04h": snapshots.SHA04},
        "model hashes",
    )
    day = _derive(
        record["rows"], snapshots.load_model("16h"), snapshots.load_model("04h")
    )
    _check(
        record["device_ids"] == {k: v for k, v in day.items() if k.endswith("_ids")},
        "day device IDs",
    )
    _check(record["array_sha256"] == day["array_sha256"], "day array hashes")
    return day
