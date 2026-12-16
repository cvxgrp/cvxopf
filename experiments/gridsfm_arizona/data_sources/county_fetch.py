"""Fetch the AZ inputs once, into ignored storage. No implicit network access."""

import argparse
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / "results" / "county_inputs"
ARCHIVE = "https://raw.githubusercontent.com/eudoxys/archive/1a60ec56e415f9581f2ed182f289ff0726ca56bc/archive"
LOADS = "https://raw.githubusercontent.com/eudoxys/loads/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads"
SOURCES = {
    "clusters.csv": (
        ARCHIVE,
        "88c67c5066bdf07e027354408e21ce148554f0c1b85018c6a9a9ec68d105c8f7",
    ),
    "clusters_harmonics.csv": (
        ARCHIVE,
        "4d0cb89be22eea1e7e57fb105540ada135771f74285118d63feacaedf4f49b4a",
    ),
    "estimator.py": (
        LOADS,
        "9dc2d3f548e1fdc3a1cccedf920d752c1d914fe77778c75d9755574dd3d6c926",
    ),
}
COUNTIES = "Apache Cochise Coconino Gila Graham Greenlee La_Paz Maricopa Mohave Navajo Pima Pinal Santa_Cruz Yavapai Yuma".split()


def check_source(name, content):
    if sha256(content).hexdigest() != SOURCES[name][1]:
        raise ValueError(f"{name}: wrong upstream revision")


def files(county):
    return (
        f"loads/AZ/{county}/T_elec_1h_sectors.csv.gz",
        f"loads/AZ/{county}/Estimate_2018.csv.gz",
        f"weather/AZ/{county}/W_2018.csv.gz",
        f"weather/AZ/{county}/W_2024.csv.gz",
    )


def fetch(target, url):
    path = ROOT / target
    if path.exists():
        data = path.read_bytes()
    else:
        with urlopen(url, timeout=30) as response:
            data = response.read()
    if target in SOURCES:
        check_source(target, data)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive_url", help="Base URL supplied by the archive maintainer"
    )
    args = parser.parse_args()
    for name, (base, _) in SOURCES.items():
        fetch(name, f"{base}/{name}")
    for county in COUNTIES:
        for key in files(county):
            fetch(key, f"{args.archive_url.rstrip('/')}/{key}")
        print(county, flush=True)
