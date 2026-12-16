"""Validate the first-order real-angle predictor against direct complex powers."""

import numpy as np
import pytest
from experiments.opf_splitting.trust import batch, cold


@pytest.mark.parametrize("case", batch.history.CASES)
def test_predictor(case):
    kw = batch.history.fixture(case)
    b = batch.build_opf_multistep(**kw)
    pg, price, battery = cold.merit_order(kw)
    assert np.all(price > 0)
    v = cold.start_angles(kw, b, pg, battery)
    n = b.data["nb"]
    jac = 1j * np.deg2rad(v)

    def injections(u):
        return kw["case"]["baseMVA"] * (u * (u @ b.data["Ybus"].T).conj()).real

    actual = injections(np.ones_like(jac)) + 0.5 * (
        injections(1 + jac) - injections(1 - jac)
    )
    rhs = np.zeros((3, n))
    buses = kw["case"]["bus"][:, 0].tolist()
    for i, u in enumerate(kw["generators"]):
        rhs[:, buses.index(u.bus)] += pg[:, i]
        assert pg[:, i].max() <= u.p_max_mw
        assert pg[:, i].min() >= u.p_min_mw
    for u in kw["loads"]:
        rhs[:, buses.index(u.bus)] -= kw["df_load_p"][u.device_id].to_numpy()
    for u in kw["nondispatchable"]:
        rhs[:, buses.index(u.bus)] += kw["df_nd"][u.device_id].to_numpy()
    rhs[:, buses.index(kw["storage"][0].bus)] += battery[0]
    mask = np.arange(n) != b.data["ref"]
    np.testing.assert_allclose(rhs.sum(1), 0, atol=1e-9)
    np.testing.assert_allclose(actual[:, mask], rhs[:, mask], atol=1e-9)
    np.testing.assert_allclose(jac[:, ~mask], 0)
    model = cold.shape_only(b, dict(Vm=np.ones(jac.shape), Va_deg=v))
    local, *_ = cold.econ.model_for(b, kw, model, price, 0.064)
    assert local.prob.is_dcp()
