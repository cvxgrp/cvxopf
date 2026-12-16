"""Analytic proximal steps for a quadratic with two orthogonal eigenspaces."""

import numpy as np
import pytest

from experiments.opf_splitting.proximal_distance.method import run


A = np.array([[[1, 1j], [-1j, 1]]]) / 2
B = np.eye(2) - A
TARGET = 3 * A + B


class Quadratic:
    """For W = aA + bB, the scaled cost is ((a-3)^2 + (b-1)^2)/2."""

    limit = 1000

    def __init__(self, accept_at=None):
        self.accept_at = accept_at
        self.calls = 0
        self.history = []

    def prox(self, Z, rho):
        self.calls += 1
        W = (TARGET + rho * Z) / (1 + rho)
        self.cost = 5000 * float(np.linalg.norm(W - TARGET)) ** 2
        return W

    def project(self, W):
        return np.vdot(A, W) * A  # A is always the leading eigenspace.

    def record(self, W, R, **diagnostics):
        self.history.append((W, R, diagnostics))
        return self.calls == self.accept_at


def test_projection_feedback_and_early_stop():
    oracle = Quadratic(accept_at=2)
    run(oracle, A)
    assert oracle.calls == len(oracle.history) == 2
    for (W, R, info), a in zip(oracle.history, [2.0, 2.5], strict=True):
        np.testing.assert_allclose(W, a * A + 0.5 * B)
        np.testing.assert_allclose(R, a * A)
        assert info["mm_step"] == pytest.approx(3 - a)
        assert info["mm_objective"] == pytest.approx(0.5 * (3 - a) ** 2 + 0.25)


def test_continuation_through_budget():
    oracle = Quadratic()
    run(oracle, A)
    assert oracle.calls == len(oracle.history) == oracle.limit
    penalties = [info["mm_penalty"] for _, _, info in oracle.history]
    np.testing.assert_array_equal(
        penalties, np.repeat([1, 1e2, 1e4, 1e6, 1e8], [100, 100, 100, 100, 600])
    )
    gaps = [np.linalg.norm(W - R) for W, R, _ in oracle.history]
    np.testing.assert_allclose(gaps, 1 / (1 + np.array(penalties)))
