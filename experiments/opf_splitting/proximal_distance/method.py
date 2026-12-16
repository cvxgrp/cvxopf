"""Proximal-distance majorization with a fixed penalty schedule."""

import numpy as np


def run(oracle, start) -> None:
    R = start  # Already a voltage outer product.
    while oracle.calls < oracle.limit:
        rho = 100.0 ** min(oracle.calls // 100, 4)
        W = oracle.prox(R, rho)
        R_new = oracle.project(W)
        gap = float(np.linalg.norm(W - R_new))
        if oracle.record(
            W,
            R_new,
            mm_penalty=rho,
            mm_step=float(np.linalg.norm(R_new - R)),
            mm_objective=oracle.cost / 1e4 + 0.5 * rho * gap**2,
        ):
            return
        R = R_new
