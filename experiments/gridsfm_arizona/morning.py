"""Apply GridSFM's 04h demand and solar profiles to the reviewed 16h case."""

from copy import deepcopy
from math import isclose, isfinite


def prepare_morning(afternoon: dict, morning: dict) -> dict:
    """Return a fixed-network counterfactual, not a replay of the 04h case.

    The caller verifies both published model hashes and supplies the six
    reconstructed 16h reactors separately to build_case. Snapshot metadata,
    including target_datetime and unused start fields, describes the 16h base.
    """
    if (afternoon["target_datetime"], morning["target_datetime"]) != (
        "2024-07-15T16:00",
        "2024-07-15T04:00",
    ):
        raise ValueError("expected Arizona 16h base and 04h profiles, in that order")
    for key in ("name", "baseMVA", "per_unit", "branch", "interface"):
        if afternoon[key] != morning[key]:
            raise ValueError(f"mismatched {key}")

    case = deepcopy(afternoon)
    # Generator 85 (Palo Verde unit 2) exists only at 16h. Keep that unit.
    # Compare static fields by external ID, never by JSON iteration order.
    for table, varying in (
        ("bus", {"va"}),
        ("shunt", {"bs"}),
        ("load", {"pd", "qd"}),
        ("gen", {"pg", "qg"}),
    ):
        held = {"85"} if table == "gen" else set()
        base_ids = case[table].keys()
        if not held <= base_ids or morning[table].keys() != base_ids - held:
            raise ValueError(f"mismatched {table} IDs")
        for key, row in case[table].items():
            if str(row["index"]) != key:
                raise ValueError(f"invalid {table} ID {key}")
            if key in held:
                continue
            other = morning[table][key]
            solar = table == "gen" and row["fuel_type"] == "solar"
            allowed = varying | {"pmax", "capacity_factor"} if solar else varying
            if row.keys() != other.keys() or any(
                row[k] != other[k] for k in row.keys() - allowed
            ):
                raise ValueError(f"mismatched {table} row {key}")

            if table == "load":
                if not all(isfinite(other[k]) for k in ("pd", "qd")):
                    raise ValueError(f"invalid load power at {key}")
                row.update(pd=other["pd"], qd=other["qd"])
            elif solar:
                cf = other["capacity_factor"]
                if not 0 <= cf <= 1 or not isclose(
                    other["pmax"], row["pmax_nameplate"] * cf, rel_tol=1e-12
                ):
                    raise ValueError(f"inconsistent solar availability at {key}")
                row.update(pmax=other["pmax"], capacity_factor=cf)
    return case
