"""Approximate diagnosis only: decompose the gap at the archived primal."""

import sys
from fractions import Fraction as F

import numpy as np
from . import run, inputs


def diagnose(a, summary, rows):
    p = np.array([r["p"] for r in rows])
    q = np.array([r["q"] for r in rows])
    m = a.M
    price = m * p[:, a.buses]
    qprice = m * q[:, a.buses]
    a2, b, c = a.cost.T
    ip = a2 > 0
    x = np.where(price > b, a.pmax, a.pmin)
    x[:, ip] = np.clip(
        (price[:, ip] - b[ip]) / (2 * a2[ip]), a.pmin[:, ip], a.pmax[:, ip]
    )
    pg = (a.p - x) * (a2 * (a.p + x) + b - price)
    pg[:, a.bat] = 0
    qg = (np.where(qprice > 0, a.qmax, a.qmin) - a.q) * qprice
    net = a.z * (a.Y @ a.z.T).T.conj()
    voltage = m * np.sum(net.real * p + net.imag * q, axis=1) - np.array(
        [float(F(r["gram"]["lower"])) for r in rows]
    )
    base = (a2 * a.p + b) * a.p + c
    base[:, a.bat] = 0
    battery = (
        a.obj
        - base.sum()
        - (price[:, a.bat] * a.p[:, a.bat]).sum()
        - float(F(summary["storage_lower"]))
    )
    out = dict(P=pg.sum(), Q=qg.sum(), voltage=voltage.sum(), battery=battery)
    out["other"] = a.obj - float(F(summary["lower"])) - sum(out.values())
    print(a.name, a.arm, {k: round(float(v), 7) for k, v in out.items()})
    print(
        "worst voltage, P, Q hour",
        *(int(r.argmax()) for r in (voltage, pg.sum(axis=1), qg.sum(axis=1))),
    )


if __name__ == "__main__":
    for name in sys.argv[1:]:
        folder = run.LAB / "results" / ("az_001_" + name)
        a = inputs.load(*name.split("_"))
        diagnose(
            a,
            run.read(folder / "summary.json"),
            [run.read(folder / f"hour-{t:03}.json.gz") for t in range(a.T)],
        )
