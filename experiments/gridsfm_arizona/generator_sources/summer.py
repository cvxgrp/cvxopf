"""Summer active-power ceilings for scaled combined-cycle equivalents."""

from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path

BLOCKS = Path(__file__).with_name("BLOCKS.json")
SHA = "970b8322f504e85d49ffd99ec56e865a3ce6300bcba0002e7d34e887f425c986"


def summer_limits(model):
    raw = BLOCKS.read_bytes()
    if sha256(raw).hexdigest() != SHA:
        raise ValueError("combined-cycle inventory changed")
    return derive(model, json.loads(raw)["rows"])


def derive(model, rows):
    groups = defaultdict(list)
    claimed = set()
    owners = {}
    for source, plant, block, _, unit, pm, mw, summer in rows:
        key = str(source)
        if (plant, unit) in claimed or owners.setdefault((plant, block), key) != key:
            raise ValueError("duplicate component or block")
        claimed.add((plant, unit))
        if not (0 < mw < math.inf and 0 < summer < math.inf and pm in ("CA", "CT")):
            raise ValueError("invalid component")
        groups[key].append((plant, block, unit, pm, mw, summer))
    generators = model["gen"]
    if set(groups) != {
        k for k, g in generators.items() if g.get("prime_mover") in ("CA", "CT")
    }:
        raise ValueError("combined-cycle roster mismatch")
    limits = {}
    for k, parts in groups.items():
        g = generators[k]
        base = model["baseMVA"]
        match = (g["eia_plant_id"], g["eia_generator_id"], g["prime_mover"])
        if (
            len({r[:2] for r in parts}) != 1
            or len(parts) not in (2, 3)
            or sum(r[3] == "CA" for r in parts) != 1
            or not any(
                (r[0], r[2], r[3]) == match and math.isclose(r[4], base * g["pmax"])
                for r in parts
            )
        ):
            raise ValueError(f"wrong combined-cycle membership for #{k}")
        limits[k] = (
            base * g["pmax"] * sum(r[5] for r in parts) / sum(r[4] for r in parts)
        )
        if not base * g["pmin"] < limits[k] < base * g["pmax"]:
            raise ValueError(f"invalid summer limit for #{k}")
    return limits


def apply(model):
    """Preserve row identities, minima, P/Q costs, Q limits and the original model."""
    limits = summer_limits(model)
    generators = model["gen"].copy()
    for key, mw in limits.items():
        generators[key] = dict(generators[key], pmax=mw / model["baseMVA"])
    return dict(model, gen=generators)
