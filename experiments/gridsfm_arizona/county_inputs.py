"""Redistribute the frozen week over buses using locally generated county profiles."""

from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .data_sources.county_fetch import COUNTIES, ROOT
from .data_sources.county_map import MAP
from .week_inputs import UTC, load_week

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "COUNTY_INPUTS.json"
MAP_HASH = "3e99c26372e9b23e9d864f0cfe8f1c25e335323081bf8756b1f49278e4c4f441"


def digest(x):
    return sha256(np.asarray(x, dtype="<f8").tobytes()).hexdigest()


def counties():
    raw = MAP.read_bytes()
    if sha256(raw).hexdigest() != MAP_HASH:
        raise ValueError("changed REGROW mapping")
    return {i: r["county"] for r in json.loads(raw).values() for i in r["buses"]}


def estimates(root=ROOT):
    context = None
    profiles, errors, params = {}, {}, {}
    for year in (2018, 2024):
        for name in COUNTIES:
            record = json.loads(
                (root / "estimates" / f"{name}_{year}.json").read_bytes()
            )
            if context is None:
                context = record["context"]
            if record["context"] != context or (record["county"], record["year"]) != (
                name,
                year,
            ):
                raise ValueError(f"inconsistent estimate identity for {name} {year}")
            config = [record["medoid"], record["harmonics"]]
            if year == 2018:
                errors[name] = record["max_error_mw"]
                if not 0 <= errors[name] <= 1e-8:
                    raise ValueError(f"2018 control: {name}")
                params[name] = config
            else:
                if params[name] != config or record["leading_missing"] != 3:
                    raise ValueError(f"configuration or lag mismatch: {name}")
                profiles[name] = record["weekly_mw"]
    for key, expected in context["sha256"].items():
        if sha256((root / key).read_bytes()).hexdigest() != expected:
            raise ValueError(f"changed county input {key}")
    for script in ("county_estimate.py", "county_fetch.py", "county_map.py"):
        actual = sha256((HERE / "data_sources" / script).read_bytes()).hexdigest()
        if script == "county_estimate.py" and actual != context["preparation_sha256"]:
            raise ValueError("estimate source changed")
        context[script] = actual
    return profiles, dict(
        mapping_sha256=MAP_HASH,
        preparation=context,
        controls_max_mw=errors,
        medoid_harmonics=params,
        utc_start=UTC[:-1],
        weekly_mw_sha256={name: digest(v) for name, v in profiles.items()},
    )


def balance(base, weights):
    """Positive row/column scaling: match hourly group MW and bus weekly MWh."""
    if (
        base.shape != weights.shape
        or not np.all(np.isfinite(weights) & (weights > 0))
        or not np.all(np.isfinite(base) & (base > 0))
    ):
        raise ValueError("invalid county weights or reference")
    hourly = base.sum(axis=1, keepdims=True)
    weekly = base.sum(axis=0, keepdims=True)
    # Start from original weekly shares and the county's normalized shape.
    p = weights * (weekly / weights.sum(axis=0))
    for _ in range(100):
        p *= hourly / p.sum(axis=1, keepdims=True)
        if np.max(abs(p.sum(axis=0) - weekly)) < 1e-9:
            return p
        p *= weekly / p.sum(axis=0, keepdims=True)
    raise ValueError("county load reconciliation did not converge")


def allocate(base, profiles):
    by_bus = counties()
    if (
        set(profiles) != set(COUNTIES)
        or base["utc_start"] != UTC[:-1]
        or sorted(by_bus) != base["bus_ids"]
    ):
        raise ValueError("county, bus or clock mismatch")
    shapes = np.asarray([profiles[by_bus[b]] for b in base["bus_ids"]], dtype=float).T
    p0, q0 = base["pd_mw"], base["qd_mvar"]
    if shapes.shape != p0.shape:
        raise ValueError("invalid county profile dimensions")
    pace = np.isin(base["load_ids"], base["pace_load_ids"])
    p = np.empty_like(p0)
    for mask in (pace, ~pace):
        p[:, mask] = balance(p0[:, mask], shapes[:, mask])
    q = q0 * (p / p0)
    for new, old in ((p, p0), (q, q0)):
        for mask in (pace, ~pace):
            if not np.allclose(
                new[:, mask].sum(axis=1), old[:, mask].sum(axis=1), rtol=0, atol=1e-8
            ):
                raise ValueError("hourly group totals changed")
        if not np.allclose(new.sum(axis=0), old.sum(axis=0), rtol=0, atol=1e-8):
            raise ValueError("weekly bus totals changed")
    hashes = dict(base["array_sha256"], pd_mw=digest(p), qd_mvar=digest(q))
    return dict(base, pd_mw=p, qd_mvar=q, array_sha256=hashes)


def derive():
    profiles, record = estimates()
    week = allocate(load_week(), profiles)
    return week, dict(record, arrays=week["array_sha256"])


def load_county_week():
    week, record = derive()
    content = FROZEN.read_bytes()
    if (
        sha256(content).hexdigest()
        != "fdf4877b4a652818aafc922f81ddd0a1458149b4f9107a4f841163b09b1d798c"
        or json.loads(content) != record
    ):
        raise ValueError("county-week input mismatch")
    return week


if __name__ == "__main__":
    week, record = derive()
    content = (
        json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode()
    if FROZEN.exists():
        if content != FROZEN.read_bytes():
            raise ValueError("changed county inputs")
    else:
        with FROZEN.open("xb") as stream:
            stream.write(content)
    control = load_week()
    moved = 0.5 * abs(week["pd_mw"] - control["pd_mw"]).sum(axis=1)
    print(
        "Mean and peak MW reallocated", moved.mean(), moved.max(), UTC[moved.argmax()]
    )
    print("Manifest SHA256", sha256(content).hexdigest())
