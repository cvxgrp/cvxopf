"""Offline Eudoxys TSGAM replay. Run only in the separate data environment."""

import argparse
from hashlib import sha256
from importlib import metadata, util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd

from .county_fetch import COUNTIES, ROOT, SOURCES, check_source, files

TARGET = "elec_total_MW"
WEATHER = ["temperature_degF", "humidity_pc"]
SECTORS = ["residential", "commercial", "industrial", "agricultural"]
WEEK = pd.date_range("2024-07-15 07:00", periods=168, freq="h", tz="UTC")


def read_year(key, year):
    frame = pd.read_csv(ROOT / key, index_col="timestamp", parse_dates=["timestamp"])
    hours = pd.date_range(
        f"{year}-01-01", f"{year + 1}-01-01", freq="h", tz="UTC", inclusive="left"
    )
    if (
        not frame.index.equals(hours.as_unit(frame.index.unit))
        or not np.isfinite(frame.to_numpy()).all()
    ):
        raise ValueError(f"invalid UTC hours or data in {key}")
    return frame


def weather(state, county, year):
    if state != "AZ" or year not in (2018, 2024):
        raise ValueError("unexpected weather request")
    paths = files(county.replace(" ", "_"))
    return read_year(paths[2 if year == 2018 else 3], year)[WEATHER]


def training_frame(names, state, county, enduse):
    if state != "AZ" or names != SECTORS or enduse != TARGET:
        raise ValueError("unexpected training target")
    df = read_year(files(county.replace(" ", "_"))[0], 2018)
    # Match the right-associated sum in Estimator._load_sectors.
    y = sum(df[f"elec_{s}_MW"] for s in reversed(names))
    if (
        (df.elec_transportation_MW != 0).any()
        or (y <= 0).any()
        or not np.allclose(y, df[TARGET], atol=1e-8, rtol=0)
    ):
        raise ValueError(f"{county}: inconsistent 2018 sectors")
    return y.to_frame(TARGET)


def estimator():
    """Use the pinned estimator as-is except for reading the archived input frames."""
    for name in SOURCES:
        check_source(name, (ROOT / name).read_bytes())
    spec = util.spec_from_file_location("az_estimator", ROOT / "estimator.py")
    module = util.module_from_spec(spec)
    # The upstream module imports live data providers at import time.
    # Supply the same frames offline; prevent fallback to any live download.
    providers = {"weather": SimpleNamespace(Weather=weather)}
    for cls in ("Residential", "Commercial", "Agriculture", "Industry"):
        providers[f"loads.{cls.lower()}"] = SimpleNamespace(**{cls: None})
    if providers.keys() & sys.modules.keys():
        raise RuntimeError("use a fresh data-preparation process")
    sys.modules.update(providers)
    try:
        spec.loader.exec_module(module)
    finally:
        for name in providers:
            del sys.modules[name]

    class Archived(module.Estimator):
        @classmethod
        def _load_sectors(cls, sectors, state, county, enduse):
            return training_frame(sectors, state, county, enduse)

    return Archived, module.EstimatorConfig


def configuration(county):
    clusters = pd.read_csv(ROOT / "clusters.csv").set_index("county_st")
    medoid = clusters.loc[county + " AZ", "medoid"]
    settings = pd.read_csv(ROOT / "clusters_harmonics.csv").set_index("medoid")
    return medoid, settings.loc[medoid, ["yearly", "weekly", "daily"]].astype(
        int
    ).tolist()


def context():
    paths = [ROOT / name for name in SOURCES]
    paths.extend(ROOT / f for name in COUNTIES for f in files(name))
    return {
        "sha256": {
            str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in paths
        },
        "preparation_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "python": sys.version,
        "packages": {d.name: d.version for d in metadata.distributions()},
        "source": {
            name: json.loads(metadata.distribution(name).read_text("direct_url.json"))
            for name in ("tsgam-estimator", "signaldecomp")
        },
    }


def derive(county, year, model, config):
    label = county.replace("_", " ")
    medoid, harmonics = configuration(label)
    settings = config(harmonics=harmonics, enduse=TARGET)
    output = model(label + " AZ", [year], config=settings)[TARGET]
    index = weather("AZ", label, year).index
    if not output.index.equals(index):
        raise ValueError("unexpected forecast index")
    # Match archive/loads.py:_estimate. Only initial lags may need filling.
    if not np.isfinite(output.iloc[3:]).all():
        raise ValueError("missing prediction outside leading lags")
    y = output.interpolate(limit_direction="both")
    if not np.isfinite(y).all() or (y <= 0).any():
        raise ValueError(f"{county}: invalid estimates")
    result = dict(
        medoid=medoid, harmonics=harmonics, leading_missing=int(output.isna().sum())
    )
    if year == 2018:
        expected = read_year(files(county)[1], year)[TARGET]
        error = float(np.max(abs(y - expected)))
        if not error <= 1e-8:
            raise ValueError(f"{county}: 2018 mismatch {error} MW")
        result["max_error_mw"] = error
    else:
        result["weekly_mw"] = y.loc[WEEK].tolist()
    return result


def main(year):
    model, config = estimator()
    ctx = context()
    output = ROOT / "estimates"
    output.mkdir(exist_ok=True)
    for y in (2018, 2024):
        if y > year:
            break
        for name in COUNTIES:
            dest = output / f"{name}_{y}.json"
            if dest.exists():
                previous = json.loads(dest.read_bytes())
                if (
                    previous["context"] != ctx
                    or previous["county"] != name
                    or previous["year"] != y
                    or (y == 2018 and not 0 <= previous["max_error_mw"] <= 1e-8)
                ):
                    raise ValueError(f"{dest}: incompatible saved estimate")
                continue
            result = derive(name, y, model, config)
            record = dict(context=ctx, county=name, year=y, **result)
            temp = dest.with_suffix(".tmp")
            temp.write_text(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
            temp.replace(dest)
            print(y, name, result.get("max_error_mw", "saved"), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("year", type=int, choices=[2018, 2024])
    main(parser.parse_args().year)
