"""Factor the active dissipation form without a dense eigensystem."""

import numpy as np
import scipy.sparse as sp


def incidence(case):
    """Complex sparse rows sqrt(g) (e_from / tap - e_to), and real shunts."""
    bus = case["bus"]
    base = float(case["baseMVA"])
    indices = {int(u[0]): i for i, u in enumerate(bus)}
    if len(indices) != len(bus) or base <= 0:
        raise ValueError("Duplicate node or invalid base")
    row, col, coeff = [], [], []
    active = 0
    for line in case["branch"]:
        if not line[10]:
            continue
        z = complex(line[2], line[3])
        if z == 0 or z.real < 0:
            raise ValueError("Passive nondegenerate branches required")
        g = (1 / z).real
        if not g:
            continue
        tap = (line[8] or 1.0) * np.exp(1j * np.deg2rad(line[9]))
        row.extend([active, active])
        col.extend([indices[int(line[0])], indices[int(line[1])]])
        coeff.extend([np.sqrt(g) / tap, -np.sqrt(g)])
        active += 1
    for i, g in enumerate(bus[:, 4] / base):
        if g < 0:
            raise ValueError("Passive shunt required")
        if g:
            row.append(active)
            col.append(i)
            coeff.append(np.sqrt(g))
            active += 1
    if not np.isfinite(coeff).all():
        raise ValueError("Nonfinite admittance")
    if not active:
        active = 1  # a zero row for an entirely reactive network
    return sp.csc_matrix((coeff, (row, col)), shape=(active, len(bus)), dtype=complex)


def rectangular(f):
    factor = sp.bmat([[f.real, -f.imag], [f.imag, f.real]], format="csc")
    factor.eliminate_zeros()
    return factor


def gram_error(f, y):
    return float(np.max(np.abs((f.conj().T @ f).toarray() - (y + y.conj().T) / 2)))
