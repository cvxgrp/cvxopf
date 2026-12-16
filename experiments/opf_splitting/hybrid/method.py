"""One optional handoff between the original screened accelerators."""

from functools import partial
from hashlib import sha256

from ..broyden.method import run as broyden
from ..controls import dr

UPDATES = {"anderson": partial(dr, accelerate=True), "broyden": broyden}
# First rule, patience in charged calls, second rule.
ARMS = {
    "anderson": ("anderson", None, None),
    "broyden": ("broyden", None, None),
    "restart40": ("anderson", 40, "anderson"),
    "hybrid40": ("anderson", 40, "broyden"),
    "hybrid80": ("anderson", 80, "broyden"),
}


class Phase:
    """Stop one acceleration loop on a stall without resetting the shared oracle."""

    def __init__(self, oracle, name, patience=None):
        self.oracle = oracle
        self.name = name
        self.patience = patience
        self.limit = oracle.limit
        self.project = oracle.project
        self.handoff = None

    @property
    def calls(self):
        return self.oracle.calls

    def prox(self, z, rho):
        self.z = z
        return self.oracle.prox(z, rho)

    def record(self, w, r, **diagnostics):
        passed = self.oracle.record(
            w,
            r,
            accelerator=self.name,
            z_sha256=sha256(self.z.tobytes()).hexdigest(),
            **diagnostics,
        )
        if passed or self.patience is None or self.calls == self.limit:
            return passed
        best = self.oracle.best["call"]
        if best == self.calls:
            self.best_z = self.z.copy()
        if self.calls - best == self.patience:
            self.handoff = dict(
                after=self.calls,
                source=best,
                z_real=self.best_z.real.tolist(),
                z_imag=self.best_z.imag.tolist(),
            )
            return True
        return False


def run(oracle, arm):
    first, patience, second = ARMS[arm]
    phase = Phase(oracle, first, patience)
    UPDATES[first](phase, oracle.start)
    if phase.handoff is not None:
        # Fresh acceleration history; no new seed solve or new call budget.
        UPDATES[second](Phase(oracle, second), phase.best_z)
    return phase.handoff
