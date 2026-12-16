"""Economic tangent steps with and without a physical loss metric."""

from dataclasses import replace
from time import perf_counter

import cvxpy as cp
import numpy as np
from cvxopf import extract_results

from . import batch, seed
from ..correction import method

POLICIES = ("economic", "loss")
CAP = 8
RADIUS = 0.064


def prices(kw, point):
    costs = kw["case"]["gencost"]
    if not np.all((costs[:, 0] == 2) & (costs[:, 3] == 3)):
        raise ValueError("Polynomial fixtures only")
    values = 2 * costs[:, 4] * np.asarray(point["Pg"]) + costs[:, 5]
    return np.median(values, axis=1)


def conductance(y):
    """Real rectangular form of the Hermitian part of Y."""
    h = (y + y.conj().T) / 2
    g = np.block([[h.real, -h.imag], [h.imag, h.real]])
    eig, basis = np.linalg.eigh(g)
    if eig.min() < -1e-10:
        raise ValueError("Unexpected negative active dissipation")
    return np.sqrt(np.maximum(0, eig))[:, None] * basis.T


def losses(build, delta):
    y = build.data["Ybus"]
    return build.data["baseMVA"] * np.sum((delta.conj() * (delta @ y.T)).real, axis=1)


def model_for(build, kw, center, price, radius):
    model, dx, dy = method.local_model(build, center, center)
    objective = build.prob.objective.expr
    if price is not None:
        L = conductance(build.data["Ybus"])
        change = L @ cp.vstack([dx, dy])
        weights = np.sqrt(price * kw["delta"] * build.data["baseMVA"])
        objective += cp.sum_squares(cp.multiply(change, weights[None, :]))
    # Change only the four rectangular faces. All other physical
    # constraints come directly from the original local model.
    limits = [dx >= -radius, dx <= radius, dy >= -radius, dy <= radius]
    problem = cp.Problem(cp.Minimize(objective), model.prob.constraints[:-4] + limits)
    return replace(model, prob=problem), dx, dy


def solve(model):
    timing = perf_counter()
    row = {}
    try:
        model.solve(**method.SOLVER)
    except cp.error.SolverError as exc:
        row["exception"] = str(exc)
    row.update(solve_s=perf_counter() - timing, status=model.prob.status)
    if model.preparation_evidence:
        native = model.preparation_evidence.native
        row["native"] = {
            k: v if not isinstance(v, float) or np.isfinite(v) else str(v)
            for k, v in native.items()
            if k not in ("x", "s", "z")
        }
    if "exception" in row or row["status"] not in ("optimal", "optimal_inaccurate"):
        row["outcome"] = "solver_failure"
    return row


def finish(model, build, kw, center, dx, dy, row):
    start = perf_counter()
    result = extract_results(model)
    if any(
        x is None or not np.isfinite(x).all()
        for x in [dx.value, dy.value, *(result[k] for k in method.DEVICE)]
    ):
        return dict(row, outcome="unusable_primal", audit_s=perf_counter() - start)
    delta = (dx.value + 1j * dy.value).T
    v = method.voltage(center) + delta
    point = dict(
        Vm=abs(v), Va_deg=np.angle(v, deg=True), **{k: result[k] for k in method.DEVICE}
    )
    audit = method.audit(build, kw, point)
    row.update(
        audit=audit,
        candidate=point,
        outcome="passed" if audit["passed"] else "miss",
        objective=float(model.prob.value),
        omitted_mw=losses(build, delta),
        max_step=max(abs(delta.real).max(), abs(delta.imag).max()),
    )
    row["audit_s"] = perf_counter() - start
    return row


def step(build, kw, center, policy, radius):
    begin = perf_counter()
    price = prices(kw, center) if policy == "loss" else None
    model, dx, dy = model_for(build, kw, center, price, radius)
    prep = perf_counter() - begin
    row = dict(solve(model), radius=radius, build_s=prep, price=price)
    if "outcome" in row:
        return row
    return finish(model, build, kw, center, dx, dy, row)


def experiment(policy, build, kw, origin):
    if policy not in POLICIES:
        raise ValueError("Unknown objective")
    center = origin
    steps = []
    for j in range(CAP):
        row = step(build, kw, center, policy, RADIUS)
        steps.append(dict(row, center=j))
        if row["outcome"] != "miss":
            break
        center = row["candidate"]
    return steps


def paired(cases, policies):
    for j, k in enumerate(sorted(cases)):
        for p in policies[j % len(policies) :] + policies[: j % len(policies)]:
            yield (*k, p)


def settings(base, cases):
    return batch.setup_for(
        base,
        cases,
        paired(cases, POLICIES),
        dict(limit=CAP, radius=RADIUS),
        [__file__, seed.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "econ_001":
        raise ValueError("Wrong output")
    base, cases, _ = seed.all_starts()
    batch.execute(path, settings(base, cases), cases, experiment, resume)
