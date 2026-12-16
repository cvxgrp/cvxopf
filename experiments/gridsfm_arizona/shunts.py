"""Reconstruct the additional reactors in the published 16 h Arizona AC case."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass
class _BusBudget:
    angle: float
    demand: float = 0.0
    branch_loss: float = 0.0
    charging: float = 0.0
    branch_absorption: float = 0.0
    gen_supply: float = 0.0
    gen_absorption: float = 0.0
    shunt_b: float = 0.0


def reconstruct_reactors(model: dict[str, Any]) -> dict[int, float]:
    """Return additional shunt susceptance (p.u., negative) by external bus ID.

    Use the DC angles saved *in the model*, not voltages or residuals from the
    AC result. The GridSFM solver's shunt heuristic balances estimated reactive
    demand, branch charging/losses, and available sources and sinks at each bus.
    For this snapshot the loss estimate uses the absolute *series reactance*,
    without the transformer-tap adjustment in the later public Julia code.
    The latter is a different reconstruction; see the experiment README.
    """
    if model["per_unit"] is not True or not model["_warm_start"]["warm_start_applied"]:
        raise ValueError("Expected a per-unit model with embedded DC warm-start angles")
    buses = {int(k): _BusBudget(v["va"]) for k, v in model["bus"].items()}
    for branch in model["branch"].values():
        if not branch["br_status"]:
            continue
        f, t = buses[branch["f_bus"]], buses[branch["t_bus"]]
        x = abs(branch["br_x"])
        if not math.isfinite(x) or x <= 1e-10:
            raise ValueError("Expected a finite, nonzero series reactance")
        # At unit voltage, the DC estimate of I²X is (angle difference)² / |x|.
        # Assign half to each terminal, including on off-nominal transformers.
        half_loss = (f.angle - t.angle) ** 2 / (2 * x)
        for bus, b in ((f, branch["b_fr"]), (t, branch["b_to"])):
            bus.branch_loss += half_loss
            bus.charging += max(b, 0.0)
            bus.branch_absorption += max(-b, 0.0)

    for load in model["load"].values():
        if load["status"]:
            buses[load["load_bus"]].demand += load["qd"]
    for gen in model["gen"].values():
        if gen["gen_status"]:
            bus = buses[gen["gen_bus"]]
            bus.gen_supply += max(gen["qmax"], 0.0)
            bus.gen_absorption += max(-gen["qmin"], 0.0)
    for shunt in model["shunt"].values():
        if shunt["status"]:
            buses[shunt["shunt_bus"]].shunt_b += shunt["bs"]

    reactors = {}
    margin, threshold = 1.15, 1e-4  # GridSFM's 15% margin and p.u. trigger.
    for i, b in sorted(buses.items()):
        need = margin * b.demand + b.branch_loss + b.branch_absorption
        supply = b.gen_supply + max(b.shunt_b, 0.0) + b.charging
        excess = margin * (b.charging - b.demand - b.branch_loss)
        absorption = b.gen_absorption + max(-b.shunt_b, 0.0) + b.branch_absorption
        if not all(
            math.isfinite(value) for value in (need, supply, excess, absorption)
        ):
            raise ValueError(f"Nonfinite reactive budget at bus {i}")
        if need - supply > threshold:
            raise ValueError(
                f"Bus {i} needs a capacitor, outside this reactor-only replay"
            )
        if b.charging > threshold and excess - absorption > threshold:
            reactors[i] = -min(excess - absorption, 3.0)
    return reactors
