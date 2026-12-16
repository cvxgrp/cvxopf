"""Overlay the verified per-generator PV ceilings on the county-load control."""

from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .county_inputs import digest, load_county_week
from .snapshots import load_model

FROZEN = Path(__file__).with_name("SOLAR_INPUTS.json")
SHA256 = "7be8f95ab0f995feab31abc0895ce47b9779d8b88123f005d7f9d9c6a8e235a9"


def overlay(week, model, record):
    ids = week["solar_ids"]
    rows = record["rows"]
    if (
        record["utc_start"] != week["utc_start"]
        or record["unchanged"] != [14]
        or [r["gen"] for r in rows] != [i for i in ids if i != 14]
        or len(rows) != 27
        or len(ids) != 28
    ):
        raise ValueError("PV hours or generator order")
    caps = week["solar_pu"].copy()
    base = model["baseMVA"]
    for r in rows:
        i = r["gen"]
        g = model["gen"][str(i)]
        if (
            g["gen_bus"] != r["bus"]
            or g["fuel_type"] != "solar"
            or r["ac_mw"] != base * g["pmax_nameplate"]
            or (r["plant"], r["unit"])
            != (g.get("eia_plant_id"), g.get("eia_generator_id"))
        ):
            raise ValueError(f"PV mapping for generator {i}")
        mw = np.asarray(r["cap_mw"], dtype=float)
        if (
            mw.shape != (168,)
            or not np.isfinite(mw).all()
            or np.any((mw < 0) | (mw > r["ac_mw"]))
            or np.any(mw.reshape(7, 24)[:, [0, 1, 2, 3, 4, 20, 21, 22, 23]])
            or not np.all(mw.reshape(7, 24).max(axis=1) > 0)
        ):
            raise ValueError(f"PV hourly bounds for generator {i}")
        caps[ids.index(i)] = mw / base
    return dict(
        week,
        solar_pu=caps,
        array_sha256=dict(week["array_sha256"], solar_pu=digest(caps)),
    )


def load_solar_week():
    raw = FROZEN.read_bytes()
    if sha256(raw).hexdigest() != SHA256:
        raise ValueError("changed SOLAR_INPUTS.json")
    return overlay(load_county_week(), load_model("16h"), json.loads(raw))
