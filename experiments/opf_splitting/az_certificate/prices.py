"""Recover plausible nodal multipliers from archived rectangular AC stationarity.

Only a proposal: neither the guessed active set nor the stationarity residual
enters the proof. The exact support calculation permits arbitrary prices.
"""

import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import splu


def fit(data, t, tol=1e-6):
    v = data.z[t]
    n = len(v)
    y = sp.csr_matrix(data.Y)
    one = sp.diags((y @ v).conj())
    two = sp.diags(v) @ y.conj()
    x = one + two
    z = 1j * (one - two)
    jac = sp.bmat([[x.real, z.real], [x.imag, z.imag]], format="csr")
    w = abs(v)
    active = np.minimum(data.case["bus"][:, 11] - w, w - data.case["bus"][:, 12]) <= tol
    radial = sp.vstack([sp.diags(2 * v.real), sp.diags(2 * v.imag)], format="csc")[
        :, active
    ]
    m = sp.hstack([jac.T, radial], format="csr")
    ip = np.minimum(data.p[t] - data.pmin[t], data.pmax[t] - data.p[t]) > tol
    ip[data.bat] = False
    iq = np.minimum(data.q[t] - data.qmin[t], data.qmax[t] - data.q[t]) > tol
    mc = (2 * data.cost[ip, 0] * data.p[t, ip] + data.cost[ip, 1]) / data.M
    c = np.r_[data.buses[ip], n + data.buses[iq]]
    targets = np.r_[mc, np.zeros(iq.sum())]
    b = np.r_[np.zeros(2 * n), targets]
    mat = sp.vstack([m, sp.eye(m.shape[1], format="csr")[c]], format="csc")
    k, cols = mat.shape
    # Avoid squaring the condition number of the power-flow Jacobian.
    system = sp.bmat([[sp.eye(k), mat], [mat.T, -1e-17 * sp.eye(cols)]], format="csc")
    lu = splu(system)
    rhs = np.r_[b, np.zeros(cols)]
    sol = lu.solve(rhs)
    for _ in range(2):
        sol += lu.solve(rhs - system @ sol)
    u = sol[k:]
    d = np.zeros(n)
    d[active] = data.M * u[2 * n :]
    if not np.all(np.isfinite(u)):
        raise ValueError("non-finite price fit")
    return u[:n], u[n : 2 * n], d, float(np.max(abs(mat @ u - b)))
