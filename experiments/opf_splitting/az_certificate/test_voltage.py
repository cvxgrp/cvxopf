"""Small independent controls for the one-hour voltage certificate."""

from fractions import Fraction as F
import json
from types import SimpleNamespace

import numpy as np
import pytest

from experiments.opf_splitting.az_certificate import voltage as v


def fixture(y):
    bus = np.zeros((len(y), 13))
    bus[:, 11:13] = [1.5, 0.5]
    return SimpleNamespace(Y=np.array(y, complex), M=100, case={"bus": bus})


def test_signed_box_and_crossing():
    data = fixture([[-1 / 32, 0], [0, 0]])
    result = v.verify(data, [1, 0], [0, 0], [-1, 2], [])
    # A first-bus raise of 33/8 crosses zero. The proposed -1 originally
    # used Vmin², but the final 25/8 must use Vmax²; price only once.
    assert F(result["input_constant"]) == F(1, 4) - 2 * F(9, 4)
    assert F(result["lower"]) == -(F(25, 8) + 2) * F(9, 4)
    assert result["repaired"] == 1
    assert F(result["uniform"]) < F(result["lower"])


def test_imaginary_orientation_exact_gram():
    # Herm(100 diag(j,0) Y) + diag(d) = 50 [[1, j], [-j, 1]].
    data = fixture([[0, 1], [0, 0]])
    g = v.GRID
    args = data, [0, 0], [1, 0], [50, 50]
    # Two identical columns [5, -5j] reconstruct H exactly.
    col = [[0, 5 * g, 0], [1, 0, -5 * g]]
    result = v.verify(*args, [col, col])
    assert result["repair_cost"] == 0
    assert F(result["lower"]) == -225
    col[1][2] *= -1
    assert F(v.verify(*args, [col, col])["lower"]) == -675


def test_local_repair_and_replay():
    data = fixture(np.diag([-10, 0, 1, 0]))
    args = data, np.ones(4), np.zeros(4), np.zeros(4)
    row = json.loads(json.dumps(v.check(*args)))
    assert F(row["lower"]) > F(row["uniform_lower"])
    assert v.verify(*args, row["columns"])["lower"] == row["lower"]
    assert float(F(row["lower"])) == pytest.approx(-2250)
    with pytest.raises(ValueError):
        v.verify(*args, [[[0, 0.1, 1]]])


def test_nonhermitian_input_sampled_injections():
    rng = np.random.default_rng(193)
    data = fixture(rng.normal(size=(7, 7)) + 1j * rng.normal(size=(7, 7)))
    p, q, d = rng.normal(size=(3, 7))
    row = v.check(data, p, q, d)
    z = rng.uniform(0.5, 1.5, (7, 300)) * np.exp(1j * rng.normal(size=(7, 300)))
    s = 100 * z * (data.Y @ z).conj()
    assert float(F(row["lower"])) <= min(p @ s.real + q @ s.imag)
    assert F(row["lower"]) >= F(row["uniform_lower"])
    with pytest.raises(ValueError):
        v.check(data, p[:1], q, d)
