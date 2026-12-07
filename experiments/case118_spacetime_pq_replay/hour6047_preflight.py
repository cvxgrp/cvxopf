"""Compare the frozen hour-6047 control and the maps-plus-limits overlay without solving."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import prepare_historical as prep


PRODUCTION = "ca3167768"
PRODUCTION_AC = "src/cvxopf/ac_problem.py"


def forbid_solver(*args, **kwargs):
    raise AssertionError("hour-6047 preflight must never enter an optimizer")


def historic_build(output):
    """Use the historical worker to reconstruct the input and causal start."""
    from cvxopf import ac_problem
    from experiments.case118_annual_hierarchy import run_s4b
    from experiments.case118_vectorization_replay import worker

    original = ac_problem._make_branch_limit_constraints
    captures = []

    def record(flow, rows, ratings, base):
        limits = original(flow, rows, ratings, base)
        captures.append((limits, flow, rows, ratings, base))
        return limits

    request = prep.read(prep.PRIMARY / "request.json")
    run_s4b.S4_OUTER_ARCHIVE_PATH = prep.ROOT / run_s4b.S4_OUTER_ARCHIVE_PATH.relative_to(prep.SOURCE)
    with patch.object(ac_problem, "_make_branch_limit_constraints", record):
        prepared = worker.prepare(output, worker.load_s4_fixture(), run_s4b._outer(), request)
    constraints = {c.id for c in prepared.build.prob.constraints}
    (thermal,) = [a for a in captures if a[0] and {c.id for c in a[0]} <= constraints]
    return prepared.build, thermal


def source_overlay(build, thermal):
    """Reuse the historical graph except for four map products and thermal limits."""
    import cvxpy as cp
    from cvxpy.atoms.affine.binary_operators import MulExpression
    import numpy as np
    from scipy.sparse import csr_matrix
    from cvxopf import ac_problem

    source = subprocess.check_output(
        ["git", "show", f"{PRODUCTION}:{PRODUCTION_AC}"], cwd=prep.ROOT, text=True,
    )
    (helper,) = (
        node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)
        and node.name == "_make_branch_limit_constraints"
    )
    # Execute only the reviewed function, in the frozen module's namespace.
    namespace = dict(vars(ac_problem))
    exec(compile(ast.Module(body=[helper], type_ignores=[]), PRODUCTION_AC, "exec"), namespace)
    control_limits, flow, rows, ratings, base = thermal
    combined = namespace[helper.name](flow, rows, ratings, base)
    horizon = build.data["T"]
    assert horizon == 3
    stock_labels = {}
    for i, row in enumerate(rows):
        for end in range(2):
            constraint = control_limits[2 * i + end]
            assert constraint.shape == (horizon,)
            stock_labels[constraint.id] = [("thermal", int(row), end, t) for t in range(horizon)]
    candidate_labels = {}
    assert len(combined) == 2
    for end, constraint in enumerate(combined):
        assert constraint.shape == (len(rows), horizon)
        candidate_labels[constraint.id] = [
            ("thermal", int(row), end, t) for t in range(horizon) for row in rows
        ]

    # The same private sparse constant is shared across P/Q. Retain the
    # dense arrays in public metadata, as in the reviewed production maps.
    maps = {key: cp.Constant(csr_matrix(build.data[key])) for key in ("Rp", "Cg")}
    channels = {
        "P_vec": "Rp", "Q_vec": "Rp", "Pg": "Cg", "Qg": "Cg",
    }
    variables = {build.variables[name].id: (name, key) for name, key in channels.items()}
    hits = []

    def substitute(expr):
        if isinstance(expr, MulExpression) and getattr(expr.args[1], "id", None) in variables:
            left, right = expr.args
            name, key = variables[right.id]
            if isinstance(left, cp.Constant) and np.array_equal(left.value, build.data[key]):
                hits.append(name)
                return maps[key] @ right
        args = [substitute(arg) for arg in expr.args]
        return expr.copy(args) if any(a is not b for a, b in zip(args, expr.args, strict=True)) else expr

    candidate = []
    for original in build.prob.constraints:
        if original.id in stock_labels:
            if original is control_limits[0]:
                candidate.extend(combined)
            continue
        # Only the p and q equalities can consume these AC maps. All
        # unrelated source constraints are shared with the frozen control.
        left, _ = original.args
        item = substitute(original) if left is build.variables["p"] or left is build.variables["q"] else original
        label = [("physical", original.id, i) for i in range(original.size)]
        stock_labels[original.id] = candidate_labels[item.id] = label
        candidate.append(item)
    assert sorted(hits) == sorted(channels), hits
    return cp.Problem(build.prob.objective, candidate), stock_labels, candidate_labels


def canonical(problem, labels, thermal_ratings):
    """Assign row/column identities using reductions and their source constraint IDs."""
    import cvxpy as cp
    from cvxpy.reductions.cvx_attr2constr import CvxAttr2Constr
    from cvxpy.reductions.dnlp2smooth.dnlp2smooth import Dnlp2Smooth
    from cvxpy.reductions.solvers.nlp_solvers.ipopt_nlpif import IPOPT
    from cvxpy.reductions.solvers.nlp_solvers.nlp_solver import Oracles
    import numpy as np

    solver = IPOPT()
    attrs, inv_attrs = CvxAttr2Constr(reduce_bounds=not solver.BOUNDED_VARIABLES).apply(problem)
    cons_map = inv_attrs[2] if inv_attrs else {}
    public_vars = {v.id: ("model", v.name(), v.shape) for v in attrs.variables()}
    roots = {cons_map.get(k, k): v for k, v in labels.items()}
    assert set(roots) == {c.id for c in attrs.constraints}, "Unexpected attribute constraint"
    reduced, inv_smooth = Dnlp2Smooth().apply(attrs)
    data, _ = solver.apply(reduced)
    root_labels = {inv_smooth.cons_id_map[k]: v for k, v in roots.items()}

    # Smooth reduction emits the objective auxiliaries first and then each
    # source constraint's new auxiliaries immediately before its mapped row.
    # Reattach generated rows/variables to that source, not to shifted
    # positions in the candidate's global vector.
    offset = 0
    pending = []
    row_keys = []
    variable_keys = dict(public_vars)
    removed = []
    for c in reduced.constraints:
        span = list(range(offset, offset + c.size))
        offset += c.size
        if c.id not in root_labels:
            pending.append((c, span))
            continue
        if not row_keys:
            for i, (aux, locations) in enumerate(pending):
                for var in aux.variables():
                    if var.id not in variable_keys:
                        variable_keys[var.id] = ("objective-aux", i, var.shape)
                row_keys.extend(("objective-aux", i, j) for j in range(len(locations)))
            pending = []
        group = root_labels[c.id]
        assert len(group) == c.size
        for i, (aux, locations) in enumerate(pending):
            if group[0][0] == "thermal":
                _, branch, end, _ = group[0]
                assert isinstance(aux, cp.constraints.Equality)
                v, constant = aux.args
                rating = thermal_ratings[branch]
                assert isinstance(v, cp.Variable) and constant.is_constant()
                assert v.id not in variable_keys and v.id in {v.id for v in c.variables()}
                np.testing.assert_array_equal(constant.value, np.full(v.shape, rating))
                np.testing.assert_array_equal(v.value, np.full(v.shape, rating))
                variable_keys[v.id] = ("rating", branch, end, i)
                removed.append((v.id, locations, branch, end, rating))
                row_keys.extend(("rating", branch, end, i, j) for j in range(len(locations)))
            else:
                for k, var in enumerate(aux.variables()):
                    if var.id not in variable_keys:
                        variable_keys[var.id] = ("aux", group[0], i, k, var.shape)
                row_keys.extend(("aux", group[0], i, j) for j in range(len(locations)))
        row_keys.extend(group)
        pending = []
    assert not pending and len(row_keys) == len(data["cl"])
    assert set(variable_keys) == {v.id for v in data["_bounds"].main_var}
    column_keys, spans = [], {}
    for v in data["_bounds"].main_var:
        spans[v.id] = list(range(len(column_keys), len(column_keys) + v.size))
        column_keys.extend((variable_keys[v.id], i) for i in range(v.size))
    receipt = [
        dict(columns=spans[v], equality_rows=locations, branch=branch, end=("from", "to")[end],
             rating_pu=rating)
        for v, locations, branch, end, rating in removed
    ]
    return data, Oracles(data["problem"], verbose=False, use_hessian=True), row_keys, column_keys, receipt


def compare(control, candidate, start, reference):
    """Eliminate fixed ratings on the stock side and compare at the matched x0."""
    import numpy as np
    from scipy import sparse

    a, stock, a_rows, a_cols, ratings = control
    b, combined, b_rows, b_cols, extra = candidate
    assert ratings and not extra
    np.testing.assert_array_equal(a["x0"], start["complete_x0"])
    for key in ("lb", "ub", "cl", "cu"):
        np.testing.assert_array_equal(a[key], np.load(reference / f"{key}.npy"))
    dropped_rows = {i for r in ratings for i in r["equality_rows"]}
    dropped_cols = {i for r in ratings for i in r["columns"]}
    assert len(dropped_cols) == len(dropped_rows) == sum(len(r["columns"]) for r in ratings)
    stock_row = {key: i for i, key in enumerate(a_rows) if i not in dropped_rows}
    stock_col = {key: i for i, key in enumerate(a_cols) if i not in dropped_cols}
    assert len(stock_row) == len(b_rows) == len(set(b_rows)) == len(a_rows) - len(dropped_rows)
    assert len(stock_col) == len(b_cols) == len(set(b_cols)) == len(a_cols) - len(dropped_cols)
    row = np.array([stock_row[key] for key in b_rows])
    col = np.array([stock_col[key] for key in b_cols])
    for key in ("x0", "lb", "ub"):
        np.testing.assert_array_equal(a[key][col], b[key], err_msg=key)
    for key in ("cl", "cu"):
        np.testing.assert_array_equal(a[key][row], b[key], err_msg=key)
    for r in ratings:
        columns, rows = r["columns"], r["equality_rows"]
        np.testing.assert_array_equal(a["x0"][columns], np.full(len(columns), r["rating_pu"]))
        assert np.all(a["lb"][columns] <= r["rating_pu"]) and np.all(r["rating_pu"] <= a["ub"][columns])
        np.testing.assert_array_equal(a["cl"][rows], 0.)
        np.testing.assert_array_equal(a["cu"][rows], 0.)
    x, y = a["x0"], b["x0"]
    differences = {}

    def same(name, left, right):
        np.testing.assert_allclose(left, right, rtol=1e-12, atol=1e-12, err_msg=name)
        differences[name] = float(np.max(np.abs(left - right), initial=0.))

    def matrix(indices, values, shape):
        return sparse.coo_matrix((values, indices), shape=shape).tocsr()

    same("objective", stock.objective(x), combined.objective(y))
    same("gradient", stock.gradient(x)[col], combined.gradient(y))
    avals, bvals = stock.constraints(x), combined.constraints(y)
    np.testing.assert_array_equal(avals[sorted(dropped_rows)], 0.)
    same("constraints", avals[row], bvals)
    jac_a = matrix(stock.jacobianstructure(), stock.jacobian(x), (len(a_rows), len(a_cols)))
    jac_b = matrix(combined.jacobianstructure(), combined.jacobian(y), (len(b_rows), len(b_cols)))
    same("jacobian", (jac_a[row, :][:, col] - jac_b).data, 0.)

    def hessian(oracle, point, duals):
        shape = (len(point), len(point))
        lower = matrix(oracle.hessianstructure(), oracle.hessian(point, duals, 1.0), shape)
        return lower + lower.T - sparse.diags(lower.diagonal())

    rng = np.random.default_rng(6047)
    for name, dual in (("objective_only", np.zeros(len(row))), ("ones", np.ones(len(row))),
                       ("seeded", rng.standard_normal(len(row)))):
        original_dual = np.zeros(len(a_rows))
        original_dual[row] = dual
        ha, hb = hessian(stock, x, original_dual), hessian(combined, y, dual)
        same("hessian_" + name, (ha[col, :][:, col] - hb).data, 0.)
    return dict(native_optimization_run=False, production=PRODUCTION,
                control_dimensions=dict(n=len(a_cols), m=len(a_rows)),
                candidate_dimensions=dict(n=len(b_cols), m=len(b_rows)),
                stored_jacobian_entries=[jac_a.nnz, jac_b.nnz],
                removed_rating_coordinates=len(dropped_cols), removed_fixing_equalities=len(dropped_rows),
                max_abs_differences=differences, rating_definitions=ratings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.parent != prep.BASE:
        raise ValueError("Use a fresh preflight directory directly under the historical results root")
    try:
        output.mkdir(exist_ok=False)
    except FileExistsError:
        parser.error(f"Preflight output already exists: {output}")
    # The authoritative harness checks the binding, source, libraries,
    # packages, threads, options, native start, and bounds in a fresh process.
    binding = prep.BASE / "solve-binding.json"
    subprocess.run(
        [sys.executable, "-B", str(prep.EXPERIMENT / "dense_route_control.py"),
         "--arm", "b", "--binding", str(binding), "--output", str(output / "control"), "--dry-run"],
        check=True,
    )
    control = prep.read(output / "control" / "summary.json")
    assert control == dict(dry_run=True, native_entry_verified=True, native_optimization_run=False)
    sys.path[:0] = [str(prep.SOURCE / "src"), str(prep.SOURCE)]
    import cvxpy as cp
    import cyipopt
    from cvxpy.reductions.solvers.nlp_solvers.ipopt_nlpif import IPOPT
    from experiments.case118_annual_hierarchy.streaming_schema import atomic_immutable_json

    cp.settings.SPARSE_DENSITY_THRESHOLD = 0.
    with (
        patch.object(cp.Problem, "solve", forbid_solver),
        patch.object(IPOPT, "solve_via_data", forbid_solver),
        patch.object(cyipopt, "Problem", forbid_solver),
    ):
        build, thermal = historic_build(output)
        overlay, stock_labels, candidate_labels = source_overlay(build, thermal)
        _, _, rows, ratings, base = thermal
        selected = {int(row): float(ratings[row]) / base for row in rows}
        stock = canonical(build.prob, stock_labels, selected)
        candidate = canonical(overlay, candidate_labels, selected)
        archive = prep.BASE / prep.read(binding)["preparations"]["b"]
        start = prep.read(output / "control" / "start.json")
        result = compare(stock, candidate, start, archive)
    result.update(binding_sha256=prep.digest(binding), preflight_sha256=prep.digest(Path(__file__)))
    atomic_immutable_json(output / "comparison.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "rating_definitions"}, indent=2))


if __name__ == "__main__":
    main()
