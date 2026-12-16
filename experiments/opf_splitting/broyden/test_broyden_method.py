"""Analytic checks of the inverse update and charged DR trials; no OPF solves."""

import json

import numpy as np

from experiments.opf_splitting.broyden.method import _apply, _inner, _update, run


def test_inverse_secant_and_adjoint():
    x = np.array([[[1, 1j], [-1j, 2]]])
    y = np.array([[[2, 1 - 1j], [1 + 1j, 3]]])
    factors = []
    for s, delta in [(x, -y), (y, -x)]:
        _update(factors, s, delta)
        np.testing.assert_allclose(_apply(factors, delta), s, atol=1e-14)
        np.testing.assert_allclose(
            _inner(x, _apply(factors, y)), _inner(_apply(factors, x, adjoint=True), y)
        )


def test_damping_and_restart():
    s = np.array([[[1.0 + 0j]]])
    factors = []
    _update(factors, s, -1e-12 * s)
    np.testing.assert_allclose(_apply(factors, s), -8 * s)
    for _ in range(40):
        _update(factors, s, -s)
    assert len(factors) == 1


class ScalarOracle:
    """Prox of a quadratic with minimizer 1 and an optional upper bound."""

    def __init__(self, upper=np.inf, limit=10, slope=5 / 32):
        self.upper, self.limit = upper, limit
        self.slope = slope
        self.calls = 0
        self.points, self.records = [], []

    def prox(self, z, rho):
        assert rho == 1.0
        self.calls += 1
        self.points.append(z.item().real)
        return np.minimum(z.real + self.slope * (1 - z.real), self.upper).astype(
            complex
        )

    def project(self, h):
        return np.maximum(0, h.real).astype(complex)

    def record(self, w, r, **diagnostics):
        json.dumps(diagnostics, allow_nan=False)
        self.records.append(diagnostics)
        assert len(self.records) == self.calls
        return np.linalg.norm(r - w) < 1e-12


def test_affine_root():
    oracle = ScalarOracle()
    run(oracle, np.array([[[0.2 + 0j]]]))
    np.testing.assert_allclose(oracle.points, [0.2, 0.4, 1.0])


def test_step_cap_on_slow_contraction():
    oracle = ScalarOracle(limit=5, slope=1e-4)
    run(oracle, np.array([[[0.2 + 0j]]]))
    a, b = oracle.points[-2:]
    assert oracle.records[-1]["broyden_scale"] < 1
    np.testing.assert_allclose(b - a, 50 * oracle.slope * (1 - a))


def test_rejected_trial_costs_one_call_and_retries_from_previous():
    for limit in (3, 4):
        oracle = ScalarOracle(upper=0.55, limit=limit)
        run(oracle, np.array([[[0.2 + 0j]]]))
        np.testing.assert_allclose(oracle.points, [0.2, 0.4, 1.0, 0.55][:limit])
        assert len(oracle.records) == oracle.calls == limit
        assert oracle.records[2]["broyden_rejected"]
