"""Stationary duals for the native one-hour ideal battery lift, in exact arithmetic."""

from fractions import Fraction as F

from ..device_substitution import devices, fixed
from ..device_transfer import transfer


MODES = ("disk", "stationary", "inventory", "joint")


def balance(y, rating):
    """Minimize the two square constants plus the shared disk intercept."""
    lam = fixed.proof.root((y[12] ** 2 + y[15] ** 2) / rating**2)
    y[4] = lam
    for i in (10, 13):
        v = y[i + 2] ** 2 / lam if lam else F(0)
        y[i : i + 2] = (lam + v) / 2, (lam - v) / 2


def proposal(saved, a, q, weight, rating, mode):
    if mode not in MODES or rating <= 0 or weight <= 0:
        raise ValueError("bad storage rule, cost or rating")
    y = saved.copy()
    if mode != "disk":
        if mode != "stationary":
            y[5] = y[6] = F(0)
        # Equalities: initial inventory, dynamics, real and reactive exports.
        nu = y[5] - y[6]
        y[:4] = nu, nu, a, q
        s = a if mode == "joint" else saved[7] - saved[8]
        s = min(weight, max(-weight, s))
        y[7:10] = (weight + s) / 2, (weight - s) / 2, F(1)
        y[12], y[15] = -(a - nu - s) / 2, -q / 2
    balance(y, rating)
    return y


def check_layout(block, K, mapping):
    """Bind row signs, units and order in both models before changing any prices."""
    emitted, physical, lift, _ = mapping
    unit = block.unit
    rating, capacity, initial, weight = map(
        F,
        (
            unit.apparent_power_rating,
            unit.capacity,
            unit.initial_soc,
            unit.aging_weight,
        ),
    )
    a, q = F(float(block.p - block.gamma)), block.q
    expected = [
        {7: -1, -1: initial},
        {4: -1, 7: 1, 8: -1},
        {0: -1, 4: 1},
        {1: -1, 6: 1},
        {3: -1, 5: -1, -1: rating**2},
        {8: 1},
        {8: -1, -1: capacity},
        {9: 1, 4: -1},
        {9: 1, 4: 1},
        {2: 1, 9: -weight},
        {3: 1, -1: 1},
        {3: 1, -1: -1},
        {4: 2},
        {5: 1, -1: 1},
        {5: 1, -1: -1},
        {6: 2},
    ]

    def clean(rows):
        return [{j: v for j, v in row.items() if v} for row in rows]

    direction = [a, q, -1] + [0] * 7
    if (
        block.family != "storage"
        or not isinstance(unit, devices.Storage) or unit.has_losses
        or not rating <= initial <= capacity - rating
        or K["shape"] != [16, 10]
        or K["nonneg"] != list(range(4, 10))
        or K["soc"] != [[10, 11, 12], [13, 14, 15]]
        or list(map(F, K["direction"])) != direction
        or lift.direction != direction
        or clean(emitted) != expected
        or clean(physical) != expected
    ):
        raise ValueError("unexpected one-hour storage lift")
    return a, q, weight, rating


def compare(block, prior, control):
    (_, _, K), mapping, offset, conversion = devices.model(block)
    if (
        prior["name"] != block.key
        or prior["graph"] != transfer.fingerprint(K)
        or offset
    ):
        raise ValueError("wrong saved battery graph")
    a, q, w, S = check_layout(block, K, mapping)
    p = block.p - block.gamma
    assert conversion == S * abs(a - p)
    saved = list(map(F, prior["eta"]))
    before = transfer.bound(K, mapping, saved)
    old = F(before["lower"]) - conversion
    assert old == F(prior["lower"])
    out = dict(
        name=block.key,
        old=str(old),
        reference=str(control),
        conversion=str(conversion),
        old_charge=before["stationarity"],
    )
    for mode in MODES:
        y = proposal(saved, a, q, w, S, mode)
        after = transfer.bound(K, mapping, y)
        for rows, direction in (
            (mapping[0], K["direction"]),
            (mapping[1], mapping[2].direction),
        ):
            _, res = transfer.residual(rows, direction, y)
            if mode == "disk":
                _, expected = transfer.residual(rows, direction, saved)
                expected[3] = expected[5] = 0
                assert res == expected
            else:
                assert not any(res)
        assert after["transfer"] == before["transfer"] == "0"
        delta = F(before["stationarity"]) - F(after["stationarity"])
        nominal = F(after["nominal"]) - F(before["nominal"])
        lower = F(after["lower"]) - conversion
        assert lower - old == delta + nominal
        # The independently rounded analytical control need not order the witnesses.
        assert lower <= 0 and lower**2 >= S**2 * (max(F(0), abs(p) - w) ** 2 + q**2)
        assert lower <= control + S * F(1, 2**72)
        if mode == "joint":
            assert control - lower <= S**2 * F(1, 2**72) + 2 * conversion
        out[mode] = dict(
            eta=list(map(str, y)),
            lower=str(lower),
            charge_gain=str(delta),
            nominal_gain=str(nominal),
        )
    return out
