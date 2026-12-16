"""Reproduce the old graph-only outcomes before interpreting longer chains."""

from fractions import Fraction as F

from experiments.opf_splitting.breakpoint_recovery import adaptive, run
from experiments.opf_splitting.breakpoint_recovery.audit import BOUNDS
from experiments.opf_splitting.breakpoint_recovery.evidence import replay
from experiments.opf_splitting.long_breakpoints import cases, search


def test_prior_searches():
    assert (
        run.lab.digest(replay.BOOK)
        == "e1c36d684ca06b0c58ed6fe18ba6ee94b0b63b977724375ae9319e22b192a0b7"
    )
    book = run.lab.read(replay.BOOK)
    signs = {k: int(k[0]) * (1 if k[1] == "U" else -1) for k in BOUNDS}
    signs[None] = None
    for a, d in zip(run.baseline.inputs(), book["cases"], strict=True):
        ref = d["result"]["original"]
        graph = cases.graph(a)
        y, path, work, stop = search.recover(graph, adaptive.STEP)
        assert stop == "candidate" and y == list(map(F, ref["full"]["eta"]))
        assert not work["releases"]
        assert work["samples"] == ref["work"]["samples"]
        for state, old in zip(path, ref["trace"], strict=True):
            assert state["insert"] == signs[old["selected"]]
            edges = [0, *map(abs, state["cuts"]), 3]
            assert [
                p
                for p, i, j in zip(state["prices"], edges, edges[1:])
                for _ in range(i, j)
            ] == old["g"]
