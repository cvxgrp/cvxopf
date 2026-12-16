import csv
from fractions import Fraction as F

import cvxpy as cp
import numpy as np
import pytest
from experiments.opf_splitting.certificate import evidence, run, verify, witness


def test_receipt_resume_and_isolation(tmp_path):
    setup = {"order": ["a", "b"]}
    calls = []

    def fake(name):
        calls.append(name)
        if name == "b" and len(calls) < 4:
            raise KeyboardInterrupt
        return dict(audit={"passed": True}, arms={}, returned=0)

    path = tmp_path / "fake"
    for resume in [False, True]:
        with pytest.raises(KeyboardInterrupt):
            run.run(path, setup, resume, fake)
    with pytest.raises(ValueError):
        run.run(path, dict(setup, changed=True), True, fake)
    run.run(path, setup, True, fake)
    run.run(path, setup, True, fake)
    assert calls == ["a", "b", "b", "b"]
    assert run.read(path / "b.json")["attempt"] == 2
    assert len(list(path.glob("*.failure.json"))) == 2


def test_portable_without_solvers_or_archives(monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("Historical receipt or solve requested")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    monkeypatch.setattr(run, "inputs", forbidden)
    monkeypatch.setattr(run.batch, "RESULTS", None)
    data = run.read(evidence.PORTABLE)
    with evidence.CSV.open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(data) == 8
    for row in rows:
        name = row["case"]
        L, U = evidence.check(name, data[name])
        assert 0 < F(row["lower"]) <= L <= U <= F(row["upper"])
        assert (U - L) * 10**6 / L <= F(row["relative_ppm"]) < F("0.272")


def test_invalid_center_or_inconsistent_data():
    name = "case14_ramp"
    record = run.read(evidence.PORTABLE)[name]
    with pytest.raises(ValueError, match="Different fixture"):
        evidence.check(name, dict(record, identity="wrong"))
    record["center"][0][0][0] += 1
    with pytest.raises(ValueError, match="contraction"):
        evidence.check(name, record)


def test_bad_spectral_proposal_is_charged(monkeypatch):
    # Deliberately invalid eigensolver estimate and Gram factor. The bound
    # still pays for the entire remainder (true eigenvalues +/- 2).
    monkeypatch.setattr(np.linalg, "eigvalsh", lambda _: np.array([100.0, 101.0]))
    monkeypatch.setattr(np.linalg, "cholesky", lambda h: np.zeros_like(h))
    A = verify.exact(np.zeros((2, 2)))
    B = verify.exact(np.array([[0.0, 2.0], [-2.0, 0.0]]))
    correction, _ = verify.gram(A, B)
    assert correction == 2


@pytest.mark.parametrize("x", [F(0), F(1, 7), F(16), F(2**101, 3), F(1, 10**60)])
def test_outward_root(x):
    s = verify.root(x)
    assert s * s >= x and (not s or (s - F(1, 2**72)) ** 2 < x)


def test_leaf_conditions():
    kw = evidence.fixture("case14_valley")
    P, c = verify.eliminate(kw)
    assert P.shape == (14, 13) and c > 0
    with pytest.raises(AssertionError):
        verify.eliminate(evidence.fixture("case9_ramp"))


def test_independent_support():
    for name, item in run.read(evidence.PORTABLE).items():
        kw = evidence.fixture(name)
        w = witness.unpack(item["prices"])
        case, idx = witness.st.reindex_case_to_consecutive(kw["case"])
        adm = witness.st.make_branch_admittance(case)
        Y = witness.st.make_ybus_matpower(case)
        total = F(0)
        for t, H in enumerate(witness.matrices(kw, w)):
            A, B, k = verify.block(case, adm, Y, w, t)
            np.testing.assert_allclose(
                A.astype(float) + 1j * B.astype(float), H, atol=1e-9, rtol=1e-12
            )
            total += k + verify.devices(kw, idx, w, t)
        assert abs(float(total) - sum(witness.support(kw, w).values())) < 1e-8
