"""Restore square-column stationarity on a checked, priced generator lift."""

from fractions import Fraction as F

from ..device_transfer import transfer

MODES = ("minimal", "boundary")


def coordinates(u, v, d, target, mode):
    """Fix the sum; change the difference minimally or move to the boundary."""
    if u < 0 or v < 0 or u * v < d * d or target <= 0 or mode not in MODES:
        raise ValueError("invalid cone, price or recovery mode")
    floor = d * d / target
    new_v = max(v, floor) if mode == "minimal" else floor
    return (target + new_v) / 2, (target - new_v) / 2


def check_layout(K, mapping):
    """Only accept the known one-hour scalar quadratic lift, in both graphs."""
    emitted, physical, lift, _ = mapping
    if (
        K["shape"] != [10, 6]
        or K["soc"] != [[7, 8, 9]]
        or K["nonneg"] != [2, 3, 4, 5, 6]
    ):
        raise ValueError("unexpected generator lift")
    c = -physical[6][5]
    for rows, w in ((emitted, K["direction"]), (physical, lift.direction)):
        if (
            w[5] != 0
            or rows[6][2] != 1
            or c <= 0
            or [r.get(5, 0) for r in rows] != [0] * 6 + [-c, 1, 1, 0]
            or rows[7] != {5: 1, -1: 1}
            or rows[8] != {5: 1, -1: -1}
            or rows[9].get(3) != 200
        ):
            raise ValueError("wrong priced square")
    return F(c)


def compare(problem, record, control):
    (_, _, K), mapping, offset, conversion = problem
    if transfer.fingerprint(K) != record["graph"]:
        raise ValueError("different generator graph")
    c = check_layout(K, mapping)
    original = list(map(F, record["eta"]))
    before = transfer.bound(K, mapping, original)
    old = F(before["lower"]) + offset - conversion
    assert old == F(record["lower"]) <= control
    a, b, d = original[7:]
    u, v = a + b, a - b
    target = c * original[6]
    out = dict(
        name=record["name"],
        old=str(old),
        reference=str(control),
        residual=str(u - target),
        old_charge=before["stationarity"],
    )
    for mode in MODES:
        x, y = coordinates(u, v, d, target, mode)
        dual = original.copy()
        dual[7:9] = x, y
        after = transfer.bound(K, mapping, dual)
        for rows, w in (
            (mapping[0], K["direction"]),
            (mapping[1], mapping[2].direction),
        ):
            _, r = transfer.residual(rows, w, original)
            _, s = transfer.residual(rows, w, dual)
            assert r[5] == u - target and s[5] == 0 and r[:5] == s[:5]
        assert before["transfer"] == after["transfer"]
        gain = F(before["stationarity"]) - F(after["stationarity"])
        nominal = v - (x - y)
        lower = F(after["lower"]) + offset - conversion
        assert lower <= control and lower - old == gain + nominal
        out[mode] = dict(
            ab=[str(x), str(y)],
            lower=str(lower),
            charge_gain=str(gain),
            nominal_gain=str(nominal),
        )
    assert F(out["boundary"]["lower"]) - F(out["minimal"]["lower"]) == max(
        F(0), v - d * d / target
    )
    return out
