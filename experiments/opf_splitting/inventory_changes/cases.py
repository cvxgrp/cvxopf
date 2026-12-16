"""Generate priced battery problems, not new AC cases or AC certificates."""

from dataclasses import replace
from itertools import product

from ..device_substitution import fixed
from ..device_transfer import fixtures, transfer

PATTERNS = tuple(map("".join, product("IUL", repeat=2)))
NAMES = (*PATTERNS, "weak", *fixed.CASES)


def build(name, archive):
    unit = replace(
        fixtures.IDEAL,
        apparent_power_rating=10.0,
        capacity=8.0,
        initial_soc=4.0,
        terminal_constraint="equality",
        terminal_soc=4.0,
        aging_weight=0.01,
    )
    if name in PATTERNS:
        p = [20.0]
        for state in name:
            p.append(p[-1] + dict(U=8, L=-8, I=0)[state])
        return fixtures.Case(name, tuple(p), (1.0, -1.0, 1.0), 1.0, 100, ideal=unit)
    if name == "weak":
        unit = replace(unit, initial_soc=2.0, terminal_soc=2.0, aging_weight=0.125)
        return fixtures.Case(
            name, (6.875, 13.125, 10.0), (4.0, 4.0, 4.0), 1.0, 100, ideal=unit
        )
    kw = fixed.original.fixture(name)
    assert kw["T"] == 3 and kw["delta"] == 1 and kw["case"]["baseMVA"] == 100
    assert fixed.original.identity(kw) == archive[name]["identity"]
    (original,) = kw["storage"]
    assert (
        original.apparent_power_rating == 10
        and original.terminal_soc == 18
        and original.initial_soc == 20
    )
    assert original.terminal_constraint == "equality" and original.terminal_cost is None
    _, idx = fixed.witness.st.reindex_case_to_consecutive(kw["case"])
    j = idx[original.bus]

    def trace(key):
        return tuple(float(row[j]) for row in archive[name]["prices"][key])

    unit = replace(original, bus=7, capacity=8.0, initial_soc=5.0, terminal_soc=3.0)
    return fixtures.Case(name, trace("p"), trace("q"), 1.0, 100, ideal=unit)


def graph(a):
    K = transfer.extract(*transfer.native(a))
    emitted, physical, lift, _ = transfer.align(a, K)
    for r, s in zip(emitted, physical, strict=True):
        assert all(r.get(j, 0) == s.get(j, 0) for j in r.keys() | s.keys())
    assert lift.direction == K["direction"]
    assert K["shape"] == [45, 26] and K["nonneg"] == list(range(11, 27))
    return K
