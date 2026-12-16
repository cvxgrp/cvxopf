"""Replay both duals and certify each contact without fitting inventory prices."""

import argparse
from dataclasses import asdict
from fractions import Fraction as F
from pathlib import Path

from ...az_certificate import run as lab
from ...device_transfer import transfer
from ...inventory_recovery.contact import GRID, root
from .. import cases, check, run

BOOK = Path(__file__).with_name("witnesses.json")


def slope(x, S, q):
    """Enclose |q|x / sqrt(S²−x²) using rational endpoints."""
    assert abs(x) < S
    r = S * S - x * x
    d = root(r)
    assert d > 0 and d * d <= r < (d + F(1, GRID)) ** 2
    return sorted((abs(q) * x / d, abs(q) * x / (d + F(1, GRID))))


def classify(a, point, gap):
    """Bound every optimal price by local curvature then use the signs of the jumps."""
    S, cap, w = map(
        F, (a.ideal.apparent_power_rating, a.ideal.capacity, a.ideal.aging_weight)
    )
    ranges = []
    radii = []
    for p, q, x in zip(map(F, a.p), map(F, a.q), map(F, point["p"]), strict=True):
        # Strong convexity of -|q| sqrt(S²-P²) on [-S,S].
        radius = root(2 * gap * S / abs(q)) + F(1, GRID)
        assert radius * radius * abs(q) >= 2 * gap * S
        radii.append(radius)
        lo, hi = x - radius, x + radius
        minimum = p - slope(hi, S, q)[1] - (w if hi >= 0 else -w)
        maximum = p - slope(lo, S, q)[0] + (w if lo <= 0 else -w)
        assert minimum <= maximum
        ranges.append((minimum, maximum))

    status = ""
    for i, z in enumerate(map(F, point["energy"][1:3])):
        r = radii[0 if i == 0 else -1]  # E1=E0−P0 and E2=E3+P2
        before, after = ranges[i : i + 2]
        if r < z < cap - r:
            assert max(before[0], after[0]) <= min(before[1], after[1])
            status += "I"
        elif after[0] > before[1]:
            assert cap - z <= r
            status += "U"
        elif after[1] < before[0]:
            assert z <= r
            status += "L"
        elif a.name == "weak" and i == 0:
            # check.reference verifies the exact trajectory and a zero-jump price.
            assert cap - z <= r and all(lo <= 10 <= hi for lo, hi in ranges)
            status += "W"
        else:
            status += "?"
    return status


def bounds(a, K, r, relaxed):
    y = list(map(F, r["eta"]))
    transfer.check_cone(K, y)
    value, residual = transfer.residual(transfer.rows(K), K["direction"], y)
    assert not any(residual) and -value == F(r["lower"])
    S, cap, start, end, w = map(
        F,
        (
            a.ideal.apparent_power_rating,
            a.ideal.capacity,
            a.ideal.initial_soc,
            a.ideal.terminal_soc,
            a.ideal.aging_weight,
        ),
    )
    point = r["point"]
    E = list(map(F, point["energy"]))
    assert len(E) == 4 and E[0] == start and E[-1] == end
    g = y[1:4]
    assert y[0] == g[0] and y[4] == -g[-1]
    if relaxed:
        assert g[0] == g[1] == g[2] and not any(y[14:20])
    else:
        assert all(0 <= v <= cap for v in E)
        check.reference(a, E, g)

    # Prove a physical bound directly, including the inventory price jumps.
    physical = (
        g[-1] * end - g[0] * start + cap * sum(min(0, x - z) for x, z in zip(g, g[1:]))
    )
    objective = F(0)
    for i, (x, z, p, q) in enumerate(
        zip(
            map(F, point["p"]),
            map(F, point["q"]),
            map(F, a.p),
            map(F, a.q),
            strict=True,
        )
    ):
        assert x == E[i] - E[i + 1] and x * x + z * z <= S * S
        objective += w * abs(x) - p * x - q * z
        h = max(F(0), abs(p - g[i]) - w)
        disk = S * S * y[11 + i]
        for head, tail, _ in K["soc"][i::3]:
            disk += y[head] - y[tail]
        assert disk >= 0 and disk**2 >= S * S * (h * h + q * q)
        physical -= disk
    assert objective == F(r["upper"]) and -value == physical
    assert 0 <= objective + value <= check.GAP
    return -value, objective


def verify_case(a, r, index):
    assert r["name"] == a.name and r["seed"] == run.SEED + index
    assert lab.raw(r["inputs"]) == lab.raw(asdict(a))
    K = cases.graph(a)
    assert transfer.fingerprint(K) == r["graph"]
    result = []
    for mode in run.LAYOUTS:
        arm = r[mode]
        assert arm["work"]["faces"] == 9
        L, U = bounds(a, K, arm["full"], False)
        B, C = bounds(a, K, arm["constant"], True)
        assert L >= B
        status = classify(a, arm["full"]["point"], U - L)
        g = list(map(F, arm["full"]["eta"][1:4]))
        for i, state in enumerate(status):
            change = g[i + 1] - g[i]
            if state == "I":
                assert change == 0
            if state == "U":
                assert change > 0
            if state == "L":
                assert change < 0
        result.append((status, L, U, B, C))
    one, two = result
    assert one[0] == two[0]
    for i in (1, 3):
        assert max(one[i], two[i]) <= min(one[i + 1], two[i + 1])
    return one


def compact(root):
    summary = lab.read(root / "summary.json")
    assert summary["setup"] == lab.digest(root / "setup.json")
    rows = []
    for ref in summary["cases"]:
        path = root / (ref["case"] + ".json")
        assert lab.digest(path) == ref["digest"]
        d = lab.read(path)
        assert d["digest"] == transfer.fingerprint(d["data"])
        rows.append(d["data"])
    return dict(
        setup=lab.read(root / "setup.json"),
        summary=lab.digest(root / "summary.json"),
        cases=rows,
    )


def verify(book):
    assert all(book["setup"][k] == v for k, v in run.config().items())
    setup = transfer.fingerprint(book["setup"])
    refs = []
    rows = []
    for i, (a, d) in enumerate(zip(run.inputs(), book["cases"], strict=True)):
        assert d["setup"] == setup
        digest = transfer.fingerprint(dict(data=d, digest=transfer.fingerprint(d)))
        refs.append(dict(case=a.name, digest=digest))
        r = d["result"]
        status, L, U, B, C = verify_case(a, r, i)
        print(
            a.name,
            status,
            "certified gain range",
            float(L - C),
            float(U - B),
            "gaps",
            float(U - L),
            float(C - B),
        )
        rows.append((status, L, U, B, C))
    assert book["summary"] == transfer.fingerprint(dict(setup=setup, cases=refs))
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export-batch", type=int)
    batch = p.parse_args().export_batch
    book = lab.read(BOOK) if batch is None else compact(run.folder(batch))
    verify(book)
    if batch is not None:
        lab.publish(BOOK, book)
