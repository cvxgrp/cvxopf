"""Cache the public project list and one week of ECMWF IFS via Open-Meteo."""

import json
from pathlib import Path
import subprocess

from ..snapshots import load_model

ROOT = Path(__file__).resolve().parents[1] / "results/solar_inputs"
PROJECTS = "https://energy.usgs.gov/api/uspvdb/v1/projects?eia_id=in.(56812,57680,57795,59634,60413,60827,60964,61268,64404,64426,57939,62643,58466)&order=eia_id"
API = "https://archive-api.open-meteo.com/v1/archive"
FIELDS = {
    "temperature_2m": "°C",
    "wind_speed_10m": "m/s",
    "shortwave_radiation": "W/m²",
    "diffuse_radiation": "W/m²",
    "direct_normal_irradiance": "W/m²",
}


def locations(model, projects):
    """USPVDB centroids only for keyed PV units, otherwise use the model bus."""
    registry = {str(p["eia_id"]): p for p in projects}
    rows = [g for g in model["gen"].values() if g["fuel_type"] == "solar"]
    refs = {g["ref_us_eia"] for g in rows if g.get("ref_us_eia")}
    if len(projects) != len(refs) or set(registry) != refs:
        raise ValueError("missing or repeated project")
    sites = {}
    for g in sorted(rows, key=lambda x: x["index"]):
        i, bus = g["index"], model["bus"][str(g["gen_bus"])]
        if i == 14:  # Solana is solar thermal; preserve its earlier cap.
            if g["eia_plant_id"] != "56812":
                raise ValueError("Solana identity")
            continue
        if g.get("eia_generator_id"):
            site = registry[g["eia_plant_id"]]
            if site["p_state"] != "AZ" or site["p_year"] > 2024:
                raise ValueError("unexpected project")
            coord = site["ylat"], site["xlong"]
        else:
            coord = bus["lat"], bus["lon"]
        sites[i] = tuple(round(x, 6) for x in coord)
    return sites


def query(coords):
    lat, lon = (",".join(map(str, v)) for v in zip(*coords, strict=True))
    return (
        f"{API}?latitude={lat}&longitude={lon}&start_date=2024-07-15&end_date=2024-07-22"
        f"&hourly={','.join(FIELDS)}&wind_speed_unit=ms&timezone=GMT"
        "&models=ecmwf_ifs&cell_selection=nearest"
    )


def cached(path, url, fetch):
    if not path.exists() and fetch:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.loads(
            subprocess.check_output(["curl", "-fsSL", "--max-time", "60", url])
        )
        if not isinstance(data, list):
            raise ValueError("unexpected response")
        with path.open("x") as f:
            json.dump(dict(url=url, response=data), f, allow_nan=False)
    data = json.loads(path.read_bytes())
    if data["url"] != url:
        raise ValueError(f"changed query: {path}")
    return data["response"]


def inputs(fetch=False):
    registry = cached(ROOT / "projects.json", PROJECTS, fetch)
    sites = locations(load_model("16h"), registry)
    coords = sorted(set(sites.values()))
    weather = cached(ROOT / "ifs.json", query(coords), fetch)
    grid = {}
    for i, (site, data) in enumerate(zip(coords, weather, strict=True)):
        if (
            data.get("location_id", 0) != i
            or max(abs(x - data[k]) for x, k in zip(site, ("latitude", "longitude")))
            > 0.1
        ):
            raise ValueError(f"unexpected weather cell for {site}")
        # Server request processing time differs across identical fetches.
        data.pop("generationtime_ms", None)
        grid[site] = data
    return registry, sites, grid


if __name__ == "__main__":
    records, sites, grid = inputs(fetch=True)
    print(
        len(records),
        "registry records;",
        len(sites),
        "PV rows;",
        len(grid),
        "locations",
    )
