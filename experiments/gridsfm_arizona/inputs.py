"""Fetch or read the two immutable public inputs. Reading never uses the network."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

REVISION = "2d770f48cb79cd8e5eae662a780edcb3ecec6c14"
BASE_URL = f"https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/resolve/{REVISION}/16h"
INPUT_DIR = Path(__file__).parent / "results" / "inputs"
MODEL = "arizona_model.json"
REFERENCE = "arizona_ac_results.json"
SHA256 = {
    MODEL: "708b754fe4e52ff50cf7dd7dae1d8274740cf816eeedb43abb20988f817d6965",
    REFERENCE: "29f39b20835a9d450c8b804e342a0c51832d6778611d184fc51bb96da8553fad",
}


def _verify(name: str, data: bytes) -> bytes:
    actual = hashlib.sha256(data).hexdigest()
    if actual != SHA256[name]:
        raise ValueError(f"{name}: expected SHA-256 {SHA256[name]}, got {actual}")
    return data


def fetch(directory: Path) -> None:
    """Download only missing files; never overwrite an existing, unverified file."""
    directory.mkdir(parents=True, exist_ok=True)
    for name in SHA256:
        path = directory / name
        if path.exists():
            _verify(name, path.read_bytes())
            continue
        with urlopen(f"{BASE_URL}/{name}", timeout=60) as response:
            data = _verify(name, response.read())
        with path.open("xb") as out:
            out.write(data)


def load_inputs(directory: Path) -> tuple[dict, dict]:
    def read(name: str) -> dict:
        path = directory / name
        if not path.exists():
            raise FileNotFoundError(
                f"{path} is missing. Run the experiment with --fetch first."
            )
        return json.loads(_verify(name, path.read_bytes()))

    return read(MODEL), read(REFERENCE)
