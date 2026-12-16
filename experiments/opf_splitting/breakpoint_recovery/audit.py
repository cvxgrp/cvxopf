"""Independent finite-step and endpoint checks in physical coordinates."""

from fractions import Fraction as F

from ..device_transfer import transfer
from ..inventory_changes import cases, run as baseline
from ..inventory_changes.evidence import replay
from ..inventory_recovery.contact import GRID, root
from . import adaptive

PROBE_TOL = F(1, 10**27)
BOUNDS = {"1L": 14, "1U": 17, "2L": 15, "2U": 18}


def encode(trace, idx):
    """Restore original physical positions only after canonical recovery."""
    names = {idx[row]: name for name, row in BOUNDS.items()}
    return [
        dict(
            g=[str(state["prices"][idx[i]]) for i in (1, 2, 3)],
            lower=str(state["lower"]),
            probes={names[k]: str(v) for k, v in state["probes"].items()},
            selected=None if state["selected"] is None else names[state["selected"]],
        )
        for state in trace
    ]


def physical(a, g, value):
    """Enclose the true dual function at these prices, not its derivative."""
    S, cap, initial, final, w = map(
        F,
        (
            a.ideal.apparent_power_rating,
            a.ideal.capacity,
            a.ideal.initial_soc,
            a.ideal.terminal_soc,
            a.ideal.aging_weight,
        ),
    )
    upper = final * g[-1] - initial * g[0]
    upper -= cap * sum(max(0, v - u) for u, v in zip(g, g[1:]))
    for p, q, t in zip(map(F, a.p), map(F, a.q), g, strict=True):
        h = max(0, abs(p - t) - w)
        d = S**2 * (h**2 + q**2)
        z = root(d)
        assert z * z <= d < (z + F(1, GRID)) ** 2
        upper -= z
    assert upper - PROBE_TOL <= value <= upper
    return upper - F(3, GRID), upper


def signed(g):
    return {
        str(i) + ("U" if x < y else "L")
        for i, (x, y) in enumerate(zip(g, g[1:]), 1)
        if x != y
    }


def decisions(a, arm, pattern):
    active = set()
    previous = None
    count = 0
    path = arm["trace"]
    assert 1 <= len(path) <= 3
    for n, state in enumerate(path):
        g = list(map(F, state["g"]))
        assert signed(g) == active
        value = F(state["lower"])
        if previous is not None:
            assert value > previous
        lo, hi = physical(a, g, value)
        edges = sorted([0, *(int(k[0]) for k in active), 3])
        available = [k for k in BOUNDS if int(k[0]) not in edges]
        assert set(available) == set(state["probes"])
        chosen = None
        best = value
        for k in available:
            t = int(k[0])
            start = max(i for i in edges if i < t)
            end = min(i for i in edges if i > t)
            trial = g.copy()
            h = adaptive.STEP if k[1] == "U" else -adaptive.STEP
            for i in range(start, end):
                trial[i] += -h if i < t else h
            assert signed(trial) == active | {k}
            v = F(state["probes"][k])
            p, q = physical(a, trial, v)
            # Disjoint enclosures must confirm the strict sign, even for weak.
            assert (p > hi and v > value) or (q < lo and v < value)
            count += 1
            if v > best:
                best, chosen = v, k
        assert state["selected"] == chosen
        assert (chosen is None) == (n == len(path) - 1)
        if chosen is not None:
            active.add(chosen)
        previous = value
    assert active == {f"{i}{s}" for i, s in enumerate(pattern, 1) if s in "UL"}
    assert path[-1]["g"] == arm["full"]["eta"][1:4]
    assert path[-1]["lower"] == arm["full"]["lower"]
    work = arm["work"]
    assert (work["cuts"], work["faces"], work["spans"], work["probes"]) == (
        len(active),
        len(path),
        1 + 2 * len(active),
        count,
    )
    assert work["local_calls"] > 0 and work["samples"] > 0


def check(a, row, ref, i):
    """Require independent physical proof, then compare against the frozen reference."""
    K = cases.graph(a)
    assert row["name"] == a.name and row["seed"] == baseline.SEED + i
    assert row["graph"] == ref["graph"] == transfer.fingerprint(K)
    domain, L, U, B, _ = replay.verify_case(a, ref, i)
    assert "?" not in domain
    for mode in baseline.LAYOUTS:
        arm = row[mode]
        low, high = replay.bounds(a, K, arm["full"], False)
        assert max(L, low) <= min(U, high)
        status = replay.classify(a, arm["full"]["point"], high - low)
        assert status == domain
        decisions(a, arm, status)
        assert F(arm["trace"][0]["lower"]) == B
    assert row["original"]["trace"] == row["permuted"]["trace"]
    assert row["original"]["full"] == row["permuted"]["full"]
    return domain
