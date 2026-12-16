"""Directional derivative and archived endpoint checks. Never call a solver."""

import numpy as np
import pytest

from experiments.opf_splitting.trust import stationarity as st


def example(kw):
    """Interior battery trajectory, away from norm kinks. Not an OPF result."""
    rng = np.random.default_rng(510)
    buses = (3, len(kw["case"]["bus"]))
    gens = (3, len(kw["generators"]))
    angles = rng.uniform(-4, 4, buses)
    angles[:, kw["case"]["bus"][:, 1] == 3] = 0
    return dict(
        Vm=rng.uniform(0.97, 1.03, buses),
        Va_deg=angles,
        Pg=rng.uniform(2, 50, gens),
        Qg=rng.uniform(-1, 2, gens),
        p_nd=kw["df_nd"].values * 0.8,
        q_nd=np.ones(kw["df_nd"].shape),
        b=[[-3], [2], [3]],
        b_q=[[1], [2], [3]],
        soc=[[23], [21], [18]],
        load_shed_fraction=np.zeros(kw["df_load_p"].shape),
    )


@pytest.mark.parametrize("name", st.batch.history.CASES)
def test_directional_derivatives(name):
    kw = st.batch.history.fixture(name)
    x = st.coordinates(kw, example(kw))
    rows = st.linearize(kw, x)
    assert set(rows.families) == {
        "Pg_lower",
        "Pg_upper",
        "Qg_lower",
        "Qg_upper",
        "Pnd_lower",
        "Pnd_upper",
        "battery",
        "renewable",
        "V_lower",
        "V_upper",
        "from",
        "to",
    }
    # P/Q balances, reference, terminal and zero renewable P. Q stays free.
    assert (
        rows.equalities
        == 6 * len(kw["case"]["bus"]) + 4 + (kw["df_nd"].values == 0).sum()
    )
    for d in np.random.default_rng(917).normal(size=(3, *x.shape)):
        eps = 1e-5
        plus = st.linearize(kw, x + eps * d)
        minus = st.linearize(kw, x - eps * d)
        fd = (plus.values - minus.values) / (2 * eps)
        np.testing.assert_allclose(rows.jacobian @ d.ravel(), fd, atol=2e-6, rtol=2e-6)


def test_kink_and_state_limit_require_a_different_model():
    kw = st.batch.history.fixture("case30_ramp")
    for field in ("soc", "b"):
        point = example(kw)
        point[field][0][0] = 0
        with pytest.raises(ValueError, match="ideal-battery"):
            st.coordinates(kw, point)


def test_negative_normal_is_not_a_stationarity_witness():
    # Equality normals in this example are orthogonal to the objective gradient.
    # min x at x=0, g=x<=0 has an exact span fit but the wrong sign.
    kw = st.batch.history.fixture("case9_ramp")
    n = 2 * kw["T"] * len(kw["case"]["bus"])
    jac = np.eye(n + 1)
    rows = st.Rows(np.zeros(n + 2), np.vstack((jac, jac[0])), n, np.array(["upper"]))
    result = st.diagnose(kw, rows, 1e-4)
    assert result["span"] < 1e-12
    assert result["relative"] == pytest.approx(1)
    assert result["worst_negative"] == "upper"
    rows.jacobian[-1] *= -1
    assert st.diagnose(kw, rows, 1e-4)["relative"] < 1e-12


@pytest.mark.skipif(
    not (st.batch.RESULTS / "reuse_001").exists(), reason="Local evidence absent"
)
def test_saved_endpoints():
    rows = st.report()
    assert len(rows) == 177
    accepted = [r for r in rows if r["outcome"] == "passed"]
    assert len(accepted) == 139
    assert all(("relative" in r) == (r["outcome"] == "passed") for r in rows)
    assert min(float(r["shed_margin"]) for r in accepted) > 9900
    assert all(float(r["relative"]) + 1e-8 >= float(r["span"]) for r in accepted)
    loss = [float(r["relative"]) for r in accepted if r["policy"] == "loss"]
    assert len(loss) == 40 and max(loss) < 1e-3
    assert len([r for r in accepted if r["run"] == "reuse_001"]) == 24
