"""Retrieve only row groups overlapping July from the public PUDL EIA-930 tables."""

import argparse
from hashlib import sha256
import io
from pathlib import Path
from urllib.request import Request, urlopen

import pyarrow.parquet as pq

from .july import clock, REPORTERS

ROOT = Path(__file__).resolve().parents[1] / "results" / "reconstruction" / "exchange"
BASE = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/v2026.12.0/core_eia930__hourly_"
SOURCES = {
    "interchange": (75221114, "7ac2af19b3f7d434d923d9c020082213"),
    "operations": (92974649, "065d0a2e14803c09e7d633fc8d710626"),
}
BA = "balancing_authority_code_eia"
ADJ = "balancing_authority_code_adjacent_eia"
VALUE = "interchange_reported_mwh"
DT = "datetime_utc"
PINS = {
    "interchange.74958970-75221114.bin": "0e902ab1910b083ce67f71a114a6103fbb29bb06763fa854fa50b1b9532bbe0b",
    "interchange.57140363-64986321.bin": "a9ec440841bf7b6bf94bc8ebc057ea339d28e42bb0280527e0b6e4572de86ca8",
    "operations.92712505-92974649.bin": "9474ca365363ab3f2234bd60210e2c37ef3ec5cfc160548dbc67ea58e0a4d48a",
    "operations.72383645-78360783.bin": "6e6eed04fd4fa3002a10ad3f30b6908d717cb47673043c4a0a7da7505d8aba23",
}


def chunk(table, first, stop, fetch):
    size, tag = SOURCES[table]
    path = ROOT / f"{table}.{first}-{stop}.bin"
    if not path.exists() and fetch:
        query = Request(
            BASE + table + ".parquet",
            headers={"Range": f"bytes={first}-{stop - 1}", "If-Match": f'"{tag}"'},
        )
        with urlopen(query, timeout=60) as response:
            if (
                response.status != 206
                or response.headers["Content-Range"]
                != f"bytes {first}-{stop - 1}/{size}"
                or response.headers["ETag"].strip('"') != tag
            ):
                raise ValueError("changed PUDL response")
            data = response.read()
        if sha256(data).hexdigest() != PINS[path.name]:
            raise ValueError("changed response")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
    data = path.read_bytes()
    if sha256(data).hexdigest() != PINS[path.name]:
        raise ValueError(f"changed range: {path.name}")
    return data


def load(table, fetch=False):
    size, _ = SOURCES[table]
    start = size - 262144
    foot = chunk(table, start, size, fetch)
    meta = pq.read_metadata(io.BytesIO(foot))
    times = clock().end_utc.dt.tz_localize(None)
    groups = []
    for i in range(meta.num_row_groups):
        col = meta.row_group(i).column(meta.schema.names.index(DT))
        stats = col.statistics
        if not stats or not stats.has_min_max:
            raise ValueError("cannot select by hour")
        if stats.max >= times.min() and stats.min <= times.max():
            groups.append(i)
    begin = meta.row_group(min(groups)).column(0).dictionary_page_offset
    end = meta.row_group(max(groups) + 1).column(0).dictionary_page_offset
    # Preserve original Parquet offsets in memory. Populate only the required
    # complete row groups and metadata; never expose a partial archive as input.
    buf = io.BytesIO()
    buf.seek(begin)
    buf.write(chunk(table, begin, end, fetch))
    buf.seek(start)
    buf.write(foot)
    columns = [DT, BA, VALUE] + (
        [ADJ]
        if table == "interchange"
        else ["demand_reported_mwh", "net_generation_reported_mwh"]
    )
    data = pq.ParquetFile(buf).read_row_groups(groups, columns=columns).to_pandas()
    keys = [DT, BA]
    keep = data[BA].isin(REPORTERS)
    if table == "interchange":
        keys.append(ADJ)
        keep |= data[ADJ].isin(REPORTERS)
    frame = data[keep & data[DT].isin(times)].copy()
    if frame.duplicated(keys).any():
        raise ValueError("duplicate reporter times")
    frame[DT] = frame[DT].dt.tz_localize("UTC")
    return frame.sort_values(keys).rename(
        columns={
            DT: "end_utc",
            BA: "reporter",
            ADJ: "other",
            VALUE: "interchange",
            "demand_reported_mwh": "demand",
            "net_generation_reported_mwh": "generation",
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    for table in SOURCES:
        data = load(table, args.fetch)
        print(table, len(data), data.isna().sum().to_dict())
        print(data.groupby(["reporter"]).count())
        print(sha256(data.to_csv(index=False).encode()).hexdigest())
