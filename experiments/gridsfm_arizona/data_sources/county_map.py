"""Rebuild the bus/county crosswalk with the REGROW county polygons."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from .. import inputs

SHAPES = {
    ".shp": "e4ac8285586b1284d10f52360df633aac8dc7e2624c16df361f8dbb768d4d375",
    ".shx": "c628fca487732d617e63a3bd1a5b87399e88edc2da5c1bde7c865ae58115e43e",
    ".prj": "f92a8f3964b01f8797721b2ad0cb5c28c5ea47c20ac4ed5d19a1c8006bc8443a",
    ".dbf": "cf2d7b9e043ba9e3db9523515c6870134a068f5017ceaef14b1511680112b15a",
}
MAP = Path(__file__).with_name("AZ_COUNTIES.json")


def reconstruct(shp):
    import geopandas as gpd

    for ext, expected in SHAPES.items():
        if sha256(shp.with_suffix(ext).read_bytes()).hexdigest() != expected:
            raise ValueError(f"changed REGROW {ext}")
    borders = gpd.read_file(shp)
    az = borders[borders.STATE == "AZ"]
    if len(az) != 15 or az.crs.to_epsg() != 4269:
        raise ValueError("expected 15 Arizona county polygons (NAD83)")
    model, _ = inputs.load_inputs(inputs.INPUT_DIR)
    buses = list(model["bus"].values())
    points = gpd.GeoDataFrame(
        {"id": [b["bus_i"] for b in buses]},
        geometry=gpd.points_from_xy(
            [b["lon"] for b in buses], [b["lat"] for b in buses]
        ),
        crs=4326,
    ).to_crs(az.crs)
    hits = points.sjoin(az, how="left", predicate="within")
    if len(hits) != 730 or hits.id.nunique() != 730 or hits.FIPS.isna().any():
        raise ValueError("unmatched or ambiguous bus")
    pairs = sorted(zip(hits.id, hits.FIPS, strict=True))
    if sha256(json.dumps(pairs, separators=(",", ":")).encode()).hexdigest() != (
        "4d9441e3b3791c13ee5c63c7940b2b5321e49735203b74223a42fad8f5bfa31a"
    ):
        raise ValueError("disagrees with independent bus/FIPS check")
    return {
        code: dict(
            county=name.replace(" ", "_"), buses=[i for i, c in pairs if c == code]
        )
        for code, name in sorted(zip(az.FIPS, az.COUNTYNAME, strict=True))
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shp", type=Path)
    content = (
        json.dumps(reconstruct(parser.parse_args().shp), sort_keys=True) + "\n"
    ).encode()
    if MAP.exists():
        if content != MAP.read_bytes():
            raise ValueError("changed county allocation")
    else:
        with MAP.open("xb") as f:
            f.write(content)
    print(sha256(content).hexdigest())
