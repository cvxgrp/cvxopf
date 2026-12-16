"""Local geometry, accounting, and unchanged-dispatch audit checks."""

import numpy as np
import pytest

from experiments.opf_splitting.oracle import Oracle, SCALE, products, project


def test_independent_largest_algebraic_eigenpairs():
    v = np.array([[1j, 1], [2, -1j]])
    h = np.stack([np.diag([-10, 3]), -np.eye(2), *products(v)])
    r = project(h)
    np.testing.assert_allclose(r[:2], [np.diag([0, 3]), np.zeros((2, 2))])
    np.testing.assert_allclose(r[2:], products(v), atol=1e-14)


@pytest.mark.parametrize("case", ["base", "stress"])
def test_joint_prox_and_audit(case):
    oracle = Oracle(case, 1)
    z = oracle.start.copy()
    assert z.shape == (3, 9, 9)
    w = oracle.prox(z, 1.0)
    np.testing.assert_allclose(w, w.conj().transpose(0, 2, 1))
    np.testing.assert_allclose(
        oracle.distance2.value, np.linalg.norm(w - z) ** 2, rtol=1e-11, atol=1e-15
    )
    assert oracle.problem.value == pytest.approx(
        oracle.cost / SCALE + 0.5 * np.linalg.norm(w - z) ** 2, abs=1e-10
    )
    # A zero consensus residual alone cannot authorize a dispatch.
    assert not oracle.record(w, w)
    assert not oracle.best["audit"]["exact_products"] or not oracle.best["ac_feasible"]
    np.testing.assert_allclose(
        oracle.best["audit"]["candidate"]["Pg"],
        oracle.build.variables["Pg"].value.T * oracle.build.data["baseMVA"],
    )
    with pytest.raises(RuntimeError):
        oracle.prox(z, 1.0)
