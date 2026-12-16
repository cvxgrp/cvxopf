"""Portable witness replay (default) or assembly from historical lab receipts."""

import argparse
import csv
from fractions import Fraction as F
from math import ceil, floor
from pathlib import Path
import json

import numpy as np
from ..networks.cases import CASES, fixture
from . import certify as cert, upper, verify, run, witness as wit

ROOT = Path(__file__).parent
PORTABLE = ROOT / "witnesses.json"
CSV = ROOT / "bounds.csv"


def identity(kw):
    case, _ = wit.st.reindex_case_to_consecutive(kw["case"])
    a = wit.st.make_branch_admittance(case)
    y = wit.st.make_ybus_matpower(case)
    return run.digest(
        [kw, *[[x.real, x.imag] for x in (y, a.yff, a.yft, a.ytt, a.ytf)]]
    )


def check(name, rec):
    """Only models, saved voltage/dispatch centers and prices are inputs."""
    if not __debug__:
        raise RuntimeError("Reproduction requires assertions")
    kw = fixture(name)
    if not (rec["identity"] == identity(kw) and kw["delta"] == 1 and kw["T"] == 3):
        raise ValueError("Different fixture or admittance coefficients")
    x = np.asarray(rec["center"])
    rows = wit.st.linearize(kw, x)
    # The pseudo-inverse need not be identical on another machine; its
    # quality must pass the rational test. No stored inverse is required.
    B = np.rint(np.linalg.pinv(rows.jacobian[1 : 1 + rows.equalities]) * (1 << 48))
    result = upper.verify(kw, x, B.astype(np.int64).tolist())
    w = wit.unpack(rec["prices"])
    leaf = name.startswith("case14")
    proof = verify.verify(kw, w, leaf, leaf)
    L = F(proof["lower_1e10"], 10**10)
    U = F(result["exact_upper"])
    if not 0 < L <= U:
        raise ValueError("Inconsistent bounds")
    return L, U


def digits(x, n, op=ceil):
    a, b = divmod(op(x * 10**n), 10**n)
    return f"{a}.{b:0{n}d}"


def assemble(name):
    kw, u = cert.admit(name)
    checked = run.read(cert.file("cert_checked_001", name))
    direct = run.read(cert.file(cert.MAIN, name))["arms"]
    key = checked["best"]
    arms = checked["arms"]
    if name.startswith("case30"):
        w = next(w for k, w, _ in cert.proposals(name) if k == key)
    else:
        pol = run.read(cert.file("cert_polish_001", name))
        assert pol["setup"] == run.digest(
            run.read(cert.file("cert_polish_001", "setup"))
        )
        key = "full_rotated"
        arms[key] = pol["arms"][key]
        w = wit.unpack(arms[key]["witness"])
    rec = run.batch.json_value(
        dict(identity=identity(kw), center=u["center"], prices=wit.pack(w), source=key)
    )
    L, U = check(name, rec)
    assert L == F(arms[key]["lower_1e10"], 10**10) and U == F(u["exact_upper"])
    assert arms[key]["lower_1e10"] == max(a["lower_1e10"] for a in arms.values())
    record = dict(
        case=name,
        source=key,
        lower=digits(L, 8, floor),
        upper=digits(U, 8),
        abs_gap=digits(U - L, 8),
        relative_ppm=digits(10**6 * (U - L) / L, 6),
    )
    for arm in (
        "svd",
        "fit_0.0001",
        "tangent",
        "sdp",
        "projection_full",
        "projection_zero",
        "tangent_zero",
        "tangent_leaf",
        "full_rotated",
    ):
        if arm in arms:
            # Compare every method to the same feasible upper.
            record[arm + "_ppm"] = digits(10**6 * F(arms[arm]["relative"]), 6)
        else:
            record[arm + "_ppm"] = ""
    for k in ("svd", "fit_0.0001"):
        for metric in ("relative", "complementarity"):
            record[k + "_" + metric] = direct[k]["evidence"][metric]
    record["tangent_status"] = direct["tangent"]["evidence"]["native"]["status"]
    record["sdp_status"] = direct["sdp"]["evidence"]["status"] or "failure"
    return rec, record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assemble", action="store_true")
    if parser.parse_args().assemble:
        recs, rows = zip(*(assemble(k) for k in CASES))
        with PORTABLE.open("x") as f:
            json.dump(dict(zip(CASES, recs)), f, allow_nan=False, separators=(",", ":"))
            f.write("\n")
        with CSV.open("x") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    data = run.read(PORTABLE)
    with CSV.open() as f:
        table = list(csv.DictReader(f))
    assert set(data) == set(CASES) and tuple(r["case"] for r in table) == CASES
    for row in table:
        name = row["case"]
        L, U = check(name, data[name])
        assert L >= F(row["lower"]) and U <= F(row["upper"])
        assert U - L <= F(row["abs_gap"])
        assert (U - L) * 10**6 <= F(row["relative_ppm"]) * L
        print(name, row["lower"], row["upper"], row["relative_ppm"], "ppm")


if __name__ == "__main__":
    main()
