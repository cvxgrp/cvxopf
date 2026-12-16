"""Analytic and archived checks of first-step bounds. No optimization."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from tests.socp_reference_cases import two_bus

from experiments.opf_splitting.adaptive.geometry import lower_bound
from experiments.opf_splitting.networks.cases import fixture


def _example():
    case = two_bus()
    case["bus"][:, 0] = [33, 51]
    case["gen"][0, 0] = 33
    case["branch"][0, :4] = [33, 51, 0, 1]
    # Deliberately put the reference bus last.
    case["bus"] = case["bus"][::-1]
    kw = dict(
        T=1,
        case=case,
        generators=[SimpleNamespace(bus=33)],
        storage=[],
        loads=[SimpleNamespace(bus=51, device_id="load")],
        nondispatchable=[SimpleNamespace(bus=51, device_id="nd")],
        df_load_p=pd.DataFrame({"load": [2.0]}),
        df_load_q=pd.DataFrame({"load": [9.0]}),
        df_nd=pd.DataFrame({"nd": [0.0]}),
    )
    return kw, dict(Vm=[[1.0, 1.0]], Va_deg=[[0.0, 0.0]])


def test_zero_available_inverter_and_reference():
    kw, v = _example()
    # At unit voltage dP_51=100(dy_51-dy_33). dy_33=0. The inverter
    # cannot change P but can supply Q, so Q does not constrain dx.
    assert lower_bound(kw, v)["lower_pu"] == pytest.approx(0.02)
    kw["df_nd"]["nd"] = 10.0
    assert lower_bound(kw, v)["lower_pu"] == 0.0


def test_terminal_direction_and_external_ids():
    kw, v = _example()
    v["Vm"] = [[0.96, 1.04]]
    kw["df_nd"]["nd"] = 10.0
    branch = kw["case"]["branch"]
    branch[0, 5] = 5.0
    # Sending Q=8.32; projected gradient wrt (dx_33, dx_51)=(112,-104).
    result = lower_bound(kw, v)
    assert result["thermal_pu"] == pytest.approx((8.32 - 5) / 216)
    assert result["thermal_witness"] == dict(
        from_bus=33, to_bus=51, hour=1, side="from", conditioned=False
    )
    branch[0, 5] = 0.0
    assert lower_bound(kw, v)["thermal_pu"] == 0.0
    branch[0, 5], branch[0, 10] = 5.0, 0.0
    kw["df_nd"]["nd"] = 0.0
    # A zero row cannot supply a finite step estimate. Skip it.
    assert lower_bound(kw, v)["lower_pu"] == 0.0


def test_invalid_inputs():
    kw, v = _example()
    with pytest.raises(ValueError, match="voltage"):
        lower_bound(kw, dict(v, Vm=[[1.0]]))
    with pytest.raises(ValueError, match="voltage"):
        lower_bound(kw, dict(v, Va_deg=[[0.0, np.nan]]))
    kw["df_nd"]["nd"] = np.nan
    with pytest.raises(ValueError, match="df_nd"):
        lower_bound(kw, v)


def test_conditioned_bound_against_early_archive():
    path = Path(__file__).resolve().parents[1] / "results" / "early_001"
    if not path.exists():
        pytest.skip("Local early_001 records absent")
    for budget in (10, 20):
        row = json.loads((path / f"case30_ramp_{budget}.json").read_text())
        bound = lower_bound(fixture("case30_ramp"), row["best"]["audit"]["candidate"])
        json.dumps(bound, allow_nan=False)
        if budget == 10:
            assert bound["thermal_witness"] == dict(
                hour=3, from_bus=25, to_bus=27, side="to", conditioned=True
            )
            assert bound["lower_pu"] == pytest.approx(0.00846218472)
        else:
            assert bound["thermal_witness"] == dict(
                hour=3, from_bus=6, to_bus=8, side="from", conditioned=False
            )
            assert bound["thermal_pu"] == pytest.approx(0.00147998731)
            assert bound["lower_pu"] == pytest.approx(0.00220823835)
