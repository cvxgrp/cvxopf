"""Replay just the final subproblem, and search for improved SDP prices."""

from dataclasses import replace
from time import perf_counter

import cvxpy as cp
import numpy as np
from ..trust import guard, reuse, batch
from . import witness


def replay(kw, build, previous):
    v, expected = previous[-2]["candidate"], previous[-1]
    price = guard.econ.prices(kw, v)
    np.testing.assert_array_equal(price, expected["price"])
    assert expected["radius"] == guard.TOP and expected["outcome"] == "passed"
    factor = guard.physical.rectangular(guard.physical.incidence(kw["case"]))
    model, x, y = guard.sparse_loss.tangent(build, kw, v, price, guard.TOP, factor)
    s = guard.econ.solve(model)
    if "outcome" in s:
        return None, s
    s = guard.econ.finish(model, build, kw, v, x, y, s)
    if s["outcome"] != "passed":
        return None, s
    diff = {
        k: np.max(abs(np.asarray(a) - expected["candidate"][k]))
        for k, a in s["candidate"].items()
    }
    s["replay_abs"] = diff
    s["cost_difference"] = s["audit"]["cost"] - expected["audit"]["cost"]
    if max(diff.values()) > 1e-6 or abs(s["cost_difference"]) > 1e-5:
        s["outcome"] = "point_changed"
        return None, s
    w, s["constraint_duals"] = witness.capture(model)
    return w, s


def cliques(n, pairs):
    """Greedy elimination plus fill, sufficient for PSD completion."""
    graph = {i: set() for i in range(n)}
    for i, j in pairs:
        graph[i].add(int(j))
        graph[j].add(int(i))
    blocks = []
    while graph:
        i = min(graph, key=lambda j: (len(graph[j]), j))
        neighbors = graph.pop(i)
        block = {i} | neighbors
        if not any(block <= c for c in blocks):
            blocks.append(block)
        for j in neighbors:
            graph[j].remove(i)
            graph[j].update(neighbors - {j})
    return [sorted(c) for c in blocks]


def lifted(name):
    kw = reuse.fixture(name, "fresh")
    b = batch.build_opf_multistep(**kw)
    T, n = b.data["T"], b.data["nb"]
    pairs = b.data["voltage_product_pairs"]
    i, j = pairs.T
    w, r, s = [b.variables[k] for k in ("w", "W_re", "W_im")]
    cs = b.prob.constraints.copy()
    edge = cs.pop(2)
    assert isinstance(edge, cp.SOC) and edge.cone_sizes() == [4] * (len(i) * T)
    Ws = [cp.Variable((n, n), hermitian=True) for _ in range(T)]
    bags = cliques(n, pairs)
    for t, X in enumerate(Ws):
        cs.extend(
            [
                cp.real(cp.diag(X)) == w[:, t],
                cp.real(X[i, j]) == r[:, t],
                cp.imag(X[i, j]) == s[:, t],
            ]
        )
        cs.extend(X[np.ix_(c, c)] >> 0 for c in bags)
    return replace(b, prob=cp.Problem(b.prob.objective, cs)), Ws, bags


def sdp(name):
    start = perf_counter()
    m, X, bags = lifted(name)
    s = dict(build_s=perf_counter() - start, bags=bags)
    s.update(guard.econ.solve(m))
    if "outcome" in s:
        return None, s
    w, duals = witness.capture(m)
    s["constraint_duals"] = [
        dict(real=d.real, imag=d.imag)
        if isinstance(d, np.ndarray) and np.iscomplexobj(d)
        else d
        for d in duals
    ]
    values = np.array([x.value for x in X])
    e = [np.linalg.eigvalsh(values[:, c, :][:, :, c]) for c in bags]
    s.update(
        outcome="returned",
        iterations=m.prob.solver_stats.num_iters,
        objective=m.prob.value,
        coordinates={k: x.value for k, x in m.variables.items()},
        W_real=values.real,
        W_imag=values.imag,
        clique_spectra=e,
        smallest=min(a.min() for a in e),
        second=max(a[:, -2].max() for a in e),
        violation=max(float(np.max(c.violation())) for c in m.prob.constraints),
    )
    return w, s
