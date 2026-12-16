"""Analytic two-bus substitute for the joint SOCP; no OPF solver required."""

import numpy as np
import pytest

from experiments.opf_splitting.projected_alm.method import run


class TraceOracle:
    """Prox of (trace(W) - 4)^2 / 2 on a single Hermitian matrix."""

    def __init__(self, limit):
        self.limit = limit
        self.calls = 0
        self.records = []

    def prox(self, Z, rho):
        assert self.calls == len(self.records) < self.limit
        assert rho == 1.0
        self.calls += 1
        return Z + (4 - np.trace(Z[0])) / (2 + rho) * np.eye(2)

    def project(self, H):
        self.H = H
        d, Q = np.linalg.eigh(H)
        q = Q[:, :, -1:]
        return d[0, -1] * q @ q.conj().swapaxes(-1, -2)

    def record(self, W, R, *, inner_step, projected_step_norm):
        self.records.append((W, R, self.H, inner_step, projected_step_norm))
        return np.linalg.norm(W - R) < 1e-12


@pytest.mark.parametrize("limit", [0, 1, 2, 7])
def test_two_steps_then_update_from_latest_pair(limit):
    P = np.array([[[1, -1j], [1j, 1]]]) / 2
    Q = np.eye(2) - P
    oracle = TraceOracle(limit)
    run(oracle, P.copy())
    # Coefficients of W along P and Q, then the multiplier along Q.
    # The third step has exact consensus, so even a larger budget stops here.
    expected = [(2, 1, 0), (8 / 3, 2 / 3, 0), (10 / 3, 0, 2 / 3)][:limit]
    assert oracle.calls == len(oracle.records) == len(expected)
    previous = 1
    for k, (W, R, H, inner, step) in enumerate(oracle.records):
        a, b, u = expected[k]
        np.testing.assert_allclose(W, a * P + b * Q, atol=1e-12)
        np.testing.assert_allclose(R, a * P, atol=1e-12)
        np.testing.assert_allclose(H, W + u * Q, atol=1e-12)
        assert inner == k % 2 + 1
        assert step == pytest.approx(a - previous)
        previous = a
