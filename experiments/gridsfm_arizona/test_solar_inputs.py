"""Check the PV handoff without adding weather dependencies to the AC environment."""

from hashlib import sha256
import json

import numpy as np
import pytest

from . import county_inputs, inputs, snapshots, solar_inputs as pv
from .week_inputs import UTC


def test_frozen_pv_record():
    raw = pv.FROZEN.read_bytes()
    assert sha256(raw).hexdigest() == pv.SHA256
    doc = json.loads(raw)
    assert doc["utc_start"] == UTC[:-1]
    assert doc["unchanged"] == [14]
    rows = doc["rows"]
    assert len({r["gen"] for r in rows}) == 27
    assert len({tuple(r["site"]) for r in rows}) == 23
    keyed = {r["gen"]: r for r in rows if r["source"] == "EIA unit"}
    assert set(keyed) == {21, 32, 39, 44, 49, 52, 78, 79, 80}
    assert sum(r["ac_mw"] for r in keyed.values()) == pytest.approx(469.1)
    assert sum(r["dc_ac"] * r["ac_mw"] for r in keyed.values()) == pytest.approx(565)
    assert keyed[80]["fixed_deg"] == [5, 180]
    caps = np.array([r["cap_mw"] for r in rows])
    assert caps.shape == (27, 168)
    assert caps.sum() == pytest.approx(131030.336678, abs=1e-6)
    assert not np.any(caps.reshape(27, 7, 24)[:, :, [0, 1, 2, 3, 4, 20, 21, 22, 23]])
    for name, digest in doc["preparation"].items():
        directory = "generator_sources" if name == "audit.py" else "data_sources"
        assert (
            sha256((pv.FROZEN.parent / directory / name).read_bytes()).hexdigest()
            == digest
        )


def test_actual_solar_week():
    if not (
        (county_inputs.ROOT / "estimates").exists()
        and all(
            (inputs.INPUT_DIR / name).exists()
            for name in (inputs.MODEL, snapshots.MORNING)
        )
    ):
        pytest.skip("requires the county estimates and GridSFM snapshot pair")
    old, new = county_inputs.load_county_week(), pv.load_solar_week()
    for k in old.keys() - {"solar_pu", "array_sha256"}:
        np.testing.assert_array_equal(old[k], new[k])
    ids = new["solar_ids"]
    np.testing.assert_array_equal(
        new["solar_pu"][ids.index(14)], old["solar_pu"][ids.index(14)]
    )
    assert np.count_nonzero(np.any(new["solar_pu"] != old["solar_pu"], axis=1)) == 27
    assert new["solar_pu"].sum() * 100 == pytest.approx(138272.434478, abs=1e-6)
    assert new["array_sha256"] == dict(
        old["array_sha256"], solar_pu=county_inputs.digest(new["solar_pu"])
    )

    model = snapshots.load_model("16h")

    def reject(message, mutate):
        record = json.loads(pv.FROZEN.read_bytes())
        mutate(record)
        with pytest.raises(ValueError, match=message):
            pv.overlay(old, model, record)

    reject("hours", lambda r: r["utc_start"].reverse())
    reject("order", lambda r: r["rows"].reverse())
    reject("mapping", lambda r: r["rows"][0].update(bus=999))
    reject("bounds", lambda r: r["rows"][0].update(cap_mw=[0]))
    for bad in (np.nan, 101, -1, 0.01):
        reject("bounds", lambda r: r["rows"][0]["cap_mw"].__setitem__(0, bad))
