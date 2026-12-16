"""Local Newton centers and rational existence checks on eight fixed fixtures."""

import argparse
from fractions import Fraction as F
import json
from math import lcm
import os
from pathlib import Path

import numpy as np

from ..trust import batch, stationarity as st


def refine(kw, x):
    rows = st.linearize(kw, x)
    m = 1 + rows.equalities
    active = np.flatnonzero(rows.values[m:] > -1e-5)
    # An equal-rated disk already implies this P upper face. Do not force
    # both to equality in the polish; both are checked in verify().
    availability = kw["df_nd"].values
    ratings = [a.apparent_power_rating for a in kw["nondispatchable"]]
    redundant = np.flatnonzero(rows.families == "Pnd_upper")[
        (availability == ratings)[availability > 0]
    ]
    ids = np.r_[1:m, m + np.setdiff1d(active, redundant)]
    for _ in range(4):
        rows = st.linearize(kw, x)
        rhs = -rows.values[ids] - 1e-8 * (ids >= m)
        dx = np.linalg.lstsq(rows.jacobian[ids], rhs, rcond=1e-9)[0]
        x = x + dx.reshape(x.shape)
    rows = st.linearize(kw, x)
    # Rounded approximate right inverse. Accuracy is subsequently checked
    # without trusting LAPACK or floating point derivatives.
    b = np.rint(np.linalg.pinv(rows.jacobian[1:m]) * (1 << 48))
    return x, b.astype(np.int64).tolist()


def rational(z):
    return F(float(z))


def exact_inverse_check(jac, b):
    """Exact infinity norms of B and I-JB using integer sparse row products."""
    scale = 1 << 48
    defect = F(0)
    for i, row in enumerate(jac):
        d = lcm(*(v.denominator for v in row.values()))
        product = [0] * len(jac)
        for j, v in row.items():
            a = int(v * d)
            product = [p + a * t for p, t in zip(product, b[j], strict=True)]
        product[i] -= d * scale
        defect = max(defect, F(sum(map(abs, product)), d * scale))
    return F(max(sum(map(abs, row)) for row in b), scale), defect


