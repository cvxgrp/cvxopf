"""Two projected Moreau-envelope steps per scaled multiplier update."""

import numpy as np


def run(oracle, start) -> None:
    rho = 1.0
    R = start
    U = np.zeros_like(R)
    while oracle.calls < oracle.limit:
        for inner_step in (1, 2):
            if oracle.calls >= oracle.limit:
                return
            W = oracle.prox(R - U, rho)
            # R - grad / rho = W + U for grad = rho * (R - U - W).
            R_next = oracle.project(W + U)
            step_norm = float(np.linalg.norm(R_next - R))
            R = R_next
            if oracle.record(
                W, R, inner_step=inner_step, projected_step_norm=step_norm
            ):
                return
        U += W - R
