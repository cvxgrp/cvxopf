import numpy as np
import pytest
from experiments.opf_splitting.trust import batch, screen, separation as sep
from experiments.opf_splitting.trust.audit_economic import read
from experiments.opf_splitting.correction.method import voltage


@pytest.mark.parametrize("case", batch.history.CASES)
def test_derivatives_and_device_outer_box(case):
    kw = batch.history.fixture(case)
    build = batch.build_opf_multistep(**kw)
    data = build.data
    ip = read(batch.history.SOURCE / f"{case}_ipopt.json")["candidate"]
    lo, hi = sep.boxes(kw)
    rng = np.random.default_rng(19)

    def power(v):
        s = data["baseMVA"] * v * (data["Ybus"] @ v).conj()
        return np.r_[s.real, s.imag]

    for k, v in enumerate(voltage(ip)):
        s, a, b = sep.jacobians(data["Ybus"], data["baseMVA"], v)
        assert np.all((s >= lo[k] - 1e-4) & (s <= hi[k] + 1e-4))
        d, e = rng.normal(size=(2, len(v)))
        dv = v * (d + 1j * e)
        np.testing.assert_allclose(
            a @ d + b @ e, (power(v + dv) - power(v - dv)) / 2, rtol=1e-10, atol=1e-9
        )
    for w in sep.witness(kw, build, ip):
        assert w["gap"] < screen.CUTOFF
    assert not screen.inspect(kw, build, ip)["reject"]
