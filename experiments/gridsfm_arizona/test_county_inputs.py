"""County load allocation: physical units, indexing and negative controls."""

import json

import numpy as np
import pytest

from . import county_inputs as county
from . import inputs, snapshots
from .week_inputs import load_week


def test_balance_preserves_margins_and_relative_shapes():
    base = np.array([[3.0, 1.0, 2.0], [6.0, 2.0, 4.0]])
    weights = np.array([[9.0, 9.0, 1.0], [3.0, 3.0, 7.0]])
    actual = county.balance(base, weights)
    np.testing.assert_allclose(actual.sum(axis=0), base.sum(axis=0), rtol=0, atol=1e-9)
    np.testing.assert_allclose(actual.sum(axis=1), base.sum(axis=1), rtol=0, atol=1e-10)
    # Two buses with the same county retain their original ratio.
    np.testing.assert_allclose(actual[:, 0], 3 * actual[:, 1])
    # Multiplying rows and columns preserves the county cross-ratio.
    odds = actual[:, 0] / actual[:, 2]
    assert odds[0] / odds[1] == pytest.approx(21.0)
    np.testing.assert_allclose(county.balance(base, np.ones_like(weights)), base)


@pytest.mark.parametrize("value", [0, -1, np.inf, np.nan])
def test_invalid_profiles_rejected(value):
    weights = np.ones((2, 3))
    weights[1, 2] = value
    with pytest.raises(ValueError, match="invalid"):
        county.balance(np.ones_like(weights), weights)


def test_geography():
    mapping = county.counties()
    assert len(mapping) == 730
    assert set(mapping.values()) == set(county.COUNTIES)
    assert mapping[723] == "Maricopa" and mapping[800] == "Mohave"


def test_actual_allocation():
    if not (
        (county.ROOT / "estimates").exists()
        and all(
            (inputs.INPUT_DIR / k).exists() for k in (inputs.MODEL, snapshots.MORNING)
        )
    ):
        pytest.skip("county profiles and the original GridSFM pair required")
    control, case = load_week(), county.load_county_week()
    for key in ("bus_ids", "load_ids", "utc_start", "utc_end", "solar_pu"):
        np.testing.assert_array_equal(case[key], control[key])
    np.testing.assert_allclose(
        case["qd_mvar"] / case["pd_mw"],
        control["qd_mvar"] / control["pd_mw"],
        atol=1e-14,
        rtol=0,
    )
    pace = np.isin(control["load_ids"], control["pace_load_ids"])
    for key in ("pd_mw", "qd_mvar"):
        delta = case[key] - control[key]
        assert np.max(abs(delta)) > 1.0
        np.testing.assert_allclose(delta.sum(axis=0), 0, atol=1e-8)
        for pick in (pace, ~pace):
            np.testing.assert_allclose(delta[:, pick].sum(axis=1), 0, atol=1e-8)
    profiles, _ = county.estimates()
    with pytest.raises(ValueError, match="clock"):
        county.allocate(dict(control, utc_start=control["utc_start"][::-1]), profiles)
    with pytest.raises(ValueError, match="county"):
        county.allocate(control, dict(profiles, Phoenix=profiles["Maricopa"]))


def test_control_gate(tmp_path):
    target = tmp_path / "estimates"
    target.mkdir()
    record = dict(
        context={},
        county="Apache",
        year=2018,
        medoid="Lincoln OR",
        harmonics=[2, 2, 2],
        max_error_mw=1e-5,
    )
    (target / "Apache_2018.json").write_text(json.dumps(record))
    with pytest.raises(ValueError, match="2018 control"):
        county.estimates(tmp_path)
