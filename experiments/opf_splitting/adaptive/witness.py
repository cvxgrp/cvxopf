"""Post-hoc necessary step bounds for Case30 ramp, not a radius selection rule."""

import json
import numpy as np
from cvxopf.network import (
    VMAX,
    make_ybus_matpower,
    make_branch_admittance,
    reindex_case_to_consecutive,
)

from . import run
from .geometry import _power


def rows(kw, point, guide):
    """Hour 3: exact fixed injections A d=b and selected supports G d>=g."""
    case, idx = reindex_case_to_consecutive(kw["case"])
    n = len(idx)
    v = run.method.voltage(point)[-1]
    w = run.method.voltage(guide)[-1]
    dv = np.delete(np.hstack((np.eye(n), 1j * np.eye(n))), n + idx[1], axis=1)
    base = case["baseMVA"]
    y = make_ybus_matpower(case)
    s, j = _power(v, dv, y @ v, y @ dv, base)
    demand = np.zeros(n, complex)
    for load in kw["loads"]:
        demand[idx[load.bus]] += (
            kw["df_load_p"][load.device_id].iloc[-1]
            + 1j * kw["df_load_q"][load.device_id].iloc[-1]
        )
    required = demand + s
    if kw["df_nd"].iloc[-1].any() or idx[1] != 0 or len(idx) != 30:
        raise ValueError("This witness is specific to the third hour of Case30 ramp")
    free = {idx[u.bus] for u in kw["generators"] + kw["storage"]}
    free_q = free | {idx[u.bus] for u in kw["nondispatchable"]}
    fixed = [i not in group for group in (free, free_q) for i in range(n)]
    a = np.vstack((j.real, j.imag))[fixed]
    b = -np.r_[required.real, required.imag][fixed]

    # Upper bounds on squared voltage and inverter reactive injection.
    supports = {}
    for bus in (13, 25):
        i = idx[bus]
        supports[f"V{bus}"] = (
            -2 * (v[i].conj() * dv[i]).real,
            abs(v[i]) ** 2 - case["bus"][i, VMAX] ** 2,
        )
    i = idx[21]
    (unit,) = [u for u in kw["nondispatchable"] if u.bus == 21]
    supports["ND21"] = (-j[i].imag, required[i].imag - unit.apparent_power_rating)

    def disk(name, z, grad, rating, direction):
        u = direction.conjugate() / abs(direction)
        supports[name] = (-(u * grad).real, (u * z).real - rating)

    (battery,) = kw["storage"]
    i = idx[battery.bus]
    disk(
        "B8",
        required[i],
        j[i],
        battery.apparent_power_rating,
        complex(guide["b"][-1][0], guide["b_q"][-1][0]),
    )
    adm = make_branch_admittance(case)
    for f, t, end in ((6, 8, "from"), (21, 22, "to"), (15, 23, "to"), (25, 27, "to")):
        i, r = idx[f], idx[t]
        (k,) = np.flatnonzero((adm.from_bus == i) & (adm.to_bus == r) & adm.status)
        if end == "to":
            i, r = r, i
            alpha, beta = adm.ytt[k], adm.ytf[k]
        else:
            alpha, beta = adm.yff[k], adm.yft[k]
        current = alpha * v[i] + beta * v[r]
        ss = base * v[i] * current.conjugate()
        jj = base * (
            dv[i] * current.conjugate() + v[i] * (alpha * dv[i] + beta * dv[r]).conj()
        )
        direction = w[i] * (alpha * w[i] + beta * w[r]).conjugate()
        disk(f"{f}-{t}", ss, jj, adm.rate_a_mva[k], direction)
    g, h = map(np.asarray, zip(*supports.values(), strict=True))
    return a, b, g, h, list(supports)


def witness(a, b, g, h):
    """Pick multipliers by two pseudoinverses; checking uses only a signed row sum."""
    m = np.vstack((a, g))
    rhs = np.r_[b, h]
    weights = np.ones(m.shape[1])
    for _ in range(2):
        pinv = np.linalg.pinv(m * weights)
        multipliers = pinv.T @ (pinv @ rhs)
        multipliers[len(a) :] = np.maximum(multipliers[len(a) :], 0)
        normal = multipliers @ m
        weights = 1 / np.sqrt(abs(normal) / np.linalg.norm(normal) + 1e-9)
    return multipliers / np.linalg.norm(normal, ord=1)


def check(a, b, g, h, multipliers):
    eq, ineq = multipliers[: len(b)], multipliers[len(b) :]
    if not np.isfinite(multipliers).all() or np.any(ineq < 0):
        raise ValueError("Invalid support weights")
    lhs = eq @ a + ineq @ g
    norm = np.linalg.norm(lhs, ord=1)
    if not norm > 0:
        raise ValueError("Degenerate row")
    return float((eq @ b + ineq @ h) / norm)


def records(path):
    # The later AC point only supplies support directions in this retrospective
    # calculation. It never enters the first-step balance or the policy trials.
    kw = run.fixture("case30_ramp")
    last = json.loads((path / "case30_ramp_100_wide.json").read_text())["attempts"][-1]
    if last["outcome"] != "passed":
        raise ValueError("Expected audited guide")
    for budget in run.BUDGETS:
        source = json.loads((run.SOURCE / f"case30_ramp_{budget}.json").read_text())
        point = run.selected(source)["point"]
        a, b, g, h, names = rows(kw, point, last["candidate"])
        multipliers = witness(a, b, g, h)
        yield dict(
            budget=budget,
            lower_pu=check(a, b, g, h, multipliers),
            equality_weights=multipliers[: len(b)].tolist(),
            support_weights=dict(
                zip(names, multipliers[len(b) :].tolist(), strict=True)
            ),
        )


if __name__ == "__main__":
    print(
        json.dumps(
            list(records(run.SOURCE.parent / "adaptive_001")), indent=2, allow_nan=False
        )
    )
