"""Secondary dual proposals. No primal of this search is used as a bound."""

from dataclasses import replace
from time import perf_counter

import numpy as np
import cvxpy as cp
from scipy.linalg import null_space
from ..trust import guard, batch
from . import run, search, witness as wit


def current(kw):
    case, idx = wit.st.reindex_case_to_consecutive(kw["case"])
    assert len(idx) == 14 and idx[7] == 6 and case["bus"][6, 12] > 0
    assert all(
        u.bus != 7
        for field in ("loads", "storage", "nondispatchable", "generators")
        for u in kw[field]
    )
    return wit.st.make_ybus_matpower(case)[[idx[7]]]


def proposal(name, kw, zero):
    m, X, bags = search.lifted(name)
    M = kw["case"]["baseMVA"]
    cs = m.prob.constraints.copy()
    cs.append(m.variables["load_shed_fraction"] == 0)
    if zero:
        y = current(kw)
        # Determine bus 7 from the other buses. Only its neighbours
        # need a joint block; entries outside cliques need not be PSD.
        indexes = np.flatnonzero(y[0] != 0)
        subset = indexes[indexes != 6]
        for x in X:
            cs.extend([y @ x[:, indexes] == 0, x[np.ix_(subset, subset)] >> 0])
    obj = m.expressions["generator_cost"] + m.expressions["storage_cost"]
    return replace(m, prob=cp.Problem(cp.Minimize(obj / M), cs)), X, bags


def evaluate(kw, w, z, cost, zero):
    if not zero:
        return wit.measure(kw, w, z, cost)
    B = null_space(current(kw))
    H = B.conj().T @ wit.matrices(kw, w) @ B
    eig = np.linalg.eigvalsh(H)
    floor = eig[:, 0] - 1e-9
    pieces = wit.support(kw, w)
    corr = np.minimum(0, floor) * (kw["case"]["bus"][:, 11] ** 2).sum()
    lower = sum(pieces.values()) + corr.sum()
    return dict(
        terms=pieces,
        witness=wit.pack(w),
        spectrum=eig,
        correction=corr,
        numerical_lower=lower,
        gap_pct=100 * (cost - lower) / cost,
    )


def attempt(name, kw, point, cost, zero):
    start = perf_counter()
    m, X, bags = proposal(name, kw, zero)
    M = kw["case"]["baseMVA"]
    e = dict(build_s=perf_counter() - start, bags=bags, zero=zero)
    e.update(guard.econ.solve(m))
    if "outcome" in e:
        return dict(evidence=e)
    raw, _ = wit.capture(m)
    w = {k: M * v for k, v in raw.items()}
    vals = np.array([x.value for x in X])
    e.update(
        objective=m.prob.value * M,
        iterations=m.prob.solver_stats.num_iters,
        W_real=vals.real,
        W_imag=vals.imag,
        coordinates={k: x.value for k, x in m.variables.items()},
        clique_eig=[np.linalg.eigvalsh(vals[:, c, :][:, :, c]) for c in bags],
    )
    return dict(evidence=e, **evaluate(kw, w, point, cost, zero))


def analyze(name):
    parent = batch.RESULTS / "certificate_003"
    prev = run.read(parent / f"{name}.json")
    point = run.read(run.inputs(name))["steps"][-1]["candidate"]
    assert run.digest(point) == prev["endpoint"]
    kw = batch.history.fixture(name)
    cost = prev["audit"]["cost"]
    arms = {"conditioned": attempt(name, kw, point, cost, False)}
    if name.startswith("case14"):
        arms["zero"] = attempt(name, kw, point, cost, True)
        for key in ["fit_0.0001", "tangent"]:
            w = wit.unpack(prev["arms"][key]["witness"])
            arms["zero_" + key] = evaluate(kw, w, point, cost, True)
    return dict(
        arms=arms,
        audit=prev["audit"],
        returned=sum("gap_pct" in r for r in arms.values()),
    )


def config():
    setup = run.settings()
    path = batch.RESULTS / "certificate_003"
    assert setup == run.read(path / "setup.json")
    setup["refine"] = batch.fingerprint(run.Path(__file__))
    setup["receipts"] = {
        k: batch.fingerprint(path / f"{k}.json") for k in setup["order"]
    }
    return setup


if __name__ == "__main__":
    path, resume = batch.cli()
    run.run(path, config(), resume, analyze)
