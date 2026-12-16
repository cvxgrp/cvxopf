"""Check original-coordinate joint witnesses, storage contact and the floor budget."""

import argparse
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
from statistics import median

from ...az_certificate import run as lab
from ...block_recovery.evidence import replay as prev
from ...device_substitution import fixed
from ...device_transfer import transfer
from .. import run, joint, contact

BOOK = Path(__file__).with_name("witnesses.json")


def compact(root):
    run.process(root, "verify")
    summary = lab.read(root / "summary.json")
    cases = []
    for ref in summary["cases"]:
        path = root / (ref["case"] + ".json")
        assert lab.digest(path) == ref["digest"]
        cases.append(lab.read(path)["data"])
    return dict(
        setup=lab.read(root / "setup.json"),
        summary=lab.digest(root / "summary.json"),
        cases=cases,
    )


def receipts(book):
    head = book["setup"]
    assert head["prior"] == run.PRIOR and head["seed"] == run.SEED
    setup = transfer.fingerprint(head)
    refs = []
    for d in book["cases"]:
        assert d["setup"] == setup
        digest = transfer.fingerprint(dict(data=d, digest=transfer.fingerprint(d)))
        refs.append(dict(case=d["result"]["case"], digest=digest))
    assert book["summary"] == transfer.fingerprint(dict(setup=setup, cases=refs))


def battery(part, v, record, old_g):
    """Independent signed-cost checks; no proposal, scalar search or cone balancing."""
    unit = part.blocks[0].unit
    S, cap, start, end, w = map(
        F,
        (
            unit.apparent_power_rating,
            unit.capacity,
            unit.initial_soc,
            unit.terminal_soc,
            unit.aging_weight,
        ),
    )
    assert (S, cap, start, end) == (10, 40, 20, 18)
    assert (
        all(b.unit == unit for b in part.blocks)
        and unit.terminal_constraint == "equality"
    )
    g = F(record["price"])
    assert v[:5] == [g, g, g, g, -g] and v[14:20] == [0] * 6
    assert not part.offset and not part.fee
    lower = prev.direct(part.graph, v)
    emitted, physical, lift, _ = part.mapping
    for r, s in zip(emitted, physical, strict=True):
        assert all(r.get(j, 0) == s.get(j, 0) for j in r.keys() | s.keys())
    assert lift.direction == list(map(F, part.graph["direction"]))
    terms = list(map(F, record["terms"]))
    assert sum(terms) == lower == F(record["lower"])

    P, Q = (list(map(F, record["point"][k])) for k in ("p", "q"))
    E = list(map(F, record["states"]))
    assert len(E) == 4 and E[0] == start and E[-1] == end
    assert all(0 <= x <= cap for x in E)
    primal = F(0)
    for t, (b, x, y, z) in enumerate(zip(part.blocks, P, Q, terms, strict=True)):
        assert E[t + 1] == E[t] - x and x * x + y * y <= S * S
        primal += w * abs(x) - b.p * x - b.q * y
        # The contribution must cover the support of the entire physical disk.
        net = b.p - g
        slope = max(F(0), net - w, -net - w)
        ceiling = (g * (end - start) if t == 0 else F(0)) - z
        assert ceiling >= 0 and ceiling**2 >= S**2 * (slope**2 + b.q**2)
    assert lower <= primal == F(record["feasible"])
    lo, hi = contact.envelope(part.blocks, g)
    old_lo, old_hi = contact.envelope(part.blocks, old_g)
    assert lower <= hi and lo <= primal and old_lo <= primal
    return terms, dict(
        gamma=g,
        prior_gamma=old_g,
        gap=primal - lower,
        min_gain=lo - old_hi,
        max_gain=hi - old_lo,
    )


def floor(x):
    return F((x * fixed.GRID).__floor__(), fixed.GRID)


