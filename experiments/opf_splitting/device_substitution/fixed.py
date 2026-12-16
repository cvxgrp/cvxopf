"""Hold the network proof fixed and expose the hours of each old certificate."""

from dataclasses import dataclass
from fractions import Fraction as F

import numpy as np

from ..az_certificate import run as lab
from ..certificate import evidence as original, verify as proof, witness
from . import devices

PINS = {
    "witnesses": "e5ff6073d849e9c230e36c6f4a43a84aed123739fdc66896e6067e2d4c5600cf",
    "bounds": "cad4ef0557ec5740e39601ae5c0fc9010cc640d40bb4129d7a921271040400b6",
}
LEAF = {"case14_ramp": (5, 4, 0), "case14_valley": (2, 5, 2)}
CASES = original.CASES
GRID = 10**10


def archive():
    if not __debug__ or (
        lab.digest(original.PORTABLE),
        lab.digest(original.CSV),
    ) != tuple(PINS.values()):
        raise ValueError("need original prices, centers, bounds and enabled assertions")
    data = lab.read(original.PORTABLE)
    if set(data) != set(CASES):
        raise ValueError("unexpected fixtures")
    return data


@dataclass(frozen=True)
class Hour:
    network: F
    endpoint: F
    leaf_price: int
    blocks: tuple[devices.Block, ...]
    controls: tuple[F, ...]

    def lower(self, values):
        if len(values) != len(self.blocks):
            raise ValueError("incomplete substitution")
        return F(proof.floor_cost(self.network + self.endpoint + sum(values)), GRID)


def controls(kw, idx, w, t, k, blocks, constant):
    """Isolate each analytical comparator using the archived implementation.

    Its storage term is mandatory. Subtract it from each one-unit difference.
    These comparisons are never used as inputs to a new support bound.
    """
    empty = dict(kw, generators=[], loads=[], nondispatchable=[])
    base = proof.devices(empty, idx, w, t, k)
    refs = tuple(
        base - constant
        if b.family == "storage"
        else proof.devices({**empty, b.family: [b.unit]}, idx, w, t, k) - base
        for b in blocks
    )
    assert constant + sum(refs) == proof.devices(kw, idx, w, t, k)
    return refs


def frozen(name, record):
    old, upper = original.check(name, record)
    kw = original.fixture(name)
    w = witness.unpack(record["prices"])
    case, idx = witness.st.reindex_case_to_consecutive(kw["case"])
    branches = witness.st.make_branch_admittance(case)
    Y = witness.st.make_ybus_matpower(case)
    vmax2 = proof.exact(case["bus"][:, 11]) ** 2
    trace = sum(vmax2)
    c = F(0)
    if name in LEAF:
        P, c = proof.eliminate(kw)
        trace -= vmax2[6]
        line = P[7] - P[6]
    hours = []
    for t, price in enumerate(LEAF.get(name, (0, 0, 0))):
        A, B, constant = proof.block(case, branches, Y, w, t)
        if name in LEAF:
            A, B = P.T @ A @ P, P.T @ B @ P
            A = A + price * np.outer(line, line)
        shift, _ = proof.gram(A, B)
        network = constant - trace * shift
        endpoint = devices.endpoint(kw, w) if t == 0 else F(0)
        blocks = tuple(devices.blocks(kw, idx, w, t, price * c))
        refs = controls(kw, idx, w, t, price * c, blocks, endpoint)
        hours.append(Hour(network, endpoint, price, blocks, refs))
    if sum(hour.lower(hour.controls) for hour in hours) != old:
        raise ValueError("frozen price or old lower bound mismatch")
    return old, upper, hours
