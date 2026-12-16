"""Reconstruction tests for sparse dual splitting; no numerical optimizers."""

from fractions import Fraction as F

import pytest

from experiments.opf_splitting.block_recovery import run, split
from experiments.opf_splitting.canonical_recovery import compare
from experiments.opf_splitting.canonical_recovery.test_canonical import graph


@pytest.mark.parametrize("cap", [False, True])
def test_coupling(cap):
    # z=x+y+3. Removing the priced output is OK. Cutting x+y<=1 is not.
    A = [[-1, 1, 1], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]
    b = [3, 0, 2, 0, 2]
    if cap:
        A.append([0, -1, -1])
        b.append(1)
    K = graph(A, b, [2, 0, 0], list(range(1, len(b))), [])
    for alt in (K, compare.shuffle(K, 11)[0]):
        y, d = split.recover(alt)
        assert split.check(alt, y) == (-8 if cap else -14)
        assert d["stages"][-1]["blocks"] == (1 if cap else 2)


def test_chained_price_and_soc():
    # sup z = 2x+5-t with t>=x², two intervening equalities.
    K = graph(
        [[-1, 1, 0, 0], [0, -1, 2, -1], [0, 0, 0, 1], [0, 0, 0, 1], [0, 0, 2, 0]],
        [2, 3, 1, -1, 0],
        [1, 0, 0, 0],
        [],
        [[2, 3, 4]],
    )
    y, d = split.recover(K)
    assert [a["fixed"] for a in d["stages"]] == [1, 1, 0]
    assert split.check(K, y) == -6 and d["sizes"] == {"3x2": 1}


def test_constant_rows():
    K = graph([[0], [0], [0], [0]], [0, 5, 3, 4], [0], [], [[1, 2, 3]])
    y, work = split.recover(K)
    assert split.check(K, y) == 0 and work["stages"][0]["blocks"] == 2
    for k, value in ((0, 1), (1, 4)):
        with pytest.raises(ValueError):
            split.recover(dict(K, b=K["b"][:k] + [value] + K["b"][k + 1 :]))


@pytest.mark.parametrize(
    "K",
    [
        graph([[1, 1]], [0], [1, 2], [], []),
        graph([[1]], [0], [1], [0], []),
        graph([[0]], [0], [1], [], []),
        graph([[1], [1], [2]], [1, -1, 0], [1], [1], [[0, 1, 2]]),
        graph([[1]] * 9, [0] * 9, [-1], list(range(9)), []),
    ],
)
def test_reject(K):
    with pytest.raises(split.Unsupported):
        split.recover(K)


def test_singleton_inequality():
    K = graph([[3]], [4], [-2], [0], [])
    y, d = split.recover(K)
    assert y == [F(2, 3)] and split.check(K, y) == F(-8, 3) and not d["sizes"]
    with pytest.raises(ValueError):
        split.check(K, [F(0)])


def test_resume(tmp_path, monkeypatch):
    root = tmp_path / "batch"
    cases = [dict(case=n, bounds={"canonical": "1"}) for n in "ab"]
    monkeypatch.setattr(run.fixed, "CASES", "ab")
    monkeypatch.setattr(run, "inputs", lambda: (dict.fromkeys("ab"), cases))
    header = dict(
        prior=[*run.single.PRIOR, run.PIN], revision="", local="", start="", seed=1
    )
    monkeypatch.setattr(run, "metadata", header.copy)
    calls = []

    def fake(c, *rest):
        calls.append(c["case"])
        if len(calls) in (2, 3):
            raise KeyboardInterrupt
        return dict(
            case=c["case"],
            shape=[],
            arms=dict(canonical=dict(lower="1", work=dict(stages=[]))),
        ), len(calls)

    monkeypatch.setattr(run, "calculate", fake)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    first = run.lab.digest(root / "a.json")
    assert not (root / "summary.json").exists()
    header.update(seed=2)
    with pytest.raises(ValueError):
        run.process(root, "resume")
    header.update(seed=1)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "resume")
    run.process(root, "resume")
    run.process(root, "resume")
    assert first == run.lab.digest(root / "a.json") and calls == list("abbb")
    run.process(root, "verify")
    assert calls == list("abbbab")
