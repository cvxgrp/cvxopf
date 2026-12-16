"""Read-only adaptive archive replay, including charges, audit and weighted row bounds."""

import json
from pathlib import Path

import numpy as np
import pytest

from experiments.opf_splitting.adaptive import report, run, witness

HERE = Path(__file__).parent
RESULTS = run.SOURCE.parent / "adaptive_001"
archived = pytest.mark.skipif(not RESULTS.exists(), reason="adaptive_001 not present")


def read(name):
    return json.loads((RESULTS / name).read_text())


@archived
def test_replay():
    rows = report.report(RESULTS)
    assert len(rows) == 128
    for policy, passed, calls, within in [
        ("fixed", 24, 38, 24),
        ("wide", 29, 42, 29),
        ("expand", 29, 74, 24),
        ("screened", 29, 64, 24),
    ]:
        group = [r for r in rows if r["policy"] == policy]
        assert len(group) == 32
        assert sum(r["outcome"] == "passed" for r in group) == passed
        assert sum(r["attempts"] for r in group) == calls
        assert sum(r["pass_within_three"] for r in group) == within


@archived
def test_rejects_changed_center_and_omitted_attempt_time():
    name = "case30_ramp"
    kw = run.fixture(name)
    build = run.build_opf_multistep(**kw)
    key = name, 10, "expand"
    row = read("case30_ramp_10_expand.json")
    source = run.SOURCE / "case30_ramp_10.json"
    point = run.selected(json.loads(source.read_text()))["point"]
    src = dict(
        origin=point,
        source=run.fingerprint(source),
        call=10,
        candidate=run.digest(point),
    )
    bound = run.lower_bound(kw, point)
    row["attempts"][1]["center"] = 1
    with pytest.raises(ValueError, match="changed center"):
        report.verify(build, kw, key, src, row, bound, {})

    row["attempts"][1]["center"] = 0
    row["wall_s"] = row["attempts"][-1]["solve_s"]
    with pytest.raises(ValueError, match="Omitted"):
        report.verify(build, kw, key, src, row, bound, {})


@archived
def test_saved_witnesses():
    kw = run.fixture("case30_ramp")
    steps = read("case30_ramp_100_wide.json")["attempts"]
    guide = steps[-1]["candidate"]
    records = json.loads((HERE / "adaptive_001_witness.json").read_text())
    assert [r["budget"] for r in records] == list(run.BUDGETS)
    for record in records:
        budget = record["budget"]
        path = run.SOURCE / f"case30_ramp_{budget}.json"
        point = run.selected(json.loads(path.read_text()))["point"]
        a, b, g, h, names = witness.rows(kw, point, guide)
        u = record["equality_weights"]
        w = np.r_[u, [record["support_weights"][k] for k in names]]
        bound = witness.check(a, b, g, h, w)
        assert bound == pytest.approx(record["lower_pu"], abs=1e-11)
        if budget == 100:
            delta = (
                run.method.voltage(steps[0]["candidate"]) - run.method.voltage(point)
            )[-1]
            d = np.r_[delta.real, delta.imag[1:]]
            assert 0.008 < bound <= abs(d).max() <= 0.016 + 1e-9
            np.testing.assert_allclose(a @ d, b, rtol=0, atol=1e-7)
            assert (g @ d - h).min() >= -1e-7
        else:
            assert bound > 0.016
        w[-1] *= -1
        with pytest.raises(ValueError, match="support weights"):
            witness.check(a, b, g, h, w)
