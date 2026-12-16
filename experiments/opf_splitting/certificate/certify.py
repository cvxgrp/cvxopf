"""Combine independently verified witnesses. No optimizer or Newton solve."""

from fractions import Fraction as F
from pathlib import Path
from time import perf_counter

import numpy as np
from ..trust import batch, stationarity as st
from . import run, verify, upper, spectral, witness as wit

MAIN = "certificate_003"
PRICES = "cert_spectral_002"
UPPER = "cert_upper_001"


def file(root, name):
    return batch.RESULTS / root / f"{name}.json"


def settings():
    setup = run.read(file(MAIN, "setup"))
    search = run.read(file(PRICES, "setup"))
    assert search["inputs"] == setup["inputs"] and len(setup["order"]) == 8
    return dict(
        order=setup["order"],
        roots={k: batch.fingerprint(file(k, "setup")) for k in (MAIN, PRICES)},
        sources={
            Path(f).name: batch.fingerprint(Path(f))
            for f in (
                __file__,
                verify.__file__,
                upper.__file__,
                wit.__file__,
                spectral.__file__,
            )
        },
        files={
            k: {
                root: batch.fingerprint(file(root, k)) for root in (MAIN, PRICES, UPPER)
            }
            for k in setup["order"]
        },
    )


def admit(name):
    if not __debug__:
        raise RuntimeError("Checks require normal Python assertions")
    kw = batch.history.fixture(name)
    u = run.read(file(UPPER, name))
    source = run.inputs(name)
    assert u["name"] == name and batch.fingerprint(source) == u["source_sha256"]
    assert batch.fingerprint(Path(upper.__file__)) == u["code_sha256"]
    assert run.digest(kw) == u["fixture_sha256"]
    point = run.read(source)["steps"][-1]["candidate"]
    st.coordinates(kw, point)
    for dev, g, c in zip(
        kw["generators"], kw["case"]["gen"], kw["case"]["gencost"], strict=True
    ):
        assert dev.status and dev.cost_coeffs == tuple(c[4:7][::-1]) and c[4] > 0
        assert (dev.p_min_mw, dev.p_max_mw, dev.q_min_mvar, dev.q_max_mvar) == tuple(
            g[[9, 8, 4, 3]]
        )
    assert not any(unit.has_losses for unit in (kw.get("storage") or ()))
    assert not kw.get("coupling_constraints")
    assert not kw["storage"][0].aging_weight < 0
    assert all(g.shedding_cost_per_mwh > 0 for g in kw["loads"])
    for root in (MAIN, PRICES):
        parent = run.read(file(root, "setup"))
        r = run.read(file(root, name))
        assert r["name"] == name and r["setup"] == run.digest(parent)
        assert parent["inputs"][name] == dict(
            archive=u["source_sha256"], fixture=run.digest(kw)
        )
        if root == MAIN:
            assert r["endpoint"] == run.digest(point) and r["audit"]["passed"]
    return kw, u


def proposals(name):
    for label, r in run.read(file(MAIN, name))["arms"].items():
        if "witness" in r:
            yield label, wit.unpack(r["witness"]), False
    for label, s in run.read(file(PRICES, name))["arms"].items():
        if s["best"] is not None:
            r = s["steps"][s["best"]]
            yield "projection_" + label, wit.unpack(r["witness"]), label == "zero"


def score(kw, u, w, zero, leaf):
    now = perf_counter()
    out = verify.verify(kw, w, zero, leaf)
    L = F(out["lower_1e10"], 10**10)
    assert 0 < L <= u
    return dict(
        **out,
        check_s=perf_counter() - now,
        lower=float(L),
        gap_pct=float(100 * (u - L) / L),
        relative=str((u - L) / L),
    )


def one(name):
    kw, data = admit(name)
    now = perf_counter()
    c = upper.verify(kw, np.array(data["center"]), data["inverse_numerators"])
    assert c["exact_upper"] == data["exact_upper"]
    dt = perf_counter() - now
    U = F(c["exact_upper"])
    arms = {}
    for label, w, zero in proposals(name):
        arms[label] = score(kw, U, w, zero, False)
        if name.startswith("case14") and label in ("tangent", "fit_0.0001", "svd"):
            arms[label + "_zero"] = score(kw, U, w, True, False)
            arms[label + "_leaf"] = score(kw, U, w, True, True)
    winner = max(arms, key=lambda k: arms[k]["lower_1e10"])
    return dict(
        audit=dict(passed=True, **c),
        upper_check_s=dt,
        arms=arms,
        best=winner,
        returned=len(arms),
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    run.run(path, settings(), resume, one)
