"""No-solve geometry, physics and matching tests for economic corrections."""

import numpy as np
import pytest
from experiments.opf_splitting.trust import batch, economics


@pytest.mark.parametrize("case", batch.history.CASES[::2])
def test_local_omitted_total_active_injection(case):
    kw = batch.history.fixture(case)
    build = batch.build_opf_multistep(**kw)
    y = build.data["Ybus"]
    g = economics.conductance(y)
    rng = np.random.default_rng(4127)
    shape = kw["T"], len(y)
    v = 1 + 0.05 * (rng.standard_normal(shape) + 1j * rng.standard_normal(shape))
    dv = 0.01 * (rng.standard_normal(shape) + 1j * rng.standard_normal(shape))

    def total(u):
        return np.sum((u * (u @ y.T).conj()).real, axis=1) * kw["case"]["baseMVA"]

    expected = 0.5 * (total(v + dv) + total(v - dv)) - total(v)
    np.testing.assert_allclose(economics.losses(build, dv), expected, atol=1e-10)
    np.testing.assert_allclose(
        np.sum((g @ np.vstack([dv.real.T, dv.imag.T])) ** 2, axis=0)
        * kw["case"]["baseMVA"],
        expected,
        atol=1e-10,
    )


def test_pairs_cover_arms():
    keys = [("a", 0), ("a", 10), ("b", 20)]
    result = list(economics.paired(keys, ("p", "q")))
    assert result == [
        ("a", 0, "p"),
        ("a", 0, "q"),
        ("a", 10, "q"),
        ("a", 10, "p"),
        ("b", 20, "p"),
        ("b", 20, "q"),
    ]


def test_metric_diagonal_is_not_scalar_and_preserves_trace():
    from experiments.opf_splitting.trust.metric import factor

    y = np.array([[1, -1, 0], [-1, 3, -2], [0, -2, 2]]) + 0j
    for policy in ("isotropic", "diagonal", "half", "double"):
        root = factor(y, policy)
        scale = {"isotropic": 1, "diagonal": 1, "half": 0.5, "double": 2}[policy]
        np.testing.assert_allclose(np.sum(root * root), 12 * scale)
        if policy == "diagonal":
            np.testing.assert_allclose(root.T @ root, np.diag([1, 3, 2, 1, 3, 2]))
        if policy == "isotropic":
            np.testing.assert_allclose(root.T @ root, 2 * np.eye(6))
