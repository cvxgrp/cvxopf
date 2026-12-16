"""Prepare the 27 hourly PV upper bounds, independent of the OPF environment."""

from collections import Counter
from hashlib import sha256
from importlib.metadata import version
import json
import platform
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd
import pvlib

from ..generator_sources.audit import workbook
from ..snapshots import load_model
from . import solar_weather as weather

EIA_ARCHIVE = "0aaae04812cd4ab87a3e346bdf93848a3cc15053fd4dc2a4cf82d2aeac95f12b"
FROZEN = Path(__file__).resolve().parents[1] / "SOLAR_INPUTS.json"
START = pd.Timestamp("2024-07-15T07:00:00Z")
CLOCK = pd.date_range(START, periods=168, freq="h")
PACO = 1.0  # calculate per unit of AC nameplate; scale to the unit only once
ETA = 0.96


def inventory():
    book = workbook(
        "battery_sources/eia8602024.zip", EIA_ARCHIVE, "3_3_Solar_Y2024.xlsx"
    )
    records = {}
    fleet = []
    for n, r in enumerate(book["Operable"].iter_rows(min_row=3, values_only=True), 3):
        if r[4] != "AZ" or r[7] != "OP" or r[9] != "PV" or (r[16], r[15]) >= (2024, 7):
            continue
        # Form 860, Operable: M (AC), S/U (tracking/fixed), AC:AE (geometry, DC).
        key = str(r[2]), str(r[6]).strip()
        if key in records:
            raise ValueError(f"duplicate unit {key}")
        records[key] = dict(
            row=n,
            ac=r[12],
            tracking=r[18] == "Y",
            fixed=r[20] == "Y",
            azimuth=r[28],
            tilt=r[29],
            dc=r[30],
        )
        if r[12] >= 50:
            fleet.append(records[key])
    book.close()
    ratios = [u["dc"] / u["ac"] for u in fleet if u["tracking"]]
    if (len(fleet), len(ratios), median(ratios)) != (23, 19, 1.252):
        raise ValueError("proxy reference fleet changed")
    return records, round(median(ratios), 2)


def equipment(g, units, typical):
    """Use EIA equipment at unit level, separate project evidence and proxies."""
    key = g.get("eia_plant_id"), g.get("eia_generator_id")
    if key[1]:
        u = units[key]
        if (
            not np.isclose(u["ac"], 100 * g["pmax_nameplate"])
            or u["tracking"] == u["fixed"]
        ):
            raise ValueError(f"mismatched EIA unit: {key}")
        # EIA's module angle at a tracker isn't its rotation axis.
        return dict(
            source="EIA unit",
            eia_row=u["row"],
            dc_ac=u["dc"] / u["ac"],
            fixed_deg=[u["tilt"], u["azimuth"]] if u["fixed"] else None,
        )
    if g["index"] == 56:
        if g["name"] != "Chirreon" or g["pmax_nameplate"] != 0.1:
            raise ValueError("Chirreon identity")
        return dict(source="Chirreon project", dc_ac=13 / 10, fixed_deg=None)
    return dict(source="bus proxy", dc_ac=typical, fixed_deg=None)


def hourly(data):
    """IFS radiative averages are labeled at interval end; T and wind are instants."""
    h = data["hourly"]
    raw = pd.date_range(START.normalize(), periods=192, freq="h")
    if (
        data["utc_offset_seconds"] != 0
        or data["hourly_units"] != {"time": "iso8601", **weather.FIELDS}
        or h["time"] != raw.strftime("%Y-%m-%dT%H:%M").tolist()
    ):
        raise ValueError("expected complete UTC weather and original units")
    a = np.array([h[k] for k in weather.FIELDS], dtype=float)
    if (
        a.shape != (5, 192)
        or not np.isfinite(a).all()
        or (a[1:] < 0).any()
        or (a[3] > a[2]).any()
        or np.any((a[2] == 0) & (a[4] > 0))
    ):
        raise ValueError("invalid meteorology")
    t = raw.get_indexer(CLOCK)
    averages = (a[:2, t] + a[:2, t + 1]) / 2
    ghi, dhi, dni = a[2:, t + 1]
    if np.any(ghi.reshape(7, 24)[:, [0, 1, 2, 3, 4, 20, 21, 22, 23]]) or not np.all(
        ghi.reshape(7, 24).sum(1) > 0
    ):
        raise ValueError("inconsistent Arizona daylight clock")
    return averages[0], averages[1], ghi, dhi, dni


