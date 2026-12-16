"""Matched canonical recovery, layout control and physical transfer."""

from fractions import Fraction as F
from random import Random
from time import perf_counter_ns

from ..device_substitution import devices
from ..device_transfer import transfer
from . import canonical


def shuffle(graph, seed):
    """Relabel rows, columns, orthant and cones, preserving cone coordinates."""
    m, n = graph["shape"]
    rng = Random(seed)
    rows = rng.sample(range(m), m)
    cols = rng.sample(range(n), n)
    idx = {i: j for j, i in enumerate(rows)}
    out = dict(
        shape=[m, n],
        ptr=[0],
        cols=[],
        data=[],
        b=[graph["b"][i] for i in rows],
        direction=[graph["direction"][j] for j in cols],
        nonneg=[idx[i] for i in graph["nonneg"]],
        soc=[],
    )
    for i in rows:
        for pos in range(graph["ptr"][i], graph["ptr"][i + 1]):
            out["cols"].append(cols.index(graph["cols"][pos]))
            out["data"].append(graph["data"][pos])
        out["ptr"].append(len(out["cols"]))
    rng.shuffle(out["nonneg"])
    for i, j, k in graph["soc"]:
        tails = [idx[j], idx[k]]
        rng.shuffle(tails)
        out["soc"].append([idx[i], *tails])
    rng.shuffle(out["soc"])
    return out, idx


def one(block, graph_id, seed):
    (_, _, graph), mapping, offset, fee = devices.model(block)
    if transfer.fingerprint(graph) != graph_id:
        raise ValueError("different support lift")
    start = perf_counter_ns()
    y, work = canonical.recover(graph)
    elapsed = perf_counter_ns() - start
    changed, idx = shuffle(graph, seed)
    candidate, _ = canonical.recover(changed)
    alt = [candidate[idx[i]] for i in range(len(y))]
    records = []
    for multipliers in (y, alt):
        checked = transfer.bound(graph, mapping, multipliers)
        assert checked["stationarity"] == "0" and checked["residual_inf"] == 0
        assert not any(
            transfer.residual(mapping[0], graph["direction"], multipliers)[1]
        )
        records.append(
            dict(
                eta=list(map(str, multipliers)),
                nominal=checked["nominal"],
                transfer=checked["transfer"],
                lower=str(F(checked["lower"]) + offset - fee),
            )
        )
    assert records[0]["nominal"] == records[1]["nominal"]
    return dict(
        name=block.key,
        graph=graph_id,
        offset=str(offset),
        conversion=str(fee),
        seed=seed,
        canonical=records[0],
        permuted=records[1],
        work=work,
    ), elapsed
