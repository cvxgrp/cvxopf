"""Build and verify two isolated hour-6047 overlays. No numerical solves."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import hour6047_preflight as replay


prep = replay.prep
MAPS_REVISION = "511ad8df629d3ff69ff8a1aeff24b082c9f9059d"
THERMAL_REVISION = "ca3167768e06053d0cc88c545e7a7476b9c62c46"


def build_arms(build, thermal):
    """Split the reviewed combined overlay without recreating either change."""
    import cvxpy as cp

    combined, stock_labels, combined_labels = replay.source_overlay(build, thermal)

    def nonthermal(problem, labels):
        constraints = [c for c in problem.constraints if labels[c.id][0][0] != "thermal"]
        keyed = {tuple(labels[c.id]): c for c in constraints}
        if len(keyed) != len(constraints):
            raise ValueError("Nonthermal source constraint identity is not unique")
        return keyed

    original = build.prob
    stock_rows = nonthermal(original, stock_labels)
    combined_rows = nonthermal(combined, combined_labels)
    if stock_rows.keys() != combined_rows.keys():
        raise ValueError("The reviewed overlay changed the nonthermal constraint inventory")
    changed = {key for key in stock_rows if stock_rows[key] is not combined_rows[key]}
    balances = {
        key for key, row in stock_rows.items()
        if any(row.args[0] is build.variables[name] for name in ("p", "q"))
    }
    # P and Q each have one network definition (Rp) and one device balance (Cg).
    if len(balances) != 4 or changed != balances:
        raise ValueError("The map substitutions must be confined to the four P/Q constraints")

    def select(template, template_labels, other_nonthermal):
        constraints, labels = [], {}
        for c in template.constraints:
            group = template_labels[c.id]
            row = c if group[0][0] == "thermal" else other_nonthermal[tuple(group)]
            constraints.append(row)
            labels[row.id] = group
        return cp.Problem(original.objective, constraints), labels

    return {
        "control": (original, stock_labels),
        "maps-only": select(original, stock_labels, combined_rows),
        "limits-only": select(combined, combined_labels, stock_rows),
    }


def compare_maps(control, candidate):
    """Compare both original layouts in full, including the rating variables."""
    import numpy as np
    from scipy.sparse import coo_matrix

    a, stock, a_rows, a_cols, stock_definitions = control
    b, maps, b_rows, b_cols, map_definitions = candidate
    if a_rows != b_rows or a_cols != b_cols:
        raise ValueError("Maps-only changed native row or variable order")
    if not stock_definitions or stock_definitions != map_definitions:
        raise ValueError("Maps-only did not preserve every fixed-rating auxiliary")
    for key in ("x0", "lb", "ub", "cl", "cu"):
        np.testing.assert_array_equal(a[key], b[key], err_msg=key)
    x = a["x0"]
    differences = {}

    def same(name, left, right):
        np.testing.assert_allclose(left, right, rtol=1e-12, atol=1e-12, err_msg=name)
        differences[name] = float(np.max(np.abs(left - right), initial=0.))

    def matrix(indices, values, shape):
        return coo_matrix((values, indices), shape=shape).tocsr()

    same("objective", stock.objective(x), maps.objective(x))
    same("gradient", stock.gradient(x), maps.gradient(x))
    same("constraints", stock.constraints(x), maps.constraints(x))
    shape = (len(a_rows), len(a_cols))
    jac_a = matrix(stock.jacobianstructure(), stock.jacobian(x), shape)
    jac_b = matrix(maps.jacobianstructure(), maps.jacobian(x), shape)
    same("jacobian", (jac_a - jac_b).data, 0.)

    rng = np.random.default_rng(6047)
    for name, dual in (("objective_only", np.zeros(shape[0])), ("ones", np.ones(shape[0])),
                       ("seeded", rng.standard_normal(shape[0]))):
        square = (shape[1], shape[1])
        ha = matrix(stock.hessianstructure(), stock.hessian(x, dual, 1.), square)
        hb = matrix(maps.hessianstructure(), maps.hessian(x, dual, 1.), square)
        # Oracles return the lower triangle. Compare that directly in the common order.
        same("hessian_" + name, (ha - hb).data, 0.)
    return dict(native_optimization_run=False, production=MAPS_REVISION,
                control_dimensions=dict(n=shape[1], m=shape[0]),
                candidate_dimensions=dict(n=shape[1], m=shape[0]),
                stored_jacobian_entries=[jac_a.nnz, jac_b.nnz],
                removed_rating_coordinates=0, removed_fixing_equalities=0,
                max_abs_differences=differences, rating_definitions=map_definitions)


def verify_arms(build, thermal, start, archive):
    import numpy as np

    arms = build_arms(build, thermal)
    _, _, rows, ratings, base = thermal
    selected = {int(row): float(ratings[row]) / base for row in rows}
    stock = replay.canonical(*arms["control"], selected)
    np.testing.assert_array_equal(stock[0]["x0"], np.load(archive / "x0.npy"))
    maps = compare_maps(stock, replay.canonical(*arms["maps-only"], selected))
    limits = replay.compare(stock, replay.canonical(*arms["limits-only"], selected), start, archive)
    limits["production"] = THERMAL_REVISION
    return {"maps-only": maps, "limits-only": limits}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.parent != prep.BASE or not output.name.startswith("isolated-preflight-"):
        parser.error("Use a fresh isolated-preflight-* directory under the historical results root")
    if not __debug__:
        parser.error("Assertions must remain enabled for the comparison")
    try:
        output.mkdir(exist_ok=False)
    except FileExistsError:
        parser.error(f"Preflight output already exists: {output}")
    binding = prep.BASE / "solve-binding.json"
    subprocess.run(
        [sys.executable, "-B", str(prep.EXPERIMENT / "dense_route_control.py"),
         "--arm", "b", "--binding", str(binding), "--output", str(output / "control"), "--dry-run"],
        check=True,
    )
    control = prep.read(output / "control" / "summary.json")
    if control != dict(dry_run=True, native_entry_verified=True, native_optimization_run=False):
        raise ValueError("Historical native-start and bounds verification did not complete")

    sys.path[:0] = [str(prep.SOURCE / "src"), str(prep.SOURCE)]
    import cvxpy as cp
    from cvxpy.reductions.solvers.nlp_solvers.ipopt_nlpif import IPOPT
    import cyipopt
    from experiments.case118_annual_hierarchy.streaming_schema import atomic_immutable_json

    cp.settings.SPARSE_DENSITY_THRESHOLD = 0.
    with (
        patch.object(cp.Problem, "solve", replay.forbid_solver),
        patch.object(IPOPT, "solve_via_data", replay.forbid_solver),
        patch.object(cyipopt, "Problem", replay.forbid_solver),
    ):
        build, thermal = replay.historic_build(output)
        archive = prep.BASE / prep.read(binding)["preparations"]["b"]
        start = prep.read(output / "control" / "start.json")
        arms = verify_arms(build, thermal, start, archive)
    result = dict(
        native_optimization_run=False, historical_binding_sha256=prep.digest(binding),
        dense_control_start_sha256=prep.digest(output / "control" / "start.json"),
        source_sha256={p.name: prep.digest(p) for p in (Path(__file__), Path(replay.__file__))},
        arms=arms,
    )
    atomic_immutable_json(output / "comparison.json", result)
    print(json.dumps({arm: {k: v for k, v in evidence.items() if k != "rating_definitions"}
                      for arm, evidence in arms.items()}, indent=2))


if __name__ == "__main__":
    main()
