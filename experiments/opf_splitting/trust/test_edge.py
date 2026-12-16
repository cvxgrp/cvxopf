"""Check the screen against actual tangent terminal powers."""

import numpy as np
import pytest
from experiments.opf_splitting.trust import batch, edge


@pytest.mark.parametrize("name", ["case9_ramp", "case14_ramp", "case30_valley"])
def test_necessary(name):
    case = batch.history.fixture(name)["case"]
    case = dict(case, branch=case["branch"].copy())
    case["branch"][0, 8:10] = [1.07, 12.0]
    case["branch"][1, 10] = 0
    case["branch"][2, 4] = -0.05
    rng = np.random.default_rng(8351)
    n = len(case["bus"])
    a = rng.uniform(0.88, 1.15, (60, n)) * np.exp(
        1j * rng.uniform(-0.65, 0.65, (60, n))
    )
    lo = case["bus"][:, 12] ** 2
    w = rng.uniform(lo, case["bus"][:, 11] ** 2, (60, n))
    d = a * (0.5 * (w / abs(a) ** 2 - 1) + 1j * rng.normal(0, 0.1, size=a.shape))
    np.testing.assert_allclose(abs(a) ** 2 + 2 * (a.conj() * d).real, w)
    rows, floors = edge.floor(case, a)
    _, stronger = edge.floor(case, a, w)
    assert np.min(stronger - floors) > -1e-10
    ids = {bus[0]: i for i, bus in enumerate(case["bus"])}
    for j, k in enumerate(rows):
        row = case["branch"][k]

        def ends(v):
            p = v[:, ids[row[0]]] / ((row[8] or 1.0) * np.exp(1j * np.deg2rad(row[9])))
            q = v[:, ids[row[1]]]
            i = (p - q) / complex(row[2], row[3])
            return case["baseMVA"] * np.array(
                [
                    p * (i + 0.5j * row[4] * p).conj(),
                    q * (-i + 0.5j * row[4] * q).conj(),
                ]
            )

        actual = np.max(abs(ends(a + d) - ends(d)), axis=0)
        assert np.min(actual - stronger[:, j]) >= -1e-9
    with pytest.raises(ValueError):
        edge.floor(case, np.zeros_like(a))
