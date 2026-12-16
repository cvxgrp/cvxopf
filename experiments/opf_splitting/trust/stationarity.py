"""Post-hoc first-order diagnostics at archived AC endpoints. No solver calls."""

import sys
from typing import NamedTuple

import numpy as np
from cvxopf import Storage, build_opf_multistep
from cvxopf.network import (
    make_branch_admittance,
    make_ybus_matpower,
    reindex_case_to_consecutive,
)
from tests.socp_matched import digest

from ..adaptive import report as audit
from ..correction.method import voltage
from . import batch
from .audit_economic import direct, read

WIDTHS = (1e-5, 1e-4, 1e-3)


class Rows(NamedTuple):
    # Order: objective, equalities h=0, inequalities g<=0.
    values: np.ndarray
    jacobian: np.ndarray
    equalities: int
    families: np.ndarray


def coordinates(kw, point):
    """Pack baseMVA * rectangular V and physical device powers, time first."""
    case = kw["case"]
    (unit,) = kw["storage"]
    options = kw["options"]
    if not (
        kw["delta"] == 1
        and kw["T"] == 3
        and isinstance(unit, Storage) and not unit.has_losses
        and unit.terminal_constraint == "equality"
        and unit.terminal_soc is not None
        and unit.terminal_cost is None
        and np.min(np.abs(point["b"])) > 1e-6
        and np.min(point["soc"]) > max(WIDTHS)
        and np.max(point["soc"]) < unit.capacity - max(WIDTHS)
        and not kw.get("hvdc")
        and options.enforce_branch_limits
        and not options.enforce_vset
        and np.all(case["branch"][:, 10] == 1)
        and np.all(case["branch"][:, 5] > 0)
        and np.isfinite(case["branch"][:, 5]).all()
        and np.all(case["gen"][:, 7] == 1)
        and [u.bus for u in kw["generators"]] == case["gen"][:, 0].tolist()
        and len(case["gencost"]) == len(kw["generators"])
        and np.all(case["gencost"][:, [0, 3]] == [2, 3])
        and np.all(kw["df_load_p"].values > 0)
        and [u.device_id for u in kw["nondispatchable"]] == list(kw["df_nd"])
        and np.max(np.abs(point["load_shed_fraction"])) <= 1e-7
        and all(u.shedding_cost_per_mwh == 10000 for u in kw["loads"])
        and sum(case["bus"][:, 1] == 3) == 1
        and np.abs(np.asarray(point["Va_deg"])[:, case["bus"][:, 1] == 3]).max() <= 1e-7
    ):
        raise ValueError("Outside the no-shed, smooth ideal-battery fixture")
    z = np.hstack(
        [
            case["baseMVA"] * voltage(point),
            *(
                np.asarray(point[p]) + 1j * np.asarray(point[q])
                for p, q in (("Pg", "Qg"), ("p_nd", "q_nd"), ("b", "b_q"))
            ),
        ]
    )
    if not np.isfinite(z).all():
        raise ValueError("Nonfinite endpoint")
    return np.stack((z.real, z.imag))


