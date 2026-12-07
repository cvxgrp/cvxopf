"""Check AC linear-map values and storage without running a solver."""

import cvxpy as cp
from cvxpy.atoms.affine.binary_operators import MulExpression
import numpy as np
import pandas as pd
import pytest
from scipy.sparse import issparse

from cvxopf import OPFOptions, build_opf, build_opf_multistep
from cvxopf.testcases import case9


def _relabeled_case():
    case = case9()
    bus_ids = [10, 22, 31, 54, 75, 81, 107, 119, 201]
    for key, columns in (("bus", [0]), ("gen", [0]), ("branch", [0, 1])):
        case[key][:, columns] = np.asarray(bus_ids)[case[key][:, columns].astype(int) - 1]
    # Two online generators at the first bus, one offline at another bus.
    case["gen"][1, 0] = bus_ids[0]
    case["gen"][2, 7] = 0
    return case, bus_ids


def _affine_map(expr, var):
    """Find the constant multiplying this variable in a balance expression."""
    if (isinstance(expr, MulExpression) and expr.args[0].is_constant()
            and expr.args[1] is var):
        return expr.args[0]
    for arg in expr.args:
        if (operand := _affine_map(arg, var)) is not None:
            return operand
    return None


@pytest.mark.parametrize("assembly", ["single", "stepwise", "vectorized"])
@pytest.mark.parametrize("sparse_pq", [True, False])
def test_ac_maps_match_direct_bus_accumulation(assembly, sparse_pq):
    case, bus_ids = _relabeled_case()
    options = OPFOptions(sparse_pq=sparse_pq)
    time = 1 if assembly == "single" else 3
    pd_mw = case["bus"][:, 2, None] * np.arange(1, time + 1)
    qd_mvar = case["bus"][:, 3, None] / np.arange(1, time + 1)
    if assembly == "single":
        build = build_opf(case, options=options)
    else:
        build = build_opf_multistep(
            case, pd.DataFrame(pd_mw.T, columns=bus_ids),
            pd.DataFrame(qd_mvar.T, columns=bus_ids), T=time, options=options,
            temporal_assembly=assembly,
        )
    gen_bus = {bus_id: i for i, bus_id in enumerate(bus_ids)}
    ng = len(case["gen"])
    nb = len(bus_ids)
    rows, cols = build.data["rows"], build.data["cols"]
    expected_cg = np.zeros((nb, ng))
    for k, gen in enumerate(case["gen"]):
        if gen[7]:
            expected_cg[gen_bus[int(gen[0])], k] = 1
    expected_rp = np.zeros((nb, len(rows)))
    expected_rp[rows, np.arange(len(rows))] = 1
    for key, expected in (("Cg", expected_cg), ("Rp", expected_rp)):
        assert isinstance(build.data[key], np.ndarray)
        np.testing.assert_array_equal(build.data[key], expected)
    assert build.automatic_sparse_dispatch is False
    assert {"_Rp_sparse", "_Cg_sparse"}.isdisjoint(build.data)

    rp_operands, cg_operands = [], []
    for k, (net, pq, gen, load) in enumerate(
        (("p", "P", "Pg", pd_mw), ("q", "Q", "Qg", qd_mvar)), start=1,
    ):
        pq_key = pq + "_vec" if sparse_pq else pq
        for t in range(time if assembly == "stepwise" else 1):
            if assembly == "stepwise":
                p, entries, g = (build.variables[key][t] for key in (net, pq_key, gen))
            else:
                p, entries, g = (build.variables[key] for key in (net, pq_key, gen))
            horizon = time if assembly == "vectorized" else 1
            flows = np.arange(1, len(rows) * horizon + 1).reshape(-1, horizon) / (10 * k)
            generation = np.arange(1, ng * horizon + 1).reshape(-1, horizon) * (k + t)
            expected_sum = np.zeros((nb, horizon))
            np.add.at(expected_sum, rows, flows)
            expected_gen = np.zeros((nb, horizon))
            for i, gen_row in enumerate(case["gen"]):
                if gen_row[7]:
                    expected_gen[gen_bus[int(gen_row[0])]] += generation[i]
            # Even a nonzero value assigned to the offline generator must
            # contribute nothing to the balance (independent of its bounds).
            expected_balance = expected_gen - load[:, t:t + horizon] / case["baseMVA"]
            if sparse_pq:
                entries.value = flows.reshape(entries.shape)
            else:
                dense = np.zeros((nb, nb, horizon))
                dense[rows, cols, :] = flows
                entries.value = dense.reshape(entries.shape)
            g.value = generation.reshape(g.shape)
            row_sum, balance = [
                c.args[1] for c in build.prob.constraints
                if isinstance(c, cp.constraints.Equality) and c.args[0] is p
            ]
            assert row_sum.is_dcp()
            assert balance.is_dcp()
            if sparse_pq:
                rp_operands.append(_affine_map(row_sum, entries))
            cg_operands.append(_affine_map(balance, g))
            np.testing.assert_allclose(row_sum.value, expected_sum.reshape(p.shape))
            np.testing.assert_allclose(balance.value, expected_balance.reshape(p.shape))
    for operands in ([rp_operands, cg_operands] if sparse_pq else [cg_operands]):
        first = operands[0]
        assert isinstance(first, cp.Constant) and issparse(first.value)
        assert all(operand is first for operand in operands)


@pytest.mark.parametrize("formulation", ["socp", "lossy_dc", "singlenode_dc"])
def test_non_ac_generator_map_stays_dense(formulation):
    build = build_opf(case9(), formulation=formulation)
    assert isinstance(build.data["Cg"], np.ndarray)
    assert {"_Rp_sparse", "_Cg_sparse"}.isdisjoint(build.data)
    pg = build.variables["Pg"]
    maps = [operand for c in build.prob.constraints
            if (operand := _affine_map(c, pg)) is not None]
    assert maps
    assert all(isinstance(operand.value, np.ndarray) for operand in maps)
