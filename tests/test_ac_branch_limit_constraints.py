"""Stage 3 tests for AC branch thermal operating constraints."""

import cvxpy as cp
import numpy as np
import pandas as pd
import pytest
from cvxpy.reductions.solvers.nlp_solvers.nlp_solver import Oracles
from cvxpy.reductions.solvers.nlp_solving_chain import _build_nlp_chain
from scipy import sparse

from cvxopf._cvxpy_dispatch import sparse_dispatch_policy
from cvxopf.ac_problem import (
    _BranchTerminalFlow,
    _make_branch_limit_constraints,
)
from cvxopf.problem import OPFOptions, build_opf, build_opf_multistep
from cvxopf.testcases import case9


def _options(**kwargs):
    return OPFOptions(enforce_branch_limits=True, **kwargs)


def _flat_load(steps):
    case = case9()
    return (
        pd.DataFrame(np.tile(case["bus"][:, 2], (steps, 1))),
        pd.DataFrame(np.tile(case["bus"][:, 3], (steps, 1))),
    )


class TestBranchLimitValidation:

    @pytest.mark.parametrize("rating", [-1.0, np.nan, np.inf])
    def test_invalid_in_service_rating_rejected(self, rating):
        case = case9()
        case["branch"][0, 5] = rating

        with pytest.raises(
            ValueError,
            match=r"in-service rateA.*row 0",
        ):
            build_opf(case, formulation="ac", options=_options())

    @pytest.mark.parametrize("rating", [-1.0, np.nan, np.inf])
    def test_invalid_out_of_service_rating_is_inert(self, rating):
        case = case9()
        case["branch"][0, 5] = rating
        case["branch"][0, 10] = 0

        build = build_opf(case, formulation="ac", options=_options())

        assert 0 not in build.data["constrained_branch_indices"]

    @pytest.mark.parametrize("sparsity_tol", [1e-12, 0.1, -1.0])
    def test_enforcement_requires_exact_sparsity(self, sparsity_tol):
        with pytest.raises(
            ValueError,
            match=r"requires sparsity_tol == 0",
        ):
            build_opf(
                case9(),
                formulation="ac",
                options=_options(sparsity_tol=sparsity_tol),
            )

    def test_invalid_rating_remains_inert_when_enforcement_disabled(self):
        case = case9()
        case["branch"][0, 5] = np.inf

        build = build_opf(
            case,
            formulation="ac",
            options=OPFOptions(enforce_branch_limits=False),
        )

        assert build.data["branch_rate_a_mva"][0] == np.inf
        assert 0 not in build.data["constrained_branch_indices"]

    @pytest.mark.parametrize(
        ("rating_mva", "base_mva", "normalized"),
        [
            (np.nextafter(0.0, 1.0), 100.0, 0.0),
            (1.0, np.nextafter(0.0, 1.0), np.inf),
        ],
    )
    def test_invalid_normalized_rating_rejected(
        self,
        rating_mva,
        base_mva,
        normalized,
    ):
        flow = _BranchTerminalFlow(
            cp.Variable(1),
            cp.Variable(1),
            cp.Variable(1),
            cp.Variable(1),
        )

        with pytest.raises(
            ValueError,
            match=(
                r"row 0: rateA=.* MVA, baseMVA=.*rating_pu="
                + repr(normalized)
            ),
        ):
            _make_branch_limit_constraints(
                flow,
                np.array([0]),
                np.array([rating_mva]),
                base_mva,
            )

    def test_finite_rating_with_overflowing_reciprocal_names_original_row(self):
        case = case9()
        case["branch"][7, 5] = 1e-308  # finite positive per unit; inverse overflows
        with pytest.raises(ValueError, match=r"reciprocal for row 7: .*inverse_rating_pu=inf"):
            build_opf(case, options=_options())
        build_opf(case, options=OPFOptions(enforce_branch_limits=False))


