"""Offline tests. Fetch both verified inputs once for the full-case checks."""

import json
from pathlib import Path

import cvxpy as cp
import numpy as np
import pytest

from . import inputs
from .adapter import build_case
from .replay import replay
from .shunts import reconstruct_reactors


@pytest.fixture(scope="module")
def sources():
    if not any((inputs.INPUT_DIR / f).exists() for f in inputs.SHA256):
        pytest.skip(
            "Arizona reference not cached; run python -m experiments.gridsfm_arizona --fetch"
        )
    return inputs.load_inputs(inputs.INPUT_DIR)


def test_reject_substituted_input_before_decoding_or_redownloading(
    tmp_path, monkeypatch
):
    path = tmp_path / inputs.MODEL
    path.write_bytes(b"{}")
    monkeypatch.setattr(
        inputs, "urlopen", lambda *a, **kw: pytest.fail("unexpected download")
    )
    for read in (inputs.load_inputs, inputs.fetch):
        with pytest.raises(ValueError, match="expected SHA-256"):
            read(tmp_path)
    assert path.read_bytes() == b"{}"


def test_frozen_published_point(sources, monkeypatch):
    monkeypatch.setattr(
        cp.Problem, "solve", lambda *a, **kw: pytest.fail("unexpected solve")
    )
    model, ac = sources
    reactors = reconstruct_reactors(model)
    metrics = replay(model, ac, reactors)
    frozen = json.loads(Path(__file__).with_name("FROZEN_REPLAY.json").read_text())
    assert frozen["sha256"] == inputs.SHA256
    assert frozen["dataset_revision"] == inputs.REVISION
    assert reactors == pytest.approx(
        {
            int(k): v
            for k, v in frozen["additional_shunt_bs_pu_by_external_bus"].items()
        },
        abs=1e-12,
        rel=0,
    )
    ref = frozen["metrics"]
    assert metrics["source_case"] == ref["source_case"]
    assert metrics["objective"]["cvxopf"] == pytest.approx(
        ref["objective"]["published"], rel=0, abs=1e-6
    )
    assert metrics["balances"]["raw_q_mvar_by_bus"] == pytest.approx(
        ref["balances"]["raw_q_mvar_by_bus"], rel=0, abs=1e-7
    )
    assert metrics["operating_limits"]["interface_flow_mw"] == pytest.approx(
        127.266593, abs=1e-6, rel=0
    )


def test_wrong_reactor_fails_physical_replay(sources):
    model, ac = sources
    reactors = reconstruct_reactors(model)
    reactors[102] *= 0.9
    with pytest.raises(ValueError, match="corrected stored-flow Q balance"):
        replay(model, ac, reactors)


def test_converted_device_boxes_costs_and_two_terminal_ratings(sources):
    model, _ = sources
    build = build_case(model, {})
    gens = [model["gen"][k] for k in sorted(model["gen"], key=int)]
    for name, source in (
        ("Pgmin", "pmin"),
        ("Pgmax", "pmax"),
        ("Qgmin", "qmin"),
        ("Qgmax", "qmax"),
    ):
        np.testing.assert_allclose(
            build.data[name], [g[source] for g in gens], rtol=1e-14
        )
    # Away from the published point, the coefficient scaling must still give
    # the same objective. Empty polynomials contribute zero for *any* Pg.
    pg = np.array([(g["pmin"] + g["pmax"]) / 2 for g in gens])
    build.variables["Pg"].value = pg
    expected = sum(np.polyval(g["cost"], p) for g, p in zip(gens, pg, strict=True))
    assert build.prob.objective.value == pytest.approx(expected, rel=1e-14)

    ratings = np.array(
        [model["branch"][k]["rate_a"] for k in sorted(model["branch"], key=int)]
    )
    np.testing.assert_allclose(
        build.data["branch_rate_a_mva"], model["baseMVA"] * ratings
    )
    for end in ("from", "to"):
        p = build.expressions[f"branch_p_{end}_pu"]
        q = build.expressions[f"branch_q_{end}_pu"]
        (row,) = [
            c
            for c in build.prob.constraints
            if {v.id for v in c.variables()} == {p.id, q.id}
        ]
        # Each of P and Q is below the rating; their apparent power is not.
        p.value = q.value = 0.8 * ratings
        assert np.all(row.violation() > 0)
        p.value = q.value = 0.7 * ratings
        np.testing.assert_array_equal(row.violation(), np.zeros(len(ratings)))


def test_graph_enforces_angle_and_interface_limits(sources):
    # The witness is inside both limits: probe the actual constraints away
    # from it, on each side. These assignments are not candidate AC solutions.
    model, _ = sources
    build = build_case(model, reconstruct_reactors(model))
    angle_lo, angle_hi, iface_lo, iface_hi = build.prob.constraints[-4:]
    branch_ids = sorted(model["branch"], key=int)
    branches = [model["branch"][k] for k in branch_ids]
    buses = sorted(map(int, model["bus"]))
    # Each endpoint's external ID determines its probe angle, independently
    # of the adapter's external-to-internal index map.
    probe = {i: np.sin(i * 2.3) * 3.0 for i in buses}
    angles = np.array([probe[r["f_bus"]] - probe[r["t_bus"]] for r in branches])
    for sign in (1, -1):
        build.variables["theta"].value = sign * np.array([[probe[i]] for i in buses])
        lower = np.maximum(0, [r["angmin"] for r in branches] - sign * angles)
        upper = np.maximum(0, sign * angles - [r["angmax"] for r in branches])
        np.testing.assert_allclose(angle_lo.violation(), lower, atol=1e-14)
        np.testing.assert_allclose(angle_hi.violation(), upper, atol=1e-14)

    # Probe every member independently, and use the opposite direction on
    # an unlisted branch. A sum of magnitudes, or use of to-end flows, fails.
    listed = ["89", "92", "107", "122", "123", "125", "195", "318"]
    p_from = build.expressions["branch_p_from_pu"]
    for sign in (1, -1):
        for k in listed:
            flows = np.zeros(len(branch_ids))
            flows[branch_ids.index(k)] = sign * 23.0
            flows[branch_ids.index("1")] = -sign * 7.0
            p_from.value = flows
            assert iface_lo.violation() == pytest.approx(2 if sign < 0 else 0)
            assert iface_hi.violation() == pytest.approx(2 if sign > 0 else 0)
    flows = np.zeros(len(branch_ids))
    flows[[branch_ids.index(k) for k in listed[:2]]] = [18, -18]
    p_from.value = flows
    assert iface_lo.violation() == iface_hi.violation() == 0
