"""Loss-curvature correction with no OPF initializer, or a matched-price SOCP control."""

from datetime import datetime, timezone
from time import perf_counter
import json

import numpy as np
from cvxopf import build_opf_multistep
from cvxopf.network import reindex_case_to_consecutive

from ..adaptive.run import infeasible
from ..correction import method
from . import batch, economics as econ, seed

POLICIES = ("flat", "angle", "forest")
MAX_RADIUS = 0.256


def merit_order(kw):
    """Quadratic generator allocation for price/angle initialization only."""
    generators = kw["generators"]
    lower, upper = np.array([(u.p_min_mw, u.p_max_mw) for u in generators]).T
    marginal, slope = kw["case"]["gencost"][:, 5], 2 * kw["case"]["gencost"][:, 4]
    if np.any(slope <= 0) or not all(u.status for u in generators):
        raise ValueError("Only online strictly convex fixture generators supported")
    battery = np.array(
        [
            (u.initial_soc - u.terminal_soc) / (kw["T"] * kw["delta"])
            for u in kw["storage"]
        ]
    )
    need = (
        kw["df_load_p"].to_numpy().sum(1)
        - kw["df_nd"].to_numpy().sum(1)
        - battery.sum()
    )
    if np.any((need < lower.sum()) | (need > upper.sum())):
        raise ValueError("Merit-order screening assumptions violated")
    lo = np.full(len(need), np.min(marginal + slope * lower))
    hi = np.full(len(need), np.max(marginal + slope * upper))
    for _ in range(60):
        price = (lo + hi) * 0.5
        pg = np.clip((price[:, None] - marginal) / slope, lower, upper)
        short = pg.sum(1) < need
        lo, hi = np.where(short, price, lo), np.where(short, hi, price)
    return pg, price, battery


def start_angles(kw, build, pg, battery):
    case, lookup = reindex_case_to_consecutive(kw["case"])
    Y = build.data["Ybus"]
    n = len(Y)
    current = Y @ np.ones(n)
    # dV = j*dtheta at V=1. P = Re(V * conj(Y V)).
    H = case["baseMVA"] * (1j * np.diag(current.conj()) + (1j * Y).conj()).real
    rhs = np.zeros((kw["T"], n))
    for devices, profile in [
        (kw["generators"], pg),
        (kw["storage"], np.broadcast_to(battery, (kw["T"], len(battery)))),
    ]:
        for i, u in enumerate(devices):
            rhs[:, lookup[u.bus]] += profile[:, i]
    for devices, key, sign in (
        ("nondispatchable", "df_nd", 1),
        ("loads", "df_load_p", -1),
    ):
        for u in kw[devices]:
            rhs[:, lookup[u.bus]] += sign * kw[key][u.device_id].to_numpy()
    rhs -= case["baseMVA"] * current.real
    idx = np.arange(n) != build.data["ref"]
    angles = np.zeros_like(rhs)
    angles[:, idx] = np.linalg.solve(H[np.ix_(idx, idx)], rhs[:, idx].T).T
    return np.rad2deg(angles)


def initialize(kw, build, policy, forest=None):
    pg, price, battery = merit_order(kw)
    n, T = build.data["nb"], kw["T"]
    if policy == "forest":
        vm, va = forest["Vm"], forest["Va_deg"]
    else:
        vm = np.ones((T, n))
        va = (
            start_angles(kw, build, pg, battery)
            if policy == "angle"
            else np.zeros_like(vm)
        )
    return dict(Vm=vm, Va_deg=va), price


def shape_only(build, voltage):
    # local_model constructs a discarded distance objective. Only voltage
    # survives in the constraints; no fabricated dispatch is passed to a solver.
    dims = (*method.POWER, "soc")
    return dict(
        voltage,
        **{k: np.zeros((build.data["T"], build.variables[k].shape[0])) for k in dims},
    )


def solve(build, kw, origin, price):
    center = shape_only(build, origin)
    attempts = []
    center_id = 0
    r = econ.RADIUS
    for j in range(1, econ.CAP + 1):
        start = perf_counter()
        if center_id:
            price = econ.prices(kw, center)
        model, dx, dy = econ.model_for(build, kw, center, price, r)
        prep = perf_counter() - start
        step = dict(
            econ.solve(model), build_s=prep, center=center_id, price=price, radius=r
        )
        if "outcome" not in step:
            step = econ.finish(model, build, kw, center, dx, dy, step)
        attempts.append(step)
        if step["outcome"] == "miss":
            center = step["candidate"]
            r = econ.RADIUS
            center_id = j
        elif infeasible(step) and r < MAX_RADIUS:
            r *= 2
        else:
            break
    return attempts


def evaluate(key, src):
    case, _, policy = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = batch.history.fixture(case)
    build = build_opf_multistep(**kw)
    origin, price = initialize(kw, build, policy, src.get("origin"))
    ready = perf_counter()
    steps = solve(build, kw, origin, price)
    return batch.json_value(
        dict(
            key=list(key),
            started=started,
            source=src["source"] if policy == "forest" else None,
            initial=origin,
            price=price,
            setup_s=ready - start,
            steps=steps,
            wall_s=perf_counter() - start,
        )
    )


def settings(base, cases):
    return batch.setup_for(
        base,
        cases,
        econ.paired(cases, POLICIES),
        dict(radius=econ.RADIUS, cap=econ.CAP, ceiling=MAX_RADIUS),
        [__file__, seed.__file__, econ.__file__],
    )


def execute(path, resume):
    if path.name != "cold_001":
        raise ValueError("Wrong batch")
    base, all_cases, _ = seed.all_starts()
    cases = {k: v for k, v in all_cases.items() if k[1] == 0}
    setup = settings(base, cases)
    if set(base["threads"].values()) != {"1"}:
        raise ValueError("Thread controls")
    path.mkdir(exist_ok=resume)
    manifest = path / "setup.json"
    if resume:
        if json.loads(manifest.read_text()) != setup or any(path.glob("*.started")):
            raise ValueError("Setup or interruption")
    else:
        batch.publish(manifest, setup)
    for key in setup["order"]:
        dest = batch.record(path, key)
        if dest.exists():
            row = json.loads(dest.read_text())
            if row["key"] != key or not row["steps"]:
                raise ValueError("Wrong work unit")
            continue
        marker = dest.with_suffix(".started")
        marker.touch(exist_ok=False)
        row = evaluate(key, cases[tuple(key[:2])])
        marker.write_text(json.dumps(row, allow_nan=False) + "\n")
        marker.rename(dest)
        print(
            *key,
            len(row["steps"]),
            row["steps"][-1]["outcome"],
            round(row["wall_s"], 4),
            flush=True,
        )


if __name__ == "__main__":
    execute(*batch.cli())
