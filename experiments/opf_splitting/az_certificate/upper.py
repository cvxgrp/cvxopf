"""Arizona one-hour AC feasibility: local refinement, then rational verification."""

from fractions import Fraction as F

import numpy as np
from scipy import sparse as sp
from scipy.linalg import qr
from scipy.sparse.linalg import splu


# Coordinates are integers in units 1/D. All network input conversions
# must be exact. The trial voltage and generator proposals may be rounded.
D = 1 << 96


def _dyadic(a):
    p, q = float(a).as_integer_ratio()
    if D % q:
        raise ValueError("Input not representable on fixed grid")
    return p * (D // q)


def _snap(a):
    return round(float(a) * D)


def _network(d, t):
    row, col = np.nonzero(d.Y)
    rows = [[] for _ in d.Y]
    for i, j, z in zip(row.tolist(), col.tolist(), d.Y[row, col], strict=True):
        rows[i].append((j, _dyadic(z.real), _dyadic(z.imag)))
    norm = max(sum(abs(g) + abs(h) for _, g, h in r) for r in rows)
    load = [F(float(a)) / d.M for vec in (d.pd[t], d.qd[t]) for a in vec]
    return rows, norm, load


def _system(net, ref, v, bus, inj, ctrl, faces):
    """Return exact residual and COO Jacobian numerator (denominator D²)."""
    rows, _, load = net
    n = len(rows)
    re, im = v[:n], v[n:]
    values = [0] * (2 * n)
    triples = []
    for i, row in enumerate(rows):
        a, c = re[i], im[i]
        cr = ci = 0
        for j, g, h in row:
            cr += g * re[j] - h * im[j]
            ci += h * re[j] + g * im[j]
            r = a * g + c * h
            s = c * g - a * h
            triples.extend(
                ((i, j, r), (i, n + j, s), (n + i, j, s), (n + i, n + j, -r))
            )
        values[i] = a * cr + c * ci
        values[n + i] = c * cr - a * ci
        triples.extend(
            ((i, i, cr), (i, n + i, ci), (n + i, i, -ci), (n + i, n + i, cr))
        )
    residual = [F(a, D**3) + b for a, b in zip(values, load, strict=True)]
    for i, g in zip(bus, inj, strict=True):
        residual[i] -= g
    for j, k in enumerate(ctrl):
        triples.append((bus[k], 2 * n + j, -(D**2)))
    triples.append((len(residual), n + ref, D**2))
    residual.append(F(im[ref], D))
    for i, target in faces:
        k = len(residual)
        triples.extend(((k, i, 2 * re[i] * D), (k, i + n, 2 * im[i] * D)))
        residual.append(F(re[i] ** 2 + im[i] ** 2 - target**2, D**2))
    ii, jj, num = zip(*triples)
    return residual, (ii, jj, num)


def _jac(trip):
    i, j, v = trip
    return sp.csc_matrix(([x / D**2 for x in v], (i, j)))


def _propose(d, t, battery_pg, net, margin):
    """Fix interior controls or near-bound boxes. Choose responsive Q controls."""
    n, ng = len(d.Y), len(d.cost)
    bus = list(map(int, d.buses)) + list(map(int, d.buses + n))
    v = list(map(_snap, np.r_[d.z[t].real, d.z[t].imag]))
    lo = np.r_[d.pmin[t], d.qmin[t]]
    hi = np.r_[d.pmax[t], d.qmax[t]]
    old = np.r_[d.p[t], d.q[t]]
    inj = [F(_snap(a), D) for a in np.clip(old, lo, hi)]
    for i, a in zip(d.bat, battery_pg, strict=True):
        # Normalize numpy integer numerators before any Fraction operations.
        inj[i] = F(int(a.numerator), int(a.denominator))
        if not F(float(lo[i])) <= inj[i] <= F(float(hi[i])):
            raise ValueError("Fixed battery P outside its box")
    slack = np.minimum(old - lo, hi - old)
    slack[d.bat] = -1.0
    s = int(slack[:ng].argmax())
    if slack[s] <= 1e-5:
        raise ValueError("No balancing generator")
    ctrl = [s]
    mag = abs(d.z[t])
    targets = np.clip(mag, d.case["bus"][:, 12] + margin, d.case["bus"][:, 11] - margin)
    faces = [(i, _snap(a)) for i, a in enumerate(targets) if a != mag[i]]
    if faces:
        _, trip = _system(net, d.ref, v, bus, inj, ctrl, faces)
        j = _jac(trip)
        # Sensitivities of binding squared magnitudes to free Q setpoints.
        k = 2 * n + 1
        rhs = j[k:].T.toarray()
        choices = np.flatnonzero(slack[ng:] > 1e-4) + ng
        if len(choices) < len(faces):
            raise ValueError("Insufficient reactive controls")
        sens = splu(j[:k]).solve(rhs, trans="T")[[bus[i] for i in choices]].T
        _, _, piv = qr(sens, mode="economic", pivoting=True)
        ctrl.extend(choices[piv[: len(faces)]].tolist())
    for _ in range(6):
        f, trip = _system(net, d.ref, v, bus, inj, ctrl, faces)
        if max(map(abs, f)) < F(1, 10**19):
            return v, inj, ctrl, faces, f, trip
        step = splu(_jac(trip)).solve(-np.array(f, float))
        v = [a + _snap(b) for a, b in zip(v, step[: 2 * n], strict=True)]
        for i, b in zip(ctrl, step[2 * n :], strict=True):
            inj[i] += F(_snap(b), D)
    raise ValueError("Power flow refinement failed")


def _inverse(trip, proposal=None):
    """Exact upper bound on ||I-J B||∞ with bounded-width signed integer blocks."""
    i, j, values = trip
    n = max(i) + 1
    if proposal is None:
        proposal = splu(_jac(trip)).solve(np.eye(n))
    # B is an arbitrary witness. Nothing depends on the accuracy of SuperLU.
    a, b, step = 27, 31, 15
    scale = 1 << b
    raw = np.rint(proposal * scale)
    if not (raw.shape == (n, n) and n <= 2048 and np.max(abs(raw)) < 2**47):
        raise ValueError("Invalid inverse witness")
    B = raw.astype(np.int64, order="C")
    beta = F(int(abs(B).sum(axis=1).max()), scale)
    max_b = int(np.max(abs(B)))
    count = int(np.bincount(i).max())
    c = [(x << a) // D**2 for x in values]
    # Quantize each COO contribution, then compute their sum times 2^b B
    # minus 2^(a+b) I in radix 2^step. Repeated coordinates count separately.
    if max(map(abs, c)) >= 1 << (3 * step):
        raise ValueError("Jacobian entry out of range")
    R = None
    for shift in (2 * step, step, 0):
        mask = (1 << step) - 1
        digits = [x >> shift if R is None else (x >> shift) & mask for x in c]
        if count * max(map(abs, digits)) * max(1, max_b) >= 1 << 62:
            raise ValueError("Inverse product overflow risk")
        block = sp.csr_matrix((np.array(digits, np.int64), (i, j)), shape=(n, n))
        if R is None:
            R = block @ B
            R.flat[:: n + 1] -= 1 << (a + b - shift)
        else:
            if int(np.max(abs(R))) >= 1 << (62 - step):
                raise ValueError("Inverse shift overflow risk")
            R <<= step
            R += block @ B
    # Reduce before summation; add the omitted low bits conservatively.
    dr = int((abs(R) >> 12).sum(axis=1).max()) + n
    return beta, F(dr << 12, 1 << (a + b)) + count * beta / (1 << a)


def _ceil(x):
    return -((-x.numerator) // x.denominator)


def _network_bounds(d, v, e):
    """Check the entire voltage box of halfwidth e/D; no transcendentals."""
    n = len(v) // 2
    re, im = v[:n], v[n:]
    vmax = 0
    margin = D**2
    for r, s, bus in zip(re, im, d.case["bus"], strict=True):
        # Positive real voltage at all buses prevents angle wrap.
        lo, hi = _dyadic(bus[12]) + 2 * e, _dyadic(bus[11]) - 2 * e
        sq = r * r + s * s
        if not (r > e and 0 < lo < hi and lo * lo < sq < hi * hi):
            raise ValueError("Voltage bounds")
        vmax = max(vmax, hi + 2 * e)
        margin = min(margin, sq - lo * lo, hi * hi - sq)
    a = d.adm
    iface = set(d.iface.tolist())
    interface = spread = 0
    worst = F(0)
    angle_margin = F(10)
    for k, (i, j) in enumerate(zip(a.from_bus, a.to_bus, strict=True)):
        # Re/Im of z_i conj(z_j), allowing perturbations in both factors.
        dot = re[i] * re[j] + im[i] * im[j] - 4 * e * vmax
        cross = abs(im[i] * re[j] - re[i] * im[j]) + 4 * e * vmax
        if dot <= 0:
            raise ValueError("Angle quadrant")
        # atan(t) <= t - t^3/(3(1+t²)) for t >= 0 by integration.
        ratio = F(cross, dot)
        angle = ratio - ratio**3 / (3 * (1 + ratio**2))
        allowed = F(float(min(-d.angmin[k], d.angmax[k])))
        if angle >= allowed:
            raise ValueError("Angle bounds")
        angle_margin = min(angle_margin, allowed - angle)
        rate = F(float(d.rate[k]))
        limit = int(rate * D**3)
        for end, (u, w, y1, y2) in enumerate(
            ((i, j, a.yff[k], a.yft[k]), (j, i, a.ytt[k], a.ytf[k]))
        ):
            g, h = _dyadic(y1.real), _dyadic(y1.imag)
            f, b = _dyadic(y2.real), _dyadic(y2.imag)
            cr = g * re[u] - h * im[u] + f * re[w] - b * im[w]
            ci = h * re[u] + g * im[u] + b * re[w] + f * im[w]
            # |Δ(z_u conj(I_u))| <= 4 e vmax (|y1|_1+|y2|_1) / D³.
            ds = 4 * e * vmax * (abs(g) + abs(h) + abs(f) + abs(b))
            bound = limit - ds
            s2 = (re[u] ** 2 + im[u] ** 2) * (cr**2 + ci**2)
            if not (bound > 0 and s2 < bound**2):
                raise ValueError("Thermal bounds")
            if s2 * worst.denominator > worst.numerator * bound**2:
                worst = F(s2, bound**2)
            if end == 0 and k in iface:
                interface += re[u] * cr + im[u] * ci
                spread += ds
    if len(iface) != len(d.iface) or not iface <= set(range(len(a.from_bus))):
        raise ValueError("Interface indices")
    flow = F(abs(interface) + spread, D**3)
    if flow >= F(float(d.limit)):
        raise ValueError("Interface limit")
    return dict(
        voltage_squared_margin=float(F(margin, D**2)),
        angle_margin_rad=float(angle_margin),
        thermal_squared_ratio=float(worst),
        interface_abs_pu=float(flow),
    )


def _generation(d, t, inj, ctrl, err):
    cost = F(0)
    a = np.r_[d.pmin[t], d.qmin[t]]
    b = np.r_[d.pmax[t], d.qmax[t]]
    for i, (x, lo, hi) in enumerate(zip(inj, a, b, strict=True)):
        r = err if i in ctrl else F(0)
        if not (F(float(lo)) <= x - r <= x + r <= F(float(hi))):
            raise ValueError(f"Generator bound at {i}")
        if i < len(d.cost) and i not in d.bat:
            c2, c1, c0 = (F(float(v)) for v in d.cost[i])
            if c2 < 0:
                raise ValueError("Nonconvex generator cost")
            cost += max((c2 * p + c1) * p + c0 for p in (x - r, x + r))
    return cost


def hour(data, t, battery_pg):
    """Prove existence of one feasible dispatch, conditional on fixed battery P."""
    d = data
    if (
        not 0 <= t < d.T
        or len(battery_pg) != len(d.bat)
        or any(type(a) is not F for a in battery_pg)
    ):
        raise ValueError("Expected admitted hour and exact battery powers")
    net = _network(d, t)
    v, inj, ctrl, faces, f, trip = _propose(d, t, battery_pg, net, 1e-9)
    beta, defect = _inverse(trip)
    residual = max(map(abs, f))
    radius = max(2 * residual, F(1, D))
    contraction = defect + 4 * max(F(1), F(net[1], D)) * beta**2 * radius
    if residual + contraction * radius >= radius:
        raise ValueError("No contraction")
    e = _ceil(beta * radius * D)
    err = F(e, D)
    cost = _generation(d, t, inj, ctrl, err)
    bounds = _network_bounds(d, v, e)

    # Bound movement from the archived point, not just from the refined center.
    def movement(values, old):
        delta = max(
            abs(val - F(float(prev))) for val, prev in zip(values, old, strict=True)
        )
        return float(np.nextafter(float(delta + err), np.inf))

    n = len(d.cost)
    dv = movement((F(r, D) for r in v), np.r_[d.z[t].real, d.z[t].imag])
    return dict(
        upper=str(cost),
        t=int(t),
        residual=float(residual),
        inverse_norm=float(beta),
        defect=float(defect),
        contraction=float(contraction),
        coordinate_radius=float(err),
        voltage_rectangular_change_pu=dv,
        p_change_pu=movement(inj[:n], d.p[t]),
        q_change_pu=movement(inj[n:], d.q[t]),
        balancing_generator=int(ctrl[0]),
        reactive_controls=[int(i - len(d.cost)) for i in ctrl[1:]],
        voltage_faces=[int(i) for i, _ in faces],
        **bounds,
    )
