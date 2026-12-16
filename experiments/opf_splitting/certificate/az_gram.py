"""Exact sparse residual for Arizona's illustrative blocks, no OPF or shift search."""

from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from time import perf_counter, process_time

import numpy as np
import scipy.sparse as sp

from . import arizona as az
from ..trust import arizona_scale as fixture

ROOT = Path(__file__).resolve().parents[1] / "results"
SOURCE = "cf48dff8d3151e5865ea463ddc30707092fe887074dced7a11e3c7848dd3a5a7"
GRID = 1 << 42


def dyadics(values):
    pairs = [float(x).as_integer_ratio() for x in values]
    scale = max(d for _, d in pairs)
    return [a * (scale // d) for a, d in pairs], scale


def network(y):
    rows = y.tocoo()
    m = rows.nnz
    data, scale = dyadics(np.r_[rows.data.real, rows.data.imag])
    return list(zip(rows.row.tolist(), rows.col.tolist(), data[:m], data[m:])), scale


def gram(net, base, p, q, shift, factor, order):
    """Return exact infinity-norm allowance, with absolute real + imaginary parts."""
    n = len(p)
    entries, yscale = net
    weights, wscale = dyadics(np.r_[p, q])
    sn, sd = float(shift).as_integer_ratio()
    hscale = 2 * yscale * wscale
    scale = max(sd, hscale, GRID**2)
    if base != int(base) or not factor.has_canonical_format:
        raise ValueError("Expected integer base and canonical CSC factor")
    gain = int(base) * (scale // hscale)
    residual = {(i, i): (sn * (scale // sd), 0) for i in range(n)}

    def add(i, j, x, y):
        a, b = residual.get((i, j), (0, 0))
        residual[i, j] = a + x, b + y

    # Construct Herm(base * diag(p+jq) * Y) before any floating products.
    for i, j, g, b in entries:
        u, v = weights[i], weights[n + i]
        x, y = gain * (u * g - v * b), gain * (u * b + v * g)
        add(i, j, x, y)
        add(j, i, x, -y)

    # Subtract each quantized column outer product in original bus order.
    unit = scale // GRID**2
    for start, end in zip(factor.indptr[:-1], factor.indptr[1:], strict=True):
        column = [
            (order[i], round(float(z.real) * GRID), round(float(z.imag) * GRID))
            for i, z in zip(
                factor.indices[start:end], factor.data[start:end], strict=True
            )
        ]
        for i, a, b in column:
            for j, c, d in column:
                add(i, j, -unit * (a * c + b * d), -unit * (b * c - a * d))
    sums = [0] * n
    for (i, _), (a, b) in residual.items():
        sums[i] += abs(a) + abs(b)
    return Fraction(max(sums), scale)


def measure(y, net, base, old):
    t, shift = old["t"], old["shift"]
    start = perf_counter()
    h, p, q = az.voltage_block(y, base, t)
    lu, d = az.shifted(h, shift)
    if d.min() <= 0 or az.row_sums(h).max() != old["scale"]:
        raise ValueError("Changed saved block or invalid pivot")
    order = np.argsort(lu.perm_c).tolist()
    factor = lu.L.multiply(np.sqrt(d)[None, :]).tocsc()
    factor.sort_indices()
    ready = perf_counter()
    error = gram(net, base, p, q, shift, factor, order)
    lower = -Fraction(shift) - error
    end = perf_counter()
    out = dict(
        t=t,
        shift=shift,
        error=str(error),
        lower=str(lower),
        relative_error=float(error) / old["scale"],
        p=p.tolist(),
        q=q.tolist(),
        proposal_s=ready - start,
        exact_s=end - ready,
    )
    if t in az.DENSE:
        diff = (old["eigen_min"] - float(lower)) / old["scale"]
        if not 0 <= diff < 5e-11:
            raise ValueError("Unexpected disagreement with dense control")
        out["dense_diff_relative"] = diff
    return out


def run():
    raw = (ROOT / "az_certificate_001/probe.json").read_bytes()
    old = json.loads(raw)
    if (
        hashlib.sha256(raw).hexdigest() != SOURCE
        or hashlib.sha256(Path(az.__file__).read_bytes()).hexdigest()
        != old["script_sha256"]
        or old["hashes"] != fixture.SHA256
        or any(os.getenv(k) != "1" for k in az.THREADS)
    ):
        raise ValueError("Changed Arizona inputs, code or threading")
    model, _ = fixture.load_inputs(az.INPUT_DIR)
    case = fixture.matpower_case(model, fixture.reconstruct_reactors(model))
    y = sp.csc_matrix(
        fixture.make_ybus_matpower(fixture.reindex_case_to_consecutive(case)[0])
    )
    cpu = process_time()
    start = perf_counter()
    net = network(y)
    setup = perf_counter() - start
    hours = [measure(y, net, case["baseMVA"], v) for v in old["hours"]]
    return dict(
        wall_s=perf_counter() - start,
        cpu_s=process_time() - cpu,
        setup_s=setup,
        input_sha256=SOURCE,
        code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        scope="Exact lower eigenvalue bounds on synthetic voltage blocks only",
        grid=GRID,
        network_dyadics=net,
        hours=hours,
    )


if __name__ == "__main__":
    name = sys.argv[1]
    if not re.fullmatch(r"az_gram_[0-9]{3}", name):
        raise ValueError("Expected az_gram_NNN")
    path = ROOT / name
    path.mkdir()
    report = run()
    with (path / "probe.json").open("x") as out:
        json.dump(report, out, allow_nan=False, indent=2)