class TestBranchLimitStructure:

    def test_single_step_adds_two_inequalities_per_constrained_branch(self):
        disabled = build_opf(
            case9(),
            formulation="ac",
            options=OPFOptions(enforce_branch_limits=False),
        )
        enabled = build_opf(
            case9(), formulation="ac", options=_options()
        )
        expected = 2 * len(enabled.data["constrained_branch_indices"])

        assert (
            enabled.prob.size_metrics.num_scalar_leq_constr
            - disabled.prob.size_metrics.num_scalar_leq_constr
            == expected
        )

    def test_multistep_adds_two_inequalities_per_branch_and_step(self):
        df_p, df_q = _flat_load(2)
        disabled = build_opf_multistep(
            case9(),
            df_p,
            df_q,
            T=2,
            formulation="ac",
            options=OPFOptions(enforce_branch_limits=False),
        )
        enabled = build_opf_multistep(
            case9(),
            df_p,
            df_q,
            T=2,
            formulation="ac",
            options=_options(),
        )
        expected = (
            2
            * 2
            * len(enabled.data["constrained_branch_indices"])
        )

        assert (
            enabled.prob.size_metrics.num_scalar_leq_constr
            - disabled.prob.size_metrics.num_scalar_leq_constr
            == expected
        )

    def test_zero_and_inactive_ratings_add_no_constraints(self):
        case = case9()
        case["branch"][:, 5] = 0.0
        case["branch"][0, 5] = 100.0
        case["branch"][0, 10] = 0
        disabled = build_opf(
            case,
            formulation="ac",
            options=OPFOptions(enforce_branch_limits=False),
        )
        enabled = build_opf(case, formulation="ac", options=_options())

        assert enabled.data["constrained_branch_indices"].size == 0
        assert (
            enabled.prob.size_metrics.num_scalar_leq_constr
            == disabled.prob.size_metrics.num_scalar_leq_constr
        )

    def test_very_large_finite_rating_remains_active(self):
        case = case9()
        case["branch"][:, 5] = 0.0
        case["branch"][0, 5] = 1.0e12
        disabled = build_opf(
            case,
            formulation="ac",
            options=OPFOptions(enforce_branch_limits=False),
        )
        enabled = build_opf(case, formulation="ac", options=_options())

        np.testing.assert_array_equal(
            enabled.data["constrained_branch_indices"], [0]
        )
        assert (
            enabled.prob.size_metrics.num_scalar_leq_constr
            - disabled.prob.size_metrics.num_scalar_leq_constr
            == 2
        )

    def test_branch_variables_do_not_enter_objective(self):
        build = build_opf(
            case9(), formulation="ac", options=_options()
        )
        objective_variables = build.prob.objective.variables()

        for name in (
            "branch_p_from_pu",
            "branch_q_from_pu",
            "branch_p_to_pu",
            "branch_q_to_pu",
        ):
            assert all(
                variable is not build.expressions[name]
                for variable in objective_variables
            )

    def test_constraints_reuse_published_lifted_variables(self):
        build = build_opf(
            case9(), formulation="ac", options=_options()
        )
        inequalities = [
            constraint
            for constraint in build.prob.constraints
            if constraint.__class__.__name__ == "Inequality"
        ]
        count = len(build.data["constrained_branch_indices"])

        for name in (
            "branch_p_from_pu",
            "branch_q_from_pu",
            "branch_p_to_pu",
            "branch_q_to_pu",
        ):
            published = build.expressions[name]
            (limit,) = (
                constraint
                for constraint in inequalities
                if any(variable is published for variable in constraint.variables())
            )
            assert limit.shape == (count,)

    def test_normalized_constraints_have_unit_right_hand_side(self):
        p_from = cp.Variable(1)
        q_from = cp.Variable(1)
        p_to = cp.Variable(1)
        q_to = cp.Variable(1)
        flow = _BranchTerminalFlow(p_from, q_from, p_to, q_to)
        constraints = _make_branch_limit_constraints(
            flow,
            np.array([0]),
            np.array([200.0]),
            base_mva=100.0,
        )
        p_from.value = np.array([1.0])
        q_from.value = np.array([0.5])
        p_to.value = np.array([-0.75])
        q_to.value = np.array([0.25])

        assert len(constraints) == 2
        assert constraints[0].expr.value == pytest.approx(
            (1.0 / 2.0) ** 2 + (0.5 / 2.0) ** 2 - 1.0
        )
        assert constraints[1].expr.value == pytest.approx(
            (-0.75 / 2.0) ** 2 + (0.25 / 2.0) ** 2 - 1.0
        )

    @pytest.mark.parametrize("vectorized", [False, True])
    def test_normalization_precedes_squaring_for_extreme_ratings(self, vectorized):
        ratings = np.array([1e-170, 0.0, 2.5, 1e155])
        rows = np.array([0, 2, 3])
        # Nonzero flows at the unrated row should not enter either end's block.
        factor = np.array([[2.0, -0.5], [40.0, 50.0], [-0.3, 0.7], [0.5, 2.0]])
        if not vectorized:
            factor = factor[:, 0]
        rated = ratings[:, None] if vectorized else ratings
        ratios = (factor, np.zeros_like(factor), factor / 4, -factor / 2)
        flow_scale = np.where(rated > 0, rated, 1.0)
        flows = [cp.Variable(factor.shape, value=flow_scale * ratio) for ratio in ratios]
        constraints = _make_branch_limit_constraints(
            _BranchTerminalFlow(*flows), rows, ratings, base_mva=1.0,
        )
        assert len(constraints) == 2
        slacks = []
        for constraint, p, q in zip(constraints, ratios[::2], ratios[1::2], strict=True):
            assert constraint.is_dcp()
            expected = p[rows] ** 2 + q[rows] ** 2 - 1
            np.testing.assert_allclose(constraint.expr.value, expected, atol=1e-14, rtol=0)
            slacks.append(-expected.ravel(order="F"))
        with sparse_dispatch_policy(False):
            problem = cp.Problem(cp.Minimize(0), constraints)
            chain, _ = _build_nlp_chain(problem, cp.IPOPT, {})
            data, _ = chain.apply(problem)
            oracle = Oracles(data["problem"], verbose=False, use_hessian=False)
            np.testing.assert_allclose(
                oracle.constraints(data["x0"]), np.concatenate(slacks), atol=1e-14, rtol=0,
            )

    def test_native_jacobian_and_weighted_hessian_use_branch_end_time_identity(self):
        rows = np.array([0, 2, 3, 5])
        ratings = np.array([125., 0., 95., 335., 0., 175.])
        shape = (len(ratings), 3)
        flows = [cp.Variable(shape, value=np.arange(1., 19.).reshape(shape) * f)
                 for f in (0.11, -0.08, -0.16, 0.18)]
        with sparse_dispatch_policy(False):
            limits = _make_branch_limit_constraints(
                _BranchTerminalFlow(*flows), rows, ratings, base_mva=100.,
            )
            problem = cp.Problem(cp.Minimize(0), limits)
            chain, _ = _build_nlp_chain(problem, cp.IPOPT, {})
            data, inverse = chain.apply(problem)
            oracle = Oracles(data["problem"], verbose=False)

        x0 = data["x0"]
        m = len(data["cl"])
        assert x0.size == sum(v.size for v in flows)
        assert m == 2 * len(rows) * shape[1]
        np.testing.assert_array_equal(data["cl"], np.zeros(m))
        np.testing.assert_array_equal(data["cu"], np.full(m, np.inf))
        direction = np.linspace(-0.4, 0.9, x0.size)
        duals = np.arange(1., m + 1) / m  # unique by branch, end, and period
        slacks, jac_action, hess_action = np.zeros(m), np.zeros(m), np.zeros_like(x0)
        i = 0
        for end in range(2):
            p, q = flows[end * 2:end * 2 + 2]
            # CVXPY's native rows for each end are column-major (branch varies fastest).
            for t in range(shape[1]):
                for row in rows:
                    columns = [inverse[-1].var_offsets[v.id] + row + shape[0] * t for v in (p, q)]
                    weight = (100. / ratings[row]) ** 2
                    slacks[i] = 1 - weight * np.sum(x0[columns] ** 2)
                    jac_action[i] = -2 * weight * (x0[columns] @ direction[columns])
                    hess_action[columns] = -2 * weight * duals[i] * direction[columns]
                    i += 1

        np.testing.assert_allclose(oracle.constraints(x0), slacks, atol=1e-12, rtol=1e-12)
        jac = sparse.coo_matrix((oracle.jacobian(x0), oracle.jacobianstructure()), shape=(m, x0.size))
        np.testing.assert_allclose(jac @ direction, jac_action, atol=1e-12, rtol=1e-12)
        hess_lower = sparse.coo_matrix(
            (oracle.hessian(x0, duals, 0.), oracle.hessianstructure()),
            shape=(x0.size, x0.size),
        )
        hess = hess_lower + hess_lower.T - sparse.diags(hess_lower.diagonal())
        np.testing.assert_allclose(hess @ direction, hess_action, atol=1e-12, rtol=1e-12)
