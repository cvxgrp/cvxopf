"""Optional, read-only static Arizona scale probe; no grid optimization or download."""

import json
from pathlib import Path
import numpy as np
from cvxopf.network import make_ybus_matpower, reindex_case_to_consecutive
from experiments.gridsfm_arizona.inputs import load_inputs, SHA256, MODEL
from experiments.gridsfm_arizona.adapter import matpower_case
from experiments.gridsfm_arizona.shunts import reconstruct_reactors
from experiments.gridsfm_arizona.day_model import BATTERY_IDS
from . import physical
from .audit_economic import network


def probe():
    directory = Path(__file__).resolve().parents[2] / "gridsfm_arizona/results/inputs"
    model, _ = load_inputs(directory)
    case = matpower_case(model, reconstruct_reactors(model))
    y = make_ybus_matpower(reindex_case_to_consecutive(case)[0])
    n = len(y)
    f = physical.incidence(case)
    gram = physical.gram_error(f, y)
    g = physical.rectangular(f)
    rng = np.random.default_rng(786)
    d = rng.normal(0, 0.01, (3, n)) + 1j * rng.normal(0, 0.01, (3, n))
    _, _, expected = network(case, d)
    actual = case["baseMVA"] * np.sum(
        (g @ np.vstack([d.real.T, d.imag.T])) ** 2, axis=0
    )
    np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-10)
    if gram > 1e-9:
        raise ValueError("Unexpected Gram mismatch")
    gen = list(model["gen"].values())
    return dict(
        model_sha256=SHA256[MODEL],
        n=n,
        ng=len(gen),
        nl=len(case["branch"]),
        nonpricing=sum(not u["cost"] or u["index"] in BATTERY_IDS for u in gen),
        gram_max_abs=gram,
        max_loss_error_mw=float(np.max(abs(actual - expected))),
        rectangular_shape=g.shape,
        nnz=g.nnz,
        week_structural_entries=g.nnz * 168,
        dense_upper=(2 * n) ** 2 * 168,
    )


if __name__ == "__main__":
    print(json.dumps(probe(), indent=2))
