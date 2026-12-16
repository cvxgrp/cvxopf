"""Cheap necessary per-edge condition on rank-one voltage-product tangents."""

import numpy as np


def floor(case, v, minimum=None):
    """Return terminal MVA lower bounds, per hour and in-service physical row."""
    buses = case["bus"]
    b = case["branch"]
    rows = np.flatnonzero(b[:, 10] > 0)
    data = b[rows]
    index = {int(r[0]): i for i, r in enumerate(buses)}
    i, j = [np.array([index[k] for k in col.astype(int)], int) for col in data[:, :2].T]
    tap = np.where(data[:, 8] == 0, 1, data[:, 8]) * np.exp(1j * np.deg2rad(data[:, 9]))
    a, b = v[:, i] / tap, v[:, j]
    if not (np.all(np.isfinite(v)) and np.all(np.abs(v) > 0)):
        raise ValueError("Need nonzero finite center")
    lam = abs(b) ** 2 / (abs(a) ** 2 + abs(b) ** 2)
    lo = buses[:, 12] ** 2 if minimum is None else minimum
    h = lam * lo[..., i] / abs(tap) ** 2 + (1 - lam) * lo[..., j]
    dist = abs(a - b) ** 2 / (2 * abs(a) * abs(b))
    z = abs(data[:, 2] + 1j * data[:, 3])
    if np.any(z <= 0):
        raise ValueError("Zero impedance")
    return rows, case["baseMVA"] * h * np.maximum(dist / z - abs(data[:, 4]) / 2, 0)


def critical(case, v):
    rows, bound = floor(case, v)
    limits = case["branch"][rows, 5]
    ratios = np.divide(bound, limits, out=np.zeros_like(bound), where=limits > 0)
    t, e = np.unravel_index(ratios.argmax(), ratios.shape)
    line = case["branch"][rows[e]]
    return dict(
        interval=int(t),
        from_bus=int(line[0]),
        to_bus=int(line[1]),
        floor_mva=float(bound[t, e]),
        rating_mva=float(limits[e]),
        ratio=float(ratios[t, e]),
        reject=bool(ratios[t, e] > 1 + 1e-6),
    )
