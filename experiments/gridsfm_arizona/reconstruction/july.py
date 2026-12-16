"""July 2024 Arizona study intervals; EIA-930 keys denote UTC hour endings."""

from datetime import datetime, timezone, timedelta
import pandas as pd

MST = timezone(timedelta(hours=-7))
REPORTERS = ("AZPS", "SRP", "TEPC")


def clock():
    local = pd.date_range(datetime(2024, 7, 1, tzinfo=MST), periods=744, freq="h")
    start = local.tz_convert("UTC")
    return pd.DataFrame(
        {
            "start_mst": local,
            "start_utc": start,
            "end_utc": start + pd.Timedelta(hours=1),
        }
    )


def week_mask(intervals):
    return intervals.start_mst.dt.day.between(15, 21)
