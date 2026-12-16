"""Relaxed DR and the horizon demo's safeguarded Anderson control."""

import numpy as np


def dr(oracle, start, *, accelerate=False):
    z = start
    backup = None
    hist = []
    while oracle.calls < oracle.limit:
        w = oracle.prox(z, 1.0)
        r = oracle.project(2 * w - z)
        gap = np.linalg.norm(r - w)
        rejected = backup is not None and gap > 2 * backup[1]
        if oracle.record(w, r, rejected=bool(rejected)):
            return
        f = 1.6 * (r - w)
        if not accelerate:
            z = z + f
            continue
        if rejected:
            z = backup[0]
            hist.clear()
            backup = None
            continue
        backup = (z + f, gap)
        hist.append((z.flatten(), f.flatten()))
        hist = hist[-41:]
        if len(hist) == 1:
            z = z + f
            continue
        a, b = map(np.array, zip(*hist))
        d = np.diff(b, axis=0)
        g = (d.conj() @ d.T).real
        c = np.linalg.solve(
            g + max(1e-10 * np.trace(g), 1e-30) * np.eye(len(g)),
            (d.conj() @ b[-1]).real,
        )
        z = z + f - (c @ np.diff(a + b, axis=0)).reshape(z.shape)
