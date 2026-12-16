"""Restarted inverse Broyden for the rank-one Douglas–Rachford residual."""

import numpy as np


def _inner(x, y):
    return np.vdot(x, y).real


def _apply(factors, v, *, adjoint=False):
    result = -1.6 * v
    for left, right in factors:
        if adjoint:
            left, right = right, left
        result += left * _inner(right, v)
    return result


def _update(factors, s, y):
    ss = _inner(s, s)
    if not ss or not _inner(y, y):
        return
    if len(factors) == 40:
        factors.clear()
    p = _apply(factors, y)
    c = _inner(s, p) / ss
    if abs(c) < 0.2:
        # Damp the transformed secant toward s to keep the denominator usable.
        target = -0.2 if c < 0 else 0.2
        theta = (1 - target) / (1 - c)
        p = theta * p + (1 - theta) * s
    right = _apply(factors, s, adjoint=True) / _inner(s, p)
    factors.append((s - p, right))


def run(oracle, start) -> None:
    z = start
    factors = []
    last_z = last_f = last_gap = None
    scale = 1.0
    while oracle.calls < oracle.limit:
        w = oracle.prox(z, 1.0)
        r = oracle.project(2 * w - z)
        f = r - w
        gap = float(np.linalg.norm(f))
        rejected = bool(factors) and gap > 2 * last_gap
        if oracle.record(
            w,
            r,
            broyden_memory=len(factors),
            broyden_scale=scale,
            broyden_rejected=rejected,
        ):
            return
        if rejected:
            factors.clear()
            z = last_z + 1.6 * last_f
            scale = 1.0
            continue
        if last_z is not None:
            _update(factors, z - last_z, f - last_f)
        last_z, last_f, last_gap = z, f, gap
        step = -_apply(factors, f)
        length = float(np.linalg.norm(step))
        scale = 50 * gap / length if length > 50 * gap else 1.0
        z = z + scale * step
