"""Check the joint graph book and reject mapping or witness errors."""

from copy import deepcopy
from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.block_recovery import combined, run, split
from experiments.opf_splitting.block_recovery.evidence import replay


def test_portable(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("must replay directly")

    for obj, name in (
        (split, "recover"),
        (split, "separate"),
        (split.canonical, "recover"),
        (run.transfer, "bound"),
        (cp.Problem, "solve"),
    ):
        monkeypatch.setattr(obj, name, forbidden)
    book = run.lab.read(replay.BOOK)
    counts = replay.verify(book)
    for mode in run.ARMS:
        assert counts[mode, "eta"] == counts[mode, "equal"] == 396
        assert counts[mode, "charges"] == 128
        assert 0 < counts[mode, "loss"] < F(506, 10**12)
    assert (
        sum(
            sum(x["result"]["arms"]["canonical"]["work"]["sizes"].values())
            for x in book["cases"]
        )
        == 498
    )
    book["cases"][0]["result"]["arms"]["canonical"]["work"]["faces"] -= 1
    with pytest.raises(AssertionError):
        replay.receipts(book)


def test_shuffled_whole_case(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected optimization")

    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    archive, cases = run.inputs()
    prior = cases[0]
    record = run.lab.read(replay.BOOK)["cases"][0]["result"]
    fresh, _ = run.calculate(prior, archive[prior["case"]], run.SEED)
    assert fresh == record
    assert fresh["arms"]["canonical"]["work"]["stages"] == [
        dict(blocks=10, largest_rows=259, fixed=40),
        dict(blocks=42, largest_rows=16, fixed=81),
        dict(blocks=36, largest_rows=13, fixed=0),
    ]


@pytest.fixture(scope="module")
def fixture():
    archive, cases = run.inputs()
    k = run.fixed.CASES.index("case14_ramp")
    record = run.lab.read(replay.BOOK)["cases"][k]["result"]
    original = archive[record["case"]]
    _, _, hours = run.fixed.frozen(record["case"], original)
    K, parts = combined.build(hours)
    return k, record, cases[k], original, K, parts


@pytest.mark.parametrize("defect", ["price", "coefficient", "intercept", "pool"])
def test_wrong_alignment(fixture, defect):
    *_, graph, parts = fixture
    K = deepcopy(graph)
    local = deepcopy(parts)
    if defect == "price":
        K["direction"][0] += 1
    elif defect == "coefficient":
        K["data"][-1] *= -1
    elif defect == "intercept":
        K["b"][0] += 1
    else:
        local[0].exports = local[0].exports[::-1]
    with pytest.raises((ValueError, AssertionError)):
        combined.align(K, local)


@pytest.mark.parametrize(
    "defect", ["graph", "interface", "soc", "endpoint", "physical"]
)
def test_corrupt_semantics(fixture, defect):
    k, record, prior, original, K, parts = fixture
    candidate = deepcopy(record)
    case = deepcopy(prior)
    a = candidate["arms"]["permuted"]
    if defect == "graph":
        candidate["graph"] = "wrong"
    elif defect == "interface":
        shared = set(range(K["shape"][0])) - {i for p in parts for i in p.rows}
        i = min(shared)
        a["eta"][i] = str(F(a["eta"][i]) + 1)
    elif defect == "soc":
        a["eta"][K["soc"][0][0]] = "-1"
    elif defect == "endpoint":
        a["lower"] = str(F(a["lower"]) + F(1, 10**10))
    else:
        next(r for r in case["records"] if F(r["offset"]))["offset"] = "0"
    with pytest.raises(AssertionError):
        replay.verify_case(k, candidate, case, original)