def linearize(kw, x):
    """Derivative of the original AC problem, not of the last tangent or penalty."""
    case, idx = reindex_case_to_consecutive(kw["case"])
    n, ng, base = len(idx), len(kw["generators"]), case["baseMVA"]
    nd = len(kw["nondispatchable"])
    (battery,) = kw["storage"]
    if x.shape != (2, kw["T"], n + ng + nd + 1):
        raise ValueError("Wrong coordinate dimensions")
    split = [n, n + ng, n + ng + nd]
    v, gen, renew, b = np.split(x[0] + 1j * x[1], split, axis=1)
    identity = np.eye(x.size).reshape(*x.shape, x.size)
    dv, dg, dn, db = np.split(identity[0] + 1j * identity[1], split, axis=1)
    v, dv = v / base, dv / base
    y = make_ybus_matpower(case)
    current = v @ y.T
    di = np.einsum("ik,tkl->til", y, dv)
    injection = base * v * current.conj()
    jac = base * (dv * current.conj()[..., None] + v[..., None] * di.conj())
    for group, z, dz in (
        ("generators", gen, dg),
        ("nondispatchable", renew, dn),
        ("storage", b, db),
    ):
        for j, unit in enumerate(kw[group]):
            injection[:, idx[unit.bus]] -= z[:, j]
            jac[:, idx[unit.bus]] -= dz[:, j]
    for u in kw["loads"]:
        injection[:, idx[u.bus]] += (
            kw["df_load_p"][u.device_id].values
            + 1j * kw["df_load_q"][u.device_id].values
        )

    c2, c1, c0 = case["gencost"][:, 4:7].T
    f = ((c2 * gen.real + c1) * gen.real + c0).sum()
    f += battery.aging_weight * abs(b.real).sum()
    grad = ((2 * c2 * gen.real + c1)[..., None] * dg.real).sum((0, 1))
    grad += battery.aging_weight * (np.sign(b.real)[..., None] * db.real).sum((0, 1))
    values, normals, labels = [], [], []

    def add(value, normal, family=None):
        values.append(np.ravel(value))
        normals.append(normal.reshape(-1, x.size))
        if family is not None:
            labels.extend([family] * np.size(value))

    add(f, grad)
    add(injection.real, jac.real)
    add(injection.imag, jac.imag)
    (ref,) = np.flatnonzero(case["bus"][:, 1] == 3)
    add(base * v[:, ref].imag, base * dv[:, ref].imag)
    # Eliminate the linear SoC recurrence and interior state bounds.
    add(b.real.sum() + battery.terminal_soc - battery.initial_soc, db.real.sum((0, 1)))
    avail = kw["df_nd"].values
    fixed = avail == 0
    add(renew.real[fixed], dn.real[fixed])
    equalities = sum(map(len, values)) - 1

    def box(name, z, dz, low, high):
        add(low - z, -dz, name + "_lower")
        add(z - high, dz, name + "_upper")

    def magnitude(z, dz):
        # The norm's derivative is needed only near a positive limit.
        return (np.exp(-1j * np.angle(z))[..., None] * dz).real

    g = case["gen"]
    box("Pg", gen.real, dg.real, g[:, 9], g[:, 8])
    box("Qg", gen.imag, dg.imag, g[:, 4], g[:, 3])
    box("Pnd", renew.real[~fixed], dn.real[~fixed], 0, avail[~fixed])
    add(abs(b) - battery.apparent_power_rating, magnitude(b, db), "battery")
    ratings = [u.apparent_power_rating for u in kw["nondispatchable"]]
    add(abs(renew) - ratings, magnitude(renew, dn), "renewable")
    box(
        "V",
        base * abs(v),
        base * magnitude(v, dv),
        base * case["bus"][:, 12],
        base * case["bus"][:, 11],
    )
    adm = make_branch_admittance(case)
    fr, to = adm.from_bus, adm.to_bus
    for label, i, j, own, other in (
        ("from", fr, to, adm.yff, adm.yft),
        ("to", to, fr, adm.ytt, adm.ytf),
    ):
        amps = own * v[:, i] + other * v[:, j]
        da = own[:, None] * dv[:, i] + other[:, None] * dv[:, j]
        s = base * v[:, i] * amps.conj()
        ds = base * (dv[:, i] * amps.conj()[..., None] + v[:, i, None] * da.conj())
        add(abs(s) - adm.rate_a_mva, magnitude(s, ds), label)
    return Rows(
        np.concatenate(values), np.vstack(normals), equalities, np.array(labels)
    )


