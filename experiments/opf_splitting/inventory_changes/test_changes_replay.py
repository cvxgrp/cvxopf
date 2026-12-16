"""End-to-end permutation, exact replay and contact corruption tests."""

from copy import deepcopy
from fractions import Fraction as F

import cvxpy as cp
import pytest

from experiments.opf_splitting.inventory_changes.evidence import replay as r
from experiments.opf_splitting.inventory_changes import faces, contact, run, cases


def forbidden(*args, **kwargs):
    raise AssertionError("unexpected solve or proposal")


def test_portable_changes(monkeypatch):
    for obj, key in (
        (cp.Problem, "solve"),
        (faces, "recover"),
        (faces, "proposals"),
        (faces.canonical, "recover"),
        (contact, "construct"),
        (run.check, "verify"),
    ):
        monkeypatch.setattr(obj, key, forbidden)
    book = r.lab.read(r.BOOK)
    rows = r.verify(book)
    assert [v[0] for v in rows] == [*cases.PATTERNS, "WI", *(["UU", "LU"] * 4)]
    for a, (pattern, L, U, B, C) in zip(book["cases"], rows, strict=True):
        for key in ("full", "constant"):
            assert a["result"]["original"][key] == a["result"]["permuted"][key]
        assert (L > C) == (pattern not in ("II", "WI"))
        assert U - L < F(1, 10**26) and C - B < F(1, 10**23)


def test_search_unknown_layout(monkeypatch):
    monkeypatch.setattr(cp.Problem, "solve", forbidden)
    a = cases.build("UL", {})
    i = cases.NAMES.index(a.name)
    stored = r.lab.read(r.BOOK)["cases"][i]["result"]
    new, _ = run.calculate(a, run.SEED + i)
    assert r.lab.raw(stored) == r.lab.raw(new)
    assert new["original"]["work"]["cuts"] == 2
    assert new["original"]["work"]["rejected"] > 0
    assert list(map(F, new["permuted"]["full"]["point"]["energy"])) == [4, 8, 0, 4]


@pytest.mark.parametrize(
    "key",
    [
        "sign",
        "price",
        "reactive",
        "energy",
        "relaxation",
        "endpoint",
        "overclaim",
        "permutation",
        "inputs",
    ],
)
def test_invalid_contact(key):
    a = cases.build("UL", {})
    i = cases.NAMES.index(a.name)
    result = deepcopy(r.lab.read(r.BOOK)["cases"][i]["result"])
    mode = result["permuted"]
    row = mode["full"]
    if key == "sign":
        row["eta"][17] = str(-F(row["eta"][17]))
    elif key == "price":
        row["eta"][2] = row["eta"][1]
    elif key == "reactive":
        row["point"]["q"][0] = "10"
    elif key == "energy":
        row["point"]["energy"][1] = "9"
    elif key == "relaxation":
        mode["constant"] = row
    elif key == "endpoint":
        row["point"]["energy"][-1] = "5"
    elif key == "overclaim":
        row["lower"] = str(F(row["lower"]) + F(1, 10**15))
    elif key == "permutation":
        result["seed"] += 1
    else:
        result["inputs"]["ideal"]["capacity"] = 9
    error = ValueError if key == "sign" else AssertionError
    with pytest.raises(error):
        r.verify_case(a, result, i)
