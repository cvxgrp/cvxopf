"""Time the voltage-block spectral check only. No OPF, Arizona dual or certificate."""

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sys
from time import perf_counter

import numpy as np
import scipy
import scipy.sparse as sp
from scipy.sparse.linalg import splu

from experiments.gridsfm_arizona.inputs import INPUT_DIR
from ..trust import arizona_scale as az

THREADS = (
    "OPENBLAS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "OMP_NUM_THREADS",
    "RAYON_NUM_THREADS",
)
RTOL = 1e-11
DENSE = (0, 1, 2, 23, 83, 167)


def voltage_block(y, base, t):
    """Illustrative P/Q balance multipliers, indexed in the fixture's bus order."""
    i = np.arange(y.shape[0])
    day = 2 * np.pi * t / 24
    week = 2 * np.pi * t / 168
    p = 25 + 3 * np.sin(day) + 0.1 * np.cos(0.13 * i + week)
    q = 0.05 * np.sin(0.17 * i - day - week)
    a = y.multiply((base * (p + 1j * q))[:, None]).tocsc()
    return ((a + a.getH()) * 0.5).tocsc(), p, q


def row_sums(h):
    return np.asarray(abs(h).sum(axis=1)).ravel()


def shifted(h, shift):
    """Use the signs only to search. Explicitly check the final positive factor."""
    a = h.copy()
    a.setdiag(h.diagonal() + shift)
    lu = splu(
        a,
        diag_pivot_thresh=0,
        permc_spec="MMD_AT_PLUS_A",
        options={"SymmetricMode": True, "Equil": False},
    )
    if not np.array_equal(lu.perm_r, lu.perm_c):
        raise ValueError("Not a symmetric permutation")
    pivots = lu.U.diagonal().real
    if not np.isfinite(pivots).all():
        raise ValueError("Nonfinite pivots")
    return lu, pivots


def check(h, shift):
    """Reconstruct a PSD matrix and charge the Hermitian error in infinity norm."""
    lu, d = shifted(h, shift)
    if d.min() <= 0:
        raise ValueError("Failed to reproduce the positive factor")
    order = np.argsort(lu.perm_c)
    a = h[order][:, order]
    a.setdiag(a.diagonal() + shift)
    lower = lu.L
    residual = a - lower.multiply(d[None, :]) @ lower.conj().T
    err = row_sums(residual).max()
    return dict(
        min_pivot=d.min(),
        nnz_l=int(lower.nnz),
        error_inf=err,
        estimate=-shift - err,
    )


def search(h):
    """Find a working nonnegative shift by bisection from a Gershgorin bound."""
    sums = row_sums(h)
    scale = sums.max()
    tol = RTOL * scale
    lo = hi = 0.0
    count = 1
    if shifted(h, 0)[1].min() <= 0:
        hi = max(0.0, (sums - 2 * h.diagonal().real).max()) + tol
        while hi - lo > tol:
            mid = (lo + hi) / 2
            if shifted(h, mid)[1].min() > 0:
                hi = mid
            else:
                lo = mid
            count += 1
    # Move off the singular boundary. Retain and charge any failed checks.
    start = perf_counter()
    errors = []
    for margin in (1, 2, 4, 8, 16):
        shift = hi + margin * tol
        result = check(h, shift)
        errors.append(result["error_inf"])
        if errors[-1] <= tol:
            return dict(
                **result,
                scale=scale,
                shift=shift,
                margin=margin,
                errors=errors,
                factors=count + len(errors),
                verify_s=perf_counter() - start,
            )
    raise ValueError("Large or nonfinite factor residual")


def measure(y, base, t):
    start = perf_counter()
    h, p, q = voltage_block(y, base, t)
    assembled = perf_counter()
    row = search(h)
    end = perf_counter()
    row.update(
        t=t,
        nnz_h=int(h.nnz),
        assembly_s=assembled - start,
        search_verify_s=end - assembled,
    )
    # Outside timings: validate both the multiplier sign and base scaling.
    v = np.exp(0.05j * np.sin(np.arange(len(p)) + t))
    s = base * v * (y @ v).conj()
    np.testing.assert_allclose(
        np.vdot(v, h @ v), p @ s.real + q @ s.imag, rtol=1e-10, atol=1e-7
    )
    if t in DENSE:
        start = perf_counter()
        value = np.linalg.eigvalsh(h.toarray())[0]
        row.update(dense_s=perf_counter() - start, eigen_min=value)
        gap = (value - row["estimate"]) / row["scale"]
        if not -1e-13 <= gap <= (2 + row["margin"]) * RTOL:
            raise ValueError("Disagreement with dense spectrum")
    return row


def run():
    threads = {name: os.environ.get(name) for name in THREADS}
    if set(threads.values()) != {"1"}:
        raise ValueError("Set all four thread limits to 1")
    model, _ = az.load_inputs(INPUT_DIR)
    case = az.matpower_case(model, az.reconstruct_reactors(model))
    y = sp.csc_matrix(az.make_ybus_matpower(az.reindex_case_to_consecutive(case)[0]))
    if y.shape != (730, 730) or y.nnz <= 730:
        raise ValueError("Unexpected static input")
    return dict(
        scope="Illustrative multipliers only; no Arizona OPF or certification",
        hashes=az.SHA256,
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        platform=platform.platform(),
        architecture=platform.machine(),
        logical_cpus=os.cpu_count(),
        python=platform.python_version(),
        numpy=np.__version__,
        scipy=scipy.__version__,
        threads=threads,
        n=y.shape[0],
        branches=len(case["branch"]),
        base_mva=case["baseMVA"],
        nnz_y=int(y.nnz),
        rtol=RTOL,
        hours=[measure(y, case["baseMVA"], t) for t in range(168)],
    )


if __name__ == "__main__":
    name = sys.argv[1]
    if not re.fullmatch(r"az_certificate_[0-9]{3}", name):
        raise ValueError("Expected az_certificate_NNN")
    path = Path(__file__).resolve().parents[1] / "results" / name
    path.mkdir()
    report = run()
    with (path / "probe.json").open("x") as out:
        json.dump(report, out, allow_nan=False, indent=2)