def diagnose(kw, rows, width):
    """One multiplier witness. No NNLS, active-set iteration or tangent solve."""
    values, jac, m, names = rows
    grad = jac[0]
    gap = -values[1 + m :]
    active = gap <= width
    normals = np.vstack((jac[1 : 1 + m], jac[1 + m :][active]))
    lengths = np.linalg.norm(normals, axis=1)
    if not np.any(active) or np.any(lengths == 0) or not np.linalg.norm(grad) > 0:
        raise ValueError("Unexpected active rows or objective")

    # Project -grad onto the span of unit normals; restore original row units.
    u, sigma, vt = np.linalg.svd(normals / lengths[:, None], full_matrices=False)
    keep = sigma > 1e-11 * sigma[0]
    coeff = -(u[:, keep] @ ((vt[keep] @ grad) / sigma[keep])) / lengths
    scale = np.linalg.norm(grad)
    unrestricted = np.linalg.norm(grad + normals.T @ coeff) / scale
    mu = coeff[m:]
    negative = mu < 0
    worst = names[active][mu.argmin()] if negative.any() else ""
    # An unrestricted projection can use unphysical signs. Re-evaluate, without
    # refitting, at an admissible inequality multiplier (zeros on inactive rows).
    clipped = np.maximum(mu, 0)
    residual = grad + normals.T @ np.r_[coeff[:m], clipped]

    # If shedding is allowed at its lower bound, its multiplier per MW shed
    # must be nonnegative. Loads curtail Q with P in the same proportion.
    buses = kw["case"]["bus"][:, 0]
    idx = {bus: i for i, bus in enumerate(buses)}
    size = kw["T"] * len(buses)
    lp, lq = coeff[: 2 * size].reshape(2, kw["T"], len(buses))
    margins = []
    for load in kw["loads"]:
        key = load.device_id
        ratio = kw["df_load_q"][key].values / kw["df_load_p"][key].values
        i = idx[load.bus]
        margins.append(load.shedding_cost_per_mwh - lp[:, i] - ratio * lq[:, i])
    return dict(
        relative=float(np.linalg.norm(residual) / scale),
        span=float(unrestricted),
        complementarity=float(np.max(abs(clipped * gap[active]))),
        shed_margin=float(np.min(margins)),
        active=int(active.sum()),
        dependent=int(len(normals) - sum(keep)),
        negative=int(negative.sum()),
        minimum_multiplier=float(mu.min()),
        worst_negative=worst,
    )


def summarize(kw, point):
    rows = linearize(kw, coordinates(kw, point))
    low, main, high = (diagnose(kw, rows, width) for width in WIDTHS)
    return dict(
        **main,
        relative_tight=low["relative"],
        relative_loose=high["relative"],
        comp_tight=low["complementarity"],
        comp_loose=high["complementarity"],
        equality_max=max(abs(rows.values[1 : 1 + rows.equalities])),
        inequality_max=max(0, max(rows.values[1 + rows.equalities :])),
    )


def endpoints():
    """Include every arm, retaining the original seed miss and separate retry."""
    early = batch.history.SOURCE
    inputs = read(early / "setup.json")["inputs"]
    for case in batch.history.CASES:
        row = read(early / f"{case}_ipopt.json")
        if row["input"] != inputs[case] or row["solver"] != "IPOPT":
            raise ValueError("Wrong IPOPT reference")
        yield "early_001", (case, None, "ipopt"), row

    for run in (
        "econ_001",
        "trust_002",
        "trust_003",
        "trust_004",
        "cold_001",
        "reuse_001",
    ):
        root = batch.RESULTS / run
        setup = read(root / "setup.json")
        if setup["base"]["execution"]["inputs"] != inputs:
            raise ValueError("Different case inputs")
        for key in setup["order"]:
            row = read(batch.record(root, key))
            if row["key"] != key:
                raise ValueError("Wrong endpoint")
            yield run, key, row["steps"][-1]


def report():
    inputs = read(batch.history.SOURCE / "setup.json")["inputs"]
    cases = {}
    for name in batch.history.CASES:
        kw = batch.history.fixture(name)
        if digest(kw) != inputs[name]:
            raise ValueError("Changed fixture")
        cases[name] = kw, build_opf_multistep(**kw)
    result = []
    for run, (case, budget, policy), last in endpoints():
        kw, build = cases[case]
        row = dict(
            case=case,
            run=run,
            budget=budget,
            policy=policy,
            outcome=last["outcome"],
            status=last["status"],
        )
        if "candidate" in last:
            point = last["candidate"]
            evidence = audit.checked(build, kw, point, last["audit"])
            direct(kw, point, evidence)
            expected = "passed" if evidence["passed"] else "miss"
            if (
                last["status"] not in ("optimal", "optimal_inaccurate")
                or last["outcome"] != expected
            ):
                raise ValueError("Unexpected status or endpoint classification")
            if evidence["passed"]:
                row.update(summarize(kw, point))
        elif last["outcome"] != "solver_failure":
            raise ValueError("Missing endpoint")
        result.append(
            {k: f"{v:.7g}" if isinstance(v, float) else v for k, v in row.items()}
        )
    return result


if __name__ == "__main__":
    audit.write(report(), sys.stdout)
