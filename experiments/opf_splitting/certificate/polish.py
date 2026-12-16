"""Small full-subspace control, including the strengthened bus-8 block."""

from dataclasses import replace
from pathlib import Path
import cvxpy as cp
import numpy as np
from scipy.linalg import null_space
from . import spectral as sp, certify as cert, run, refine, witness as wit, verify
from ..trust import batch, guard, reuse

CHECKED = "cert_checked_001"


def full(name):
    kw, data = cert.admit(name)
    U = cert.F(data["exact_upper"])
    prev = run.read(cert.file(cert.MAIN, name))
    old = run.read(cert.file(CHECKED, name))
    assert old["audit"]["exact_upper"] == str(U)
    prior = wit.unpack(prev["arms"]["tangent"]["witness"])
    b = batch.build_opf_multistep(**reuse.fixture(name, "fresh"))
    n = b.data["nb"]
    zero = n == 14
    assert n <= 14
    value, cs, dev, active = sp.prices(kw, prior)
    C = sp.coefficients(kw, active)
    offset = np.zeros((kw["T"], n, n))
    P = np.eye(n)
    if zero:
        P = null_space(refine.current(kw))
        r = np.array([s["price"] for s in old["arms"]["tangent_leaf"]["best"]])
        line = np.eye(n)[7] - np.eye(n)[6]
        offset = r[:, None, None] * np.outer(line, line)
        _, den = verify.eliminate(kw)
        k = r * float(den)
        x = np.asarray(data["center"])[0, :, n + 4]
        g = kw["generators"][4]
        assert g.bus == 8
        # Generator-only bus: p in generator support is physical price
        # plus local quadratic correction; q plus exact box-secant slope.
        dev["p"] = dev["p"] - np.outer(2 * k * x, np.eye(n)[7])
        dev["q"] = dev["q"] - np.outer(k * (g.q_max_mvar + g.q_min_mvar), np.eye(n)[7])
    for t, H in enumerate(wit.matrices(kw, prior) + offset):
        s, V = np.linalg.eigh(P.conj().T @ H @ P)
        U0 = P @ (V / np.sqrt(np.maximum(1, abs(s))))
        cone = sp.subspace(U0, C, dev, t)
        A = U0.conj().T @ offset[t] @ U0
        cs.append(cone.args[0] + np.block([[A.real, -A.imag], [A.imag, A.real]]) >> 0)
    model = replace(b, prob=cp.Problem(cp.Maximize(value), cs))
    e = guard.econ.solve(model)
    arm = dict(evidence=e)
    if "outcome" not in e:
        w = sp.to_witness(dev, prior, active)
        arm.update(cert.score(kw, U, w, zero, zero), witness=wit.pack(w))
    return dict(
        audit=old["audit"], arms={"full_rotated": arm}, returned=int("gap_pct" in arm)
    )


def config():
    setup = cert.settings()
    setup["order"] = [k for k in setup["order"] if not k.startswith("case30")]
    setup["polish"] = batch.fingerprint(Path(__file__))
    setup["prior"] = {
        k: batch.fingerprint(cert.file(CHECKED, k)) for k in setup["order"]
    }
    return setup


if __name__ == "__main__":
    path, resume = batch.cli()
    run.run(path, config(), resume, full)
