"""Common Case9 dispatch, rank-one projection, and AC checks for the local screen."""

from dataclasses import replace
from time import perf_counter

import cvxpy as cp
import numpy as np

from cvxopf import build_opf_multistep, extract_results, recover_socp_voltage
from experiments.numerical_preparation.fixture import POLICIES, case9_kwargs
from tests.socp_matched import digest, json_value

SCALE = 10_000
GAP = 1e-7
OPTIONS = dict(
    solver="CLARABEL",
    enforce_dpp=True,
    static_regularization_constant=1e-10,
    tol_gap_abs=1e-10,
    tol_gap_rel=1e-10,
    tol_feas=1e-10,
)
USABLE = (cp.OPTIMAL, cp.OPTIMAL_INACCURATE)


def fixture(case):
    kw = case9_kwargs(3, "socp")
    kw["options"] = replace(
        kw["options"], numerical_preparation=POLICIES["combined_ac"]
    )
    if case == "stress":
        for name in ("df_load_p", "df_load_q"):
            kw[name].iloc[0] *= 0.30
            kw[name].iloc[1] *= 1.30 / 1.10
        kw["df_nd"].iloc[0] = [25.0, 15.0]
    elif case != "base":
        raise ValueError(case)
    return kw


def products(v):
    return v[:, :, None] * v[:, None, :].conj()


def project(h):
    """Nearest PSD matrix of rank at most one per hour in Frobenius norm."""
    d, q = np.linalg.eigh(h)
    return products(q[:, :, -1] * np.sqrt(np.maximum(0, d[:, -1]))[:, None])


class Oracle:
    project = staticmethod(project)

    def __init__(self, case, limit=1000):
        kw = fixture(case)
        self.limit = limit
        self.calls = 0
        self.trace = []
        self.best = None
        self.passed = False
        self.graphs = {}
        self.build = b = build_opf_multistep(**kw)
        b.solve()
        if b.prob.status not in USABLE:
            raise RuntimeError(f"seed: {b.prob.status}")
        seed = recover_socp_voltage(b)
        v = seed["candidate"]
        if v is None:
            raise RuntimeError(seed["reason"])
        self.start = products(v["Vm"] * np.exp(1j * np.deg2rad(v["Va_deg"])))
        self.seed = dict(
            input_sha256=digest(kw),
            status=b.prob.status,
            cost=b.prob.value,
            ac_feasible=seed["ac_feasible"],
            native_seconds=b.prob.solver_stats.solve_time,
            start_sha256=digest([self.start.real, self.start.imag]),
        )
        self.i, self.j = b.data["voltage_product_pairs"].T
        self.h = np.arange(b.data["nb"])
        self.x = cp.vstack([b.variables[k] for k in ("w", "W_re", "W_im")])
        self.target = cp.Parameter(self.x.shape)
        self.economic = b.prob.objective.expr
        # Off-diagonal products represent both a complex number and its conjugate.
        weights = np.sqrt(np.r_[np.ones(len(self.h)), np.full(2 * len(self.i), 2.0)])
        self.distance2 = cp.sum_squares(
            cp.multiply(weights[:, None], self.x - self.target)
        )

    def pack(self, z):
        return np.hstack(
            [
                z[:, self.h, self.h].real,
                z[:, self.i, self.j].real,
                z[:, self.i, self.j].imag,
            ]
        ).T

    def prox(self, z, rho):
        if self.calls >= self.limit or len(self.trace) != self.calls or self.passed:
            raise RuntimeError(
                "Exceeded budget, missing record, or continued past success"
            )
        if (
            not (0 < rho < np.inf)
            or z.shape != self.start.shape
            or not np.allclose(z, z.conj().swapaxes(-1, -2), atol=1e-12, rtol=0)
        ):
            raise ValueError("Invalid penalty or non-Hermitian target")
        self.calls += 1
        begin = perf_counter()
        if rho not in self.graphs:
            # This is a new parameterized proximal problem, not the original OPF.
            # The prepared OPF solve itself does not support DPP reuse.
            self.graphs[rho] = cp.Problem(
                cp.Minimize(self.economic / (SCALE * rho) + 0.5 * self.distance2),
                self.build.prob.constraints,
            )
        self.problem = problem = self.graphs[rho]
        self.target.value = self.pack(z)
        problem.solve(**OPTIONS)
        if problem.status not in USABLE:
            raise RuntimeError(f"proximal solve {self.calls}: {problem.status}")
        self.cost = float(self.economic.value)
        w = z.copy()
        diag, re, im = np.split(
            self.x.value.T, [len(self.h), len(self.h) + len(self.i)], axis=1
        )
        w[:, self.h, self.h] = diag
        w[:, self.i, self.j] = re + 1j * im
        w[:, self.j, self.i] = re - 1j * im
        if not np.isfinite(w).all() or not np.isfinite(self.cost):
            raise ValueError("Nonfinite dispatch")
        self.pending = dict(
            call=self.calls,
            rho=rho,
            status=problem.status,
            cost=self.cost,
            native_seconds=problem.solver_stats.solve_time,
            prox_seconds=perf_counter() - begin,
        )
        return w

    def audit(self, w, r):
        """Pair projected voltage products with the same call's device decisions."""
        current = replace(self.build, prob=self.problem)
        result = extract_results(current)
        result.update(
            objective=self.cost,
            w=r[:, self.h, self.h].real,
            W_re=r[:, self.i, self.j].real,
            W_im=r[:, self.i, self.j].imag,
        )
        check = recover_socp_voltage(current, result)
        audit = check["ac_audit"]
        feasible = bool(audit and audit["complete"] and check["ac_feasible"])
        return json_value(
            dict(
                ac_feasible=feasible,
                exact_products=check["exact_product_recovery"],
                tolerances=check["tolerances"],
                candidate=check["candidate"],
                residuals=audit["residuals"] if audit else None,
                reason=check["reason"] if not audit else None,
                energy_not_served=result["energy_not_served"],
                curtailment=result["curtailment"],
                w_real=w.real,
                w_imag=w.imag,
                r_real=r.real,
                r_imag=r.imag,
            )
        )

    def record(self, w, r, **diagnostics):
        if len(self.trace) != self.calls - 1 or w.shape != r.shape:
            raise RuntimeError("Expected one matched pair per proximal solve")
        gap = float(np.linalg.norm(w - r))
        if not np.isfinite(gap):
            raise ValueError("Nonfinite consensus gap")
        row = dict(self.pending, gap=gap, diagnostics=diagnostics)
        improves = self.best is None or gap < self.best["gap"]
        if improves or gap < GAP:
            audit = self.audit(w, r)
            row["ac_feasible"] = audit["ac_feasible"]
            self.passed = bool(
                gap < GAP and audit["ac_feasible"] and audit["exact_products"]
            )
            if improves or self.passed:
                self.best = dict(row, audit=audit)
        self.trace.append(row)
        return self.passed