def model_site(site, data, unit):
    """Evaluate REGROW-style transposition and cell heating, then invert to AC."""
    ta, wind, ghi, dhi, dni = hourly(data)
    # Integrate partial sunset/sunrise intervals without treating a full hour's
    # irradiance as instantaneous at a midpoint possibly below the horizon.
    samples = pd.date_range(
        START + pd.Timedelta(seconds=150), periods=168 * 12, freq="5min"
    )
    sun = pvlib.solarposition.get_solarposition(
        samples, *site, altitude=data["elevation"]
    )
    zen = sun.apparent_zenith.to_numpy().reshape(168, 12)
    daylight = zen < 90
    fraction = daylight.mean(axis=1)
    if np.any((ghi > 0) & (fraction == 0)):
        raise ValueError(f"irradiance without daylight {site}")
    # Hold radiation constant within the sunlit portion, conserving the hourly
    # input energy. Evaluate geometry at five-minute subinterval midpoints.
    hours, slots = np.nonzero(daylight & (ghi > 0)[:, None])
    weight = fraction[hours]
    z = zen[hours, slots]
    az = sun.azimuth.to_numpy().reshape(168, 12)[hours, slots]
    if unit["fixed_deg"] is None:
        angles = pvlib.tracking.singleaxis(
            z, az, axis_tilt=0, axis_azimuth=180, max_angle=60, backtrack=True, gcr=0.4
        )
        tilt, facing = angles["surface_tilt"], angles["surface_azimuth"]
    else:
        tilt, facing = unit["fixed_deg"]
    extra = pvlib.irradiance.get_extra_radiation(samples).to_numpy()[hours * 12 + slots]
    poa = pvlib.irradiance.get_total_irradiance(
        tilt,
        facing,
        z,
        az,
        dni[hours] / weight,
        ghi[hours] / weight,
        dhi[hours] / weight,
        dni_extra=extra,
        airmass=pvlib.atmosphere.get_relative_airmass(z),
        albedo=0.2,
        model="perez",
    )
    aoi = pvlib.irradiance.aoi(tilt, facing, z, az)
    effective = poa["poa_direct"] * pvlib.iam.physical(aoi, n=1.5) + poa["poa_diffuse"]
    cell = pvlib.temperature.sapm_cell(
        poa["poa_global"],
        ta[hours],
        wind[hours],
        **pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"][
            "open_rack_glass_glass"
        ],
    )
    dc = pvlib.pvsystem.pvwatts_dc(effective, cell, unit["dc_ac"], -0.0047)
    ac = pvlib.inverter.pvwatts(dc, pdc0=PACO / ETA, eta_inv_nom=ETA)
    if not (
        np.isfinite(dc).all()
        and (dc >= 0).all()
        and (ac >= 0).all()
        and (ac <= PACO).all()
        and (ac <= dc + 1e-12).all()
    ):
        raise ValueError("invalid power conversion")
    return np.bincount(hours, weights=ac, minlength=168) / 12


def digest(data):
    return sha256(
        json.dumps(data, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def build():
    projects, sites, grid = weather.inputs()
    registry = {str(p["eia_id"]): p for p in projects}
    model = load_model("16h")
    units, typical = inventory()
    records = []
    for i, site in sites.items():
        g = model["gen"][str(i)]
        unit = equipment(g, units, typical)
        cell = grid[site]
        shape = model_site(site, cell, unit)
        mw = g["pmax_nameplate"] * model["baseMVA"]
        records.append(
            dict(
                gen=i,
                bus=g["gen_bus"],
                ac_mw=mw,
                site=list(site),
                grid=[cell["latitude"], cell["longitude"], cell["elevation"]],
                project=registry[g["eia_plant_id"]]["case_id"]
                if g.get("eia_generator_id")
                else None,
                plant=g.get("eia_plant_id"),
                unit=g.get("eia_generator_id"),
                **unit,
                cap_mw=np.round(mw * shape, 6).tolist(),
            )
        )
    if Counter(r["source"] for r in records) != {
        "EIA unit": 9,
        "Chirreon project": 1,
        "bus proxy": 17,
    }:
        raise ValueError("incomplete roster")
    return dict(
        utc_start=CLOCK.strftime("%Y-%m-%dT%H:%M:%SZ").tolist(),
        unchanged=[14],
        uspvdb=weather.PROJECTS,
        projects_sha256=digest(projects),
        weather=weather.query(sorted(grid)),
        weather_sha256=digest(list(grid.values())),
        attribution="ECMWF IFS via Open-Meteo (CC BY 4.0), hourly weather processed with pvlib",
        eia860_sha256=EIA_ARCHIVE,
        preparation={
            p.name: sha256(p.read_bytes()).hexdigest()
            for p in (
                Path(__file__),
                Path(weather.__file__),
                FROZEN.parent / "generator_sources/audit.py",
            )
        },
        versions=dict(
            python=platform.python_version(),
            **{
                k: version(k) for k in ("pvlib", "pandas", "numpy", "scipy", "openpyxl")
            },
        ),
        rows=records,
    )


if __name__ == "__main__":
    record = build()
    content = (
        json.dumps(record, sort_keys=True, allow_nan=False, indent=2) + "\n"
    ).encode()
    if FROZEN.exists():
        if FROZEN.read_bytes() != content:
            raise ValueError("reconstructed PV inputs differ")
    else:
        with FROZEN.open("xb") as stream:
            stream.write(content)
    print("PV available MWh:", sum(sum(r["cap_mw"]) for r in record["rows"]))
    print("SHA-256:", sha256(content).hexdigest())
