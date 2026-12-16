"""Sparse loss identity; all checks are algebraic."""

import numpy as np
import pytest
from cvxopf.network import make_ybus_matpower, reindex_case_to_consecutive
from experiments.opf_splitting.trust import batch, physical
from experiments.opf_splitting.trust.audit_economic import network


@pytest.mark.parametrize(
    "name", ["tree9_ramp", "case9_ramp", "case14_ramp", "case30_ramp"]
)
@pytest.mark.parametrize("modify", [False, True])
def test_gram(name, modify):
    case = batch.history.fixture(name)["case"]
    if modify:
        case["branch"] = np.vstack([case["branch"], case["branch"][0].copy()])
        case["bus"] = case["bus"].copy()
        case["branch"][0, 8:10] = [1.05, -12.0]
        case["branch"][1, 10] = 0
        case["bus"][1, 4] = 1.0
    n = len(case["bus"])
    y = make_ybus_matpower(reindex_case_to_consecutive(case)[0])
    f = physical.incidence(case)
    assert physical.gram_error(f, y) < 1e-10
    g = physical.rectangular(f)
    rng = np.random.default_rng(846)
    d = rng.standard_normal((4, n)) + 1j * rng.standard_normal((4, n))
    _, _, expected = network(case, d)
    actual = case["baseMVA"] * np.sum(
        (g @ np.vstack([d.real.T, d.imag.T])) ** 2, axis=0
    )
    np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-10)


def test_nonpassive():
    case = batch.history.fixture("tree9_valley")["case"]
    case = dict(case, branch=case["branch"].copy())
    case["branch"][0, 2] = -0.01
    with pytest.raises(ValueError, match="Passive"):
        physical.incidence(case)