def verify(kw, center, b):
    """Integer/rational a posteriori checks on the fixed, admitted data only."""
    case, idx = st.reindex_case_to_consecutive(kw["case"])
    y = st.make_ybus_matpower(case)
    adm = st.make_branch_admittance(case)
    n, ng, base = len(idx), len(kw["generators"]), rational(case["baseMVA"])
    (ref,) = np.flatnonzero(case["bus"][:, 1] == 3)
    (battery,) = kw["storage"]
    x = np.vectorize(rational, otypes=[object])(center)
    if (
        x.shape != (2, 3, n + ng + len(kw["nondispatchable"]) + 1)
        or len(b) != x.size
        or any(type(v) is not int for row in b for v in row)
        or kw.get("coupling_constraints") is not None
        or kw["options"].sparsity_tol != 0
        or battery.aging_weight < 0
    ):
        raise ValueError("Unsupported witness or fixture")
    ids = np.arange(x.size).reshape(x.shape)
    power = x.transpose(1, 2, 0)
    norm_y = max(
        sum(rational(abs(z.real)) + rational(abs(z.imag)) for z in row) for row in y
    )
    # Independently reconstruct F and J in the same row order as st.linearize.
    groups = [[], [], [], [], []]
    fixed = kw["df_nd"].values == 0
    devices = [*kw["generators"], *kw["nondispatchable"], battery]
    for t, z in enumerate(power):
        for i in range(n):
            a, c = z[i]
            p, q = F(0), F(0)
            dp, dq = {}, {}
            for j in np.flatnonzero(y[i]):
                g, h = rational(y[i, j].real) / base, rational(y[i, j].imag) / base
                u, w = z[j]
                real, imag = g * u - h * w, h * u + g * w
                p += a * real + c * imag
                q += c * real - a * imag
                for k, r, s in (
                    (ids[0, t, i], real, -imag),
                    (ids[1, t, i], imag, real),
                    (ids[0, t, j], a * g + c * h, c * g - a * h),
                    (ids[1, t, j], c * g - a * h, -a * g - c * h),
                ):
                    dp[k] = dp.get(k, 0) + r
                    dq[k] = dq.get(k, 0) + s
            for j, dev in enumerate(devices, n):
                if idx[dev.bus] == i:
                    p -= z[j, 0]
                    q -= z[j, 1]
                    dp[ids[0, t, j]] = dq[ids[1, t, j]] = F(-1)
            for dev in kw["loads"]:
                if idx[dev.bus] == i:
                    p += rational(kw["df_load_p"][dev.device_id].values[t])
                    q += rational(kw["df_load_q"][dev.device_id].values[t])
            groups[0].append((p, dp))
            groups[1].append((q, dq))
        groups[2].append((z[ref, 1], {ids[1, t, ref]: F(1)}))
        for j in np.flatnonzero(fixed[t]):
            groups[4].append((z[n + ng + j, 0], {ids[0, t, n + ng + j]: F(1)}))
    groups[3].append(
        (
            sum(x[0, :, -1])
            + rational(battery.terminal_soc)
            - rational(battery.initial_soc),
            {j: F(1) for j in ids[0, :, -1]},
        )
    )
    eq, jac = zip(*(item for group in groups for item in group))
    beta, defect = exact_inverse_check(jac, b)
    residual = max(map(abs, eq))
    radius = max(F(1, 10**16), 2 * residual)
    contraction = defect + 4 * norm_y * beta**2 * radius / base
    if not residual + contraction * radius < radius:
        raise ValueError("No contraction")
    e = beta * radius

    # Each coordinate moves by <= e; complex displacement <= 2e.
    def require(condition, label):
        if not condition:
            raise ValueError(f"Unverified {label}")

    def disk(v, limit):
        return limit > 0 and sum(a * a for a in v) < limit**2

    cost = F(0)
    soc = rational(battery.initial_soc)
    vmax = max(map(rational, case["bus"][:, 11]))
    for t, z in enumerate(power):
        require(z[ref, 0] > e, "reference")
        for i, v in enumerate(z[:n]):
            require(
                disk(v, base * rational(case["bus"][i, 11]) - 2 * e)
                and sum(a * a for a in v)
                > (base * rational(case["bus"][i, 12]) + 2 * e) ** 2,
                "voltage",
            )
        for i, (p, q) in enumerate(z[n : n + ng]):
            g = case["gen"][i]
            for a, lo, hi in ((p, g[9], g[8]), (q, g[4], g[3])):
                require(rational(lo) + e < a < rational(hi) - e, "generator")
            c2, c1, c0 = map(rational, case["gencost"][i, 4:7])
            require(c2 >= 0, "cost curvature")
            cost += max((c2 * u + c1) * u + c0 for u in (p - e, p + e))
        for j, dev in enumerate(kw["nondispatchable"]):
            v = z[n + ng + j]
            require(
                disk(v, rational(dev.apparent_power_rating) - 2 * e), "renewable rating"
            )
            if not fixed[t, j]:
                require(
                    e < v[0] < rational(kw["df_nd"].values[t, j]) - e, "availability"
                )
        require(disk(z[-1], rational(battery.apparent_power_rating) - 2 * e), "battery")
        soc -= z[-1, 0]
        require((t + 1) * e < soc < rational(battery.capacity) - (t + 1) * e, "SoC")
        cost += rational(battery.aging_weight) * (abs(z[-1, 0]) + e)
        for i, j, own, other in (
            (adm.from_bus, adm.to_bus, adm.yff, adm.yft),
            (adm.to_bus, adm.from_bus, adm.ytt, adm.ytf),
        ):
            for u, w, aa, bb, limit in zip(
                i, j, own, other, adm.rate_a_mva, strict=True
            ):
                cr, ci, ys = F(0), F(0), F(0)
                for bus, coef in ((u, aa), (w, bb)):
                    g, h = rational(coef.real), rational(coef.imag)
                    a, c = z[bus]
                    cr += g * a - h * c
                    ci += h * a + g * c
                    ys += abs(g) + abs(h)
                # Both endpoints of the perturbation satisfy |V| <= vmax.
                allowance = rational(limit) - 4 * e * vmax * ys
                require(
                    allowance > 0
                    and sum(a * a for a in z[u]) * (cr**2 + ci**2)
                    < (base * allowance) ** 2,
                    "thermal",
                )
    return dict(
        upper=float(np.nextafter(float(cost), np.inf)),
        exact_upper=str(cost),
        residual=float(residual),
        inverse_norm=float(beta),
        defect=float(defect),
        contraction=float(contraction),
        coordinate_radius=float(e),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="replay saved witnesses")
    check = parser.parse_args().check
    setup = json.loads((batch.RESULTS / "certificate_003/setup.json").read_text())
    if set(setup["inputs"]) != set(batch.history.CASES) or any(
        os.getenv(k) != "1" for k in setup["base"]["threads"]
    ):
        raise ValueError("Expected eight admitted cases and single-threaded runtime")
    out = batch.RESULTS / "cert_upper_001"
    if not check:
        out.mkdir()
    for name in batch.history.CASES:
        dest = out / f"{name}.json"
        source = batch.RESULTS / "guard_001" / f"{name}_-1_fixed.json"
        kw = batch.history.fixture(name)
        identity = dict(archive=batch.fingerprint(source), fixture=batch.digest(kw))
        src = json.loads(source.read_text())
        if (
            identity != setup["inputs"][name]
            or src["key"] != [name, -1, "fixed"]
            or not src["steps"][-1]["audit"]["passed"]
        ):
            raise ValueError("Mismatched or rejected input")
        pt = src["steps"][-1]["candidate"]
        x0 = st.coordinates(kw, pt)
        if check:
            saved = json.loads(dest.read_text())
            x, b = np.asarray(saved["center"]), saved["inverse_numerators"]
        else:
            x, b = refine(kw, x0)
        proof = verify(kw, x, b)
        rows = st.linearize(kw, x)
        result = dict(
            name=name,
            source_sha256=identity["archive"],
            fixture_sha256=identity["fixture"],
            code_sha256=batch.fingerprint(Path(__file__)),
            archive_audit_cost=src["steps"][-1]["audit"]["cost"],
            original_cost=float(st.linearize(kw, x0).values[0]),
            center_cost=float(rows.values[0]),
            max_change=float(np.max(abs(x - x0))),
            min_slack=float(-max(rows.values[rows.equalities + 1 :])),
            **proof,
            center=x.tolist(),
            inverse_numerators=b,
        )
        if check:
            if result != saved:
                raise ValueError(f"Mismatched witness: {name}")
        else:
            batch.publish(dest, result)
        print(
            name,
            proof["upper"],
            proof["residual"],
            proof["coordinate_radius"],
            flush=True,
        )


if __name__ == "__main__":
    main()
