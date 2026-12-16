"""Recover joint stationarity for the CVXPY P/Q capability disk."""

from fractions import Fraction as F

from ..device_substitution import devices, fixed
from ..device_transfer import transfer
from ..square_stationarity import recover as square

MODES = ("boundary", "minimal", "balanced")
CHANGED = (4, 6, 7, 9, 10)


def check_layout(K, mapping, radius2):
    emitted, physical, L, _ = mapping
    if (
        radius2 <= 0
        or K["shape"] != [12, 7]
        or K["nonneg"] != [2, 3, 4, 5]
        or K["soc"] != [[6, 7, 8], [9, 10, 11]]
        or L.bounds[4:6] != [(0, radius2)] * 2
    ):
        raise ValueError("unexpected renewable graph")
    for rows, w in ((emitted, K["direction"]), (physical, L.direction)):
        if rows[4] != {4: -1, 5: -1, -1: radius2}:
            raise ValueError("wrong disk intercept or coefficients")
        for i, z, power in ((6, 4, 3), (9, 5, 6)):
            col = [-int(j == 4) + int(j in (i, i + 1)) for j in range(12)]
            if (
                w[z]
                or [r.get(z, 0) for r in rows] != col
                or rows[i] != {z: 1, -1: 1}
                or rows[i + 1] != {z: 1, -1: -1}
                or {k: v for k, v in rows[i + 2].items() if v} != {power: 2}
            ):
                raise ValueError("wrong P/Q square")


def stationary(y, radius2, mode):
    """Keep both cone tails. Adjust at most the shared price and two head pairs."""
    if mode not in MODES or radius2 <= 0 or y[4] <= 0:
        raise ValueError("need positive saved disk price, rating and known mode")
    out = y.copy()
    if mode == "balanced":
        out[4] = fixed.proof.root((y[8] ** 2 + y[11] ** 2) / radius2)
    for i in (6, 9):
        a, b, d = y[i : i + 3]
        if not out[4]:  # balanced limit when both tails vanish
            out[i : i + 2] = F(0), F(0)
        else:
            rule = "minimal" if mode == "minimal" else "boundary"
            out[i : i + 2] = square.coordinates(a + b, a - b, d, out[4], rule)
    return out


def compare(block, prior, control):
    (_, _, K), mapping, offset, conversion = devices.model(block)
    if (
        block.key != prior["name"]
        or block.family != "nondispatchable"
        or transfer.fingerprint(K) != prior["graph"]
        or offset
        or conversion
    ):
        raise ValueError("wrong renewable witness")
    r2 = F(block.unit.apparent_power_rating) ** 2
    check_layout(K, mapping, r2)
    y = list(map(F, prior["eta"]))
    before = transfer.bound(K, mapping, y)
    assert F(before["lower"]) == F(prior["lower"]) <= control
    err = [y[i] + y[i + 1] - y[4] for i in (6, 9)]
    out = dict(
        name=block.key,
        old=prior["lower"],
        reference=str(control),
        residual=list(map(str, err)),
        old_charge=before["stationarity"],
    )
    for mode in MODES:
        z = stationary(y, r2, mode)
        after = transfer.bound(K, mapping, z)
        for rows, w in (
            (mapping[0], K["direction"]),
            (mapping[1], mapping[2].direction),
        ):
            _, r = transfer.residual(rows, w, y)
            _, s = transfer.residual(rows, w, z)
            assert r[4:6] == err and s == r[:4] + [0, 0] + r[6:]
        assert before["transfer"] == after["transfer"]
        gain = F(before["stationarity"]) - F(after["stationarity"])
        disk = (y[4] - z[4]) * r2
        cones = sum(y[i] - y[i + 1] - z[i] + z[i + 1] for i in (6, 9))
        lower = F(after["lower"])
        assert lower <= control and lower - F(prior["lower"]) == gain + disk + cones
        out[mode] = dict(
            dual=[str(z[j]) for j in CHANGED],
            lower=str(lower),
            charge_gain=str(gain),
            disk_gain=str(disk),
            cone_gain=str(cones),
        )
    return out
