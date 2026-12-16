"""Controls where the support is known without AC/device data."""

from fractions import Fraction as F

import pytest

from experiments.opf_splitting.canonical_recovery import canonical, compare, run


def graph(rows, b, w, pos, soc):
    ptr = [0]
    cols = []
    data = []
    for row in rows:
        for j, a in enumerate(row):
            if a:
                cols.append(j)
                data.append(a)
        ptr.append(len(cols))
    return dict(
        ptr=ptr,
        cols=cols,
        data=data,
        b=b,
        direction=w,
        nonneg=pos,
        soc=soc,
        shape=[len(b), len(w)],
    )


def check(graph):
    y, _ = canonical.recover(graph)
    compare.transfer.check_cone(graph, y)
    value, res = compare.transfer.residual(
        compare.transfer.rows(graph), graph["direction"], y
    )
    assert not any(res)
    return value


@pytest.mark.parametrize("w", [0, 1, -2, F(-1, 10**30)])
def test_interval(w):
    G = graph([[1], [-1]], [2, 5], [w], [0, 1], [])
    assert check(G) == max(5 * w, -2 * w)


@pytest.mark.parametrize("w", [0, 2, -4])
def test_fixed(w):
    # sup w*x-z, z>=x²
    G = graph([[0, 1], [0, 1], [2, 0]], [1, -1, 0], [w, -1], [], [[0, 1, 2]])
    assert check(G) == F(w * w, 4)


@pytest.mark.parametrize("p,q", [(0, 0), (3, -4), (1, 1), (-2, 0)])
def test_ball(p, q):
    # Radius 2. Exercise the common price, irrational minimum and apex.
    G = graph(
        [
            [0, 0, -1, -1],
            [0, 0, 1, 0],
            [0, 0, 1, 0],
            [2, 0, 0, 0],
            [0, 0, 0, 1],
            [0, 0, 0, 1],
            [0, 2, 0, 0],
        ],
        [4, 1, -1, 0, 1, -1, 0],
        [p, q, 0, 0],
        [0],
        [[1, 2, 3], [4, 5, 6]],
    )
    value = check(G)
    assert max(0, value - 4 * canonical.STEP) ** 2 <= 4 * (p * p + q * q) <= value**2
    for seed in (1, 2, 3):
        alt, _ = compare.shuffle(G, seed)
        assert check(alt) == value


def test_reject():
    for G in (
        graph([[0, 1], [0, -1], [2, 0]], [1, -1, 0], [2, -1], [], [[0, 1, 2]]),
        graph([[0, 1], [0, 1], [2, 0]], [1, -1, 0], [2, -1], [0], [[0, 1, 2]]),
        graph([[1]], [0], [1], [0], []),
        graph([[0]], [0], [2], [], []),
    ):
        with pytest.raises(canonical.Unsupported):
            canonical.recover(G)


def test_resume(tmp_path, monkeypatch):
    root = tmp_path / "cases"
    cases = [dict(case=n) for n in "ab"]
    monkeypatch.setattr(run.fixed, "CASES", "ab")
    monkeypatch.setattr(
        run, "inputs", lambda: (dict.fromkeys("ab"), cases, None, None, None, cases)
    )
    header = dict(prior=run.PRIOR, revision="", local="", start="", seed=1)
    monkeypatch.setattr(run, "metadata", header.copy)
    calls = []

    def fake(c, *rest):
        calls.append(c["case"])
        if len(calls) in (2, 3):
            raise KeyboardInterrupt
        return dict(
            records=[], bounds={}, prior={"uniform": "1"}, analytical="1", upper="2"
        ), [len(calls)]

    monkeypatch.setattr(run, "calculate", fake)
    with pytest.raises(KeyboardInterrupt):
        run.process(root, "run")
    first = run.lab.digest(root / "a.json")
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