def check_arm(K, pieces, hours, case, mode, a):
    y = list(map(F, a["eta"]))
    joint_lower = prev.direct(K, y)
    nominal = F(0)
    refs = {r["name"]: r for r in case["records"]}
    isolated = [h.network + h.endpoint for h in hours]
    total = [h.network for h in hours]
    old_battery = F(0)
    old_g = set()
    for t, h in enumerate(hours):
        old_battery += h.endpoint
        for b in h.blocks:
            z = F(refs[b.key]["canonical"]["lower"])
            isolated[t] += z
            if b.family == "storage":
                old_g.add(b.gamma)
                old_battery += z
    (old_price,) = old_g
    seen = set()
    for part in pieces:
        v = [y[i] for i in part.rows]
        if len(part.blocks) == 1:
            (block,) = part.blocks
            ref = refs[block.key]
            # The previous verifier accepts one device-hour, not a horizon.
            single = prev.combined.Part(
                block, part.graph, part.mapping, part.offset, part.fee, ()
            )
            raw, value = prev.physical(single, v, ref)
            assert value == F(ref["canonical"]["lower"])
            assert list(map(str, v)) == ref["canonical"]["eta"]
            total[int(block.key.split("/")[0])] += value
            nominal += raw
        else:
            terms, stats = battery(part, v, a["battery"], old_price)
            nominal += sum(terms)
            total = [x + z for x, z in zip(total, terms, strict=True)]
        for b in part.blocks:
            assert b.key not in seen
            seen.add(b.key)
    assert seen == set(refs) and len(refs) == len(case["records"])
    assert nominal == joint_lower == F(a["nominal"])
    L = sum(map(floor, total))
    old = sum(map(floor, isolated))
    assert 0 < L == F(a["lower"]) <= F(case["upper"])
    assert old == F(case["bounds"][mode])
    gain = sum(terms) - old_battery
    assert sum(total) - sum(isolated) == gain
    lost = sum(v - floor(v) for v in total) - sum(v - floor(v) for v in isolated)
    assert L - old == gain - lost and abs(lost) < F(3, fixed.GRID)
    return dict(
        stats,
        lower=L,
        raw_gain=gain,
        ac_gain=L - old,
        extra_floor=lost,
        ppm=10**6 * (F(case["upper"]) - L) / L,
    )


def verify_case(i, case, result, original):
    name = fixed.CASES[i]
    assert name == case["case"] == result["case"] and result["seed"] == run.SEED + i
    _, upper, hours = fixed.frozen(name, original)
    assert upper == F(result["upper"]) == F(case["upper"])
    K, pieces = joint.build(joint.unpriced(hours))
    assert transfer.fingerprint(K) == result["graph"] and K["shape"] == result["shape"]
    assert set(result["arms"]) == set(run.old.ARMS)
    stats = [
        check_arm(K, pieces, hours, case, k, result["arms"][k]) for k in run.old.ARMS
    ]
    assert stats[0] == stats[1]
    return stats[0]


def verify(book):
    archive, cases = run.inputs()
    receipts(book)
    stats = []
    for i, (case, d) in enumerate(zip(cases, book["cases"], strict=True)):
        s = verify_case(i, case, d["result"], archive[case["case"]])
        stats.append(s)
        print(
            case["case"],
            "price, abs change, contact gap, price gain min, raw gain, AC gain, ppm",
            float(s["gamma"]),
            float(abs(s["gamma"] - s["prior_gamma"])),
            *(float(s[k]) for k in ("gap", "min_gain", "raw_gain", "ac_gain", "ppm")),
        )
    print("ticks", Counter(r["ac_gain"] * fixed.GRID for r in stats))
    print(
        "median/max ppm",
        float(median(r["ppm"] for r in stats)),
        float(max(r["ppm"] for r in stats)),
    )
    return stats


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export-batch", type=int)
    n = p.parse_args().export_batch
    book = lab.read(BOOK) if n is None else compact(run.folder(n))
    verify(book)
    if n is not None:
        lab.publish(BOOK, book)
