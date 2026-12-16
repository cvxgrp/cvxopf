"""All tests are solver-free, including the interruption rehearsal."""

from fractions import Fraction as F
import pytest

from experiments.opf_splitting.az_certificate import run as lab
from experiments.opf_splitting.device_transfer import fixtures, physical, run, transfer


@pytest.mark.parametrize("a", fixtures.CASES, ids=lambda a: a.name)
def test_match_and_reference(a):
    _, _, K = run.graph(a)
    mapping = transfer.align(a, K)
    assert len(mapping[1]) == K["shape"][0]
    assert isinstance(fixtures.reference(a), F)
    if a.name in fixtures.OLD:
        assert not mapping[3]["changed"]
        saved = next(x for x in lab.read(run.BOOK)["records"] if x["name"] == a.name)
        result = transfer.bound(K, mapping, list(map(F, saved["eta"])))
        assert result["lower"] == saved["lower"]
        assert F(result["stationarity"]) == F(result["transfer"]) == 0
    if a.base == 100 and len(a.p) < 24:
        assert mapping[3]["changed"] > 0


def test_bound_detects_inward_rounding():
    a = fixtures.CASES[2]
    _, _, K = run.graph(a)
    j = K["nonneg"][1]  # upper Pg
    K["b"][j] -= 2.0**-41
    mapping = transfer.align(a, K)
    saved = lab.read(run.BOOK)["records"][2]
    y = list(map(F, saved["eta"]))
    r = transfer.bound(K, mapping, y)
    assert F(r["transfer"]) == y[j] / 2**41 > 0
    assert r["lower"] == saved["lower"]
    K["b"][j] -= 0.1
    with pytest.raises(ValueError, match="coefficients"):
        transfer.align(a, K)


def test_projection_and_stale_graph():
    a = fixtures.CASES[-3]
    _, _, K = run.graph(a)
    m = transfer.align(a, K)
    vals = [0] * K["shape"][0]
    head, j, k = K["soc"][0]
    i = K["nonneg"][0]
    vals[i] = -1
    vals[j] = vals[k] = 1
    with pytest.raises(ValueError, match="orthant"):
        transfer.bound(K, m, list(map(F, vals)))
    vals[i] = 0
    with pytest.raises(ValueError, match="Lorentz"):
        transfer.bound(K, m, list(map(F, vals)))
    y = transfer.make_feasible(K, vals)
    assert y[head] ** 2 >= 2
    assert F(transfer.bound(K, m, y)["lower"]) <= fixtures.reference(a)
    K["data"][0] *= -1
    with pytest.raises(ValueError, match="unrecognized"):
        transfer.align(a, K)


def test_gross_box_does_not_add_a_mode():
    # A full battery discharged to empty entirely by simultaneous operation.
    rho, alpha, beta, K, dt, S = map(F, (1, 0.75, 2, 20, 0.5, 5))
    overlap = K / dt / (beta - alpha)
    c, d = physical.gross_box(rho, alpha, beta, K, dt, S)
    assert S < overlap <= min(c, d)
    with pytest.raises(ValueError):
        physical.gross_box(rho, 1, 1, K, dt, S)


def test_interruption_and_receipts(tmp_path, monkeypatch):
    root = tmp_path / "test"
    monkeypatch.setattr(fixtures, "CASES", fixtures.CASES[:2])
    seen = []

    def fake(a, model):
        seen.append(a.name)
        return dict(
            name=a.name,
            graph=transfer.fingerprint(model[2]),
            solve=dict(status="solver_error"),
        )

    monkeypatch.setattr(run, "propose", fake)
    publish = lab.publish

    def interrupted(path, data):
        publish(path, data)
        if path.suffix == ".gz":
            raise KeyboardInterrupt

    monkeypatch.setattr(lab, "publish", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "resume")
    monkeypatch.setattr(lab, "publish", publish)
    assert not run.process(root, "resume")
    assert not run.process(root, "verify")
    assert seen == [a.name for a in fixtures.CASES]
    with monkeypatch.context() as patch:
        patch.setattr(run, "CAP", 10)
        with pytest.raises(ValueError, match="changed inputs"):
            run.process(root, "resume")

    def altered(path):
        record = read(path)
        if path.name.endswith(".check.json"):
            record["result"]["qualified"] = True
        return record

    read = lab.read
    monkeypatch.setattr(lab, "read", altered)
    with pytest.raises(ValueError, match="proof replay"):
        run.process(root, "verify")
