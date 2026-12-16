"""Direct replay and a posteriori persistence diagnostics, without any search."""

import argparse
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

from ...az_certificate import run as lab
from ...device_transfer import transfer
from ...inventory_changes.evidence.replay import compact
from ...inventory_recovery.contact import root, GRID
from .. import cases, physical, run

BOOK = Path(__file__).with_name("witnesses.json.gz")


def relaxed(a, state):
    """Enclose every relaxed E in the selected span at the exact optimal price.

    Every real power response decreases weakly with price. Whether the
    fitted price is high or low, the forward and backward paths bracket
    the true relaxed path. Include rounding from both directions.
    """
    S, cap, initial, final, w = physical.params(a)
    chosen = abs(state["insert"])
    cuts = state["cuts"]
    edge = [0, *map(abs, cuts), len(a.p)]
    val = [initial, *(cap if k > 0 else F(0) for k in cuts), final]
    m = next(i for i, j in enumerate(edge[1:]) if chosen < j)
    i, j = edge[m : m + 2]
    g = F(state["prices"][m])
    p = []
    for t in range(i, j):
        x = F(a.p[t]) - g
        v = max(0, abs(x) - w)
        r = S * S * v * v / (v * v + F(a.q[t]) ** 2)
        z = root(r)
        assert z * z <= r < (z + F(1, GRID)) ** 2
        p.append(z if x >= 0 else -z)
    f, b = val[m], val[m + 1] + sum(p)
    out = {}
    for t, x in enumerate(p[:-1], i + 1):
        f -= x
        b -= x
        e1, e2 = F(t - i, GRID), F(j - t, GRID)
        out[t] = (min(f - e1, b - e2), max(f + e1, b + e2))
    return out


def rank(a, state):
    """Compare to zero and to every other violation of the same side."""
    box = relaxed(a, state)
    if state["insert"] > 0:
        cap = F(a.ideal.capacity)
        violation = {k: (x - cap, y - cap) for k, (x, y) in box.items()}
    else:
        violation = {k: (-y, -x) for k, (x, y) in box.items()}
    lo, hi = violation.pop(abs(state["insert"]))
    if lo > max([F(0), *(y for x, y in violation.values())]):
        return "strict_max"
    if hi < max([F(0), *(x for x, y in violation.values())]):
        return "not_max"
    return "ambiguous"


def verify(book):
    if not __debug__:
        raise ValueError("assertions required")
    assert all(lab.raw(book["setup"][k]) == lab.raw(v) for k, v in run.config().items())
    identity = transfer.fingerprint(book["setup"])
    refs = []
    rows = {}
    for i, (spec, d) in enumerate(zip(cases.inputs(), book["cases"], strict=True)):
        a, h, shuffle = spec
        assert d["setup"] == identity and d["name"] == a.name
        digest = transfer.fingerprint(dict(data=d, digest=transfer.fingerprint(d)))
        refs.append(dict(case=a.name, digest=digest))
        result = d["result"]
        status, gap, margins = run.check(spec, cases.SEED + i, result)
        counts = Counter(rank(a, s) for s in result["path"] if s["insert"])
        print(
            a.name,
            status,
            dict(counts),
            "release slack:",
            list(map(float, margins)),
            "gap:",
            None if gap is None else float(gap),
            flush=True,
        )
        rows[a.name] = (status, counts, margins, gap)
    assert book["summary"] == transfer.fingerprint(dict(setup=identity, cases=refs))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-batch", type=int)
    batch = parser.parse_args().export_batch
    book = lab.read(BOOK) if batch is None else compact(run.folder(batch))
    verify(book)
    if batch is not None:
        lab.publish(BOOK, book)
