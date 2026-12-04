"""Compare four thermal-limit representations through DNLP, without solving."""

from itertools import product
from unittest.mock import patch

import cvxpy as cp
import cyipopt
import numpy as np
from cvxpy.reductions.solvers.nlp_solvers.ipopt_nlpif import IPOPT
from cvxpy.reductions.solvers.nlp_solvers.nlp_solver import Oracles
from cvxpy.reductions.solvers.nlp_solving_chain import _build_nlp_chain

from cvxopf._cvxpy_dispatch import sparse_dispatch_policy


def _forbid_solve(*args, **kwargs):
    raise AssertionError("The thermal-limit probe must not enter a solver")


def _probe(flow, ratings, *, batched, reciprocal):
    """Check one arm on shared lifted terminal flows and per-unit ratings."""
    k, horizon = flow[0][0].shape
    constraints, labels = [], []
    groups = (slice(None),) if batched else range(k)
    for rows in groups:
        scale = ratings[:, None] if batched else ratings[rows]
        for end, (p, q) in enumerate(flow):
            p, q = p[rows], q[rows]
            if reciprocal:
                inverse = 1.0 / scale
                p, q = cp.multiply(inverse, p), cp.multiply(inverse, q)
            else:
                p, q = p / scale, q / scale
            constraints.append(cp.square(p) + cp.square(q) <= 1)
            branches = range(k) if batched else (rows,)
            labels.append([(end, e, t) for t in range(horizon) for e in branches])

    problem = cp.Problem(cp.Minimize(0), constraints)
    chain, _ = _build_nlp_chain(problem, cp.IPOPT, {})
    data, inverse = chain.apply(problem)
    native = data["_bounds"].problem.constraints
    oracle = Oracles(data["problem"], verbose=False, use_hessian=False)
    canonical_slacks = oracle.constraints(data["x0"])

    # CVXPY's lower-bounded inequality oracle uses slack >= 0. Map the
    # native rows back to branch/end/time, not to the other arm's raw order.
    physical = {inverse[-2].cons_id_map[c.id]: ids for c, ids in zip(constraints, labels, strict=True)}
    physical_variables = {var.id for end in flow for var in end}
    slacks = np.empty((2, k, horizon))
    auxiliary_ids, defined = set(), []
    offset = 0
    for c in native:
        raw = canonical_slacks[offset:offset + c.size]
        offset += c.size
        if c.id in physical:
            assert isinstance(c, cp.constraints.Inequality)
            for key, slack in zip(physical[c.id], raw, strict=True):
                slacks[key] = slack
        else:
            # A division-only equality must fix a unique auxiliary to a
            # rating, not constrain a physical flow or just have zero residual.
            assert isinstance(c, cp.constraints.Equality)
            leaf, rating = c.args
            assert isinstance(leaf, cp.Variable) and rating.is_constant()
            assert leaf.id not in physical_variables | auxiliary_ids
            auxiliary_ids.add(leaf.id)
            defined.extend(np.ravel(np.broadcast_to(rating.value, c.shape)))
            np.testing.assert_array_equal(raw, np.zeros(c.size))
    assert offset == len(data["cl"])
    assert {v.id for v in data["_bounds"].main_var} == physical_variables | auxiliary_ids
    expected = np.array([
        1 - (p.value / ratings[:, None]) ** 2 - (q.value / ratings[:, None]) ** 2
        for p, q in flow
    ])
    np.testing.assert_allclose(slacks, expected, rtol=0, atol=1e-14)
    if reciprocal:
        assert not defined
    else:
        # CVXPY broadcasts each divisor across periods. Each branch/end
        # uses it once for P and once for Q.
        np.testing.assert_array_equal(sorted(defined), np.repeat(ratings, 4 * horizon))
    n_eq = np.count_nonzero(data["cl"] == data["cu"])
    return len(constraints), len(data["x0"]), n_eq, offset - n_eq


def main():
    # Four distinct rated branches, three periods, unequal signed P/Q on
    # both ends. All ratings exceed the DNLP division initializer's floor.
    ratings = np.array([1.1, 2.2, 3.3, 4.4])
    grid = np.arange(1, 13).reshape(4, 3)
    flow = tuple(
        (
            cp.Variable(grid.shape, value=(-1) ** e * grid / (e + 3)),
            cp.Variable(grid.shape, value=(-1) ** (e + 1) * (grid + 1) / (2 * e + 5)),
        )
        for e in range(2)
    )
    with (
        patch.object(cp.Problem, "solve", _forbid_solve),
        patch.object(IPOPT, "solve_via_data", _forbid_solve),
        patch.object(cyipopt, "Problem", _forbid_solve),
        sparse_dispatch_policy(False),
    ):
        print(f"CVXPY {cp.__version__}; 4 rated branches, 2 ends, 3 periods")
        print("grouping | scaling | inequality objects | native variables | equalities | inequalities")
        for batched, reciprocal in product((False, True), repeat=2):
            counts = _probe(flow, ratings, batched=batched, reciprocal=reciprocal)
            grouping = "batched" if batched else "per branch"
            scaling = "reciprocal" if reciprocal else "division"
            print(grouping, scaling, *counts, sep=" | ")


if __name__ == "__main__":
    main()
