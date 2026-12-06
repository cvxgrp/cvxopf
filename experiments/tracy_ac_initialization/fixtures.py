"""Sample fresh Tracy days and build their shared, solver-free inputs."""

from dataclasses import replace
from datetime import date, timedelta
import math

import numpy as np

from experiments.case118_tracy_2021 import e3_prepared, prepare
from experiments.ac_spatial_vectorization import run, socp_start_study


SEED = 20261205
YEAR = date(2021, 1, 1)
BATCHES = ("pilot", "confirmation")
CELLS = ("low-low", "low-high", "high-low", "high-high")
SELECTION = prepare.HERE / "e3_selection/selection.json"
PLAN = "tracy-days-v1"


def historical_windows():
    return sorted((p["candidates"][0]["start"], p["candidates"][0]["stop"])
                  for p in run.read(SELECTION)["periods"])


def eligible_days(windows):
    if len(windows) != 4 or len({a for a, _ in windows}) != 4 or any(
        b - a != 24 or not 0 <= a < b <= 8760 for a, b in windows
    ):
        raise ValueError("Expected the four historical 24-hour windows")
    months = {str(month): [] for month in range(1, 13)}
    for index in range(365):
        if not any(24 * index < stop and start < 24 * (index + 1) for start, stop in windows):
            months[str((YEAR + timedelta(days=index)).month)].append(index)
    if sum(map(len, months.values())) != 357:
        raise ValueError("Historical exclusions must leave 357 eligible days")
    return months


def sample(batteries):
    windows = historical_windows()
    months = eligible_days(windows)
    streams = {name: np.random.Generator(np.random.PCG64(np.random.SeedSequence([SEED, n])))
               for n, name in enumerate(("dates", "endpoints", "order"))}
    dates, endpoints, order = streams.values()
    days = dict(zip(BATCHES, ([], []), strict=True))
    for candidates in months.values():
        for batch, day in zip(BATCHES, dates.choice(candidates, size=2, replace=False), strict=True):
            days[batch].append(int(day))
    fleets = [(row.device_id, float(row.capacity_mwh), float(row.apparent_power_rating_mva))
              for row in batteries.itertuples()]
    ids = [device for device, _, _ in fleets]
    if len(ids) != 27 or len(set(ids)) != 27:
        raise ValueError("Expected 27 ordered Tracy batteries")
    batches = {}
    for batch, selected in days.items():
        diagnostics = [int(dates.choice(selected[q:q + 3])) for q in range(0, 12, 3)]
        quarters = dates.choice(4, size=2, replace=False)
        repeats = [int(dates.choice(selected[3 * q:3 * q + 3])) for q in quarters]

        def pair(day, cell, u, v):
            day_date = YEAR + timedelta(days=day)
            initial = [u * capacity for _, capacity, _ in fleets]
            terminal = [v * capacity for _, capacity, _ in fleets]
            for (_, capacity, rating), a, b in zip(fleets, initial, terminal, strict=True):
                check_reachability(a, b, capacity, rating, 24, 1.)
            return dict(id=f"{day_date}:{cell}", date=day_date.isoformat(), month=day_date.month,
                        start=24 * day, stop=24 * (day + 1), cell=cell, u=u, v=v,
                        initial_soc_mwh=initial, terminal_soc_mwh=terminal)

        neutral = {day: pair(day, "neutral", .5, .5) for day in selected}
        cases = []
        for day in diagnostics:
            levels = [float(endpoints.uniform(a, b)) for a, b in ((0., .5), (.5, 1.)) * 2]
            corners = [(u, v) for u in levels[:2] for v in levels[2:]]
            cases.extend(pair(day, cell, u, v) for cell, (u, v) in zip(CELLS, corners, strict=True))
        for group in (list(neutral.values()), cases):
            for index, first in zip(order.permutation(len(group)),
                                    [True, False] * (len(group) // 2), strict=True):
                group[index]["ordinary_first"] = first
        for day in repeats:
            original = neutral[day]
            cases.append(dict(pair(day, "repeat", .5, .5), repeat_of=original["id"],
                              ordinary_first=not original["ordinary_first"]))
        batches[batch] = [neutral[int(day)] for day in order.permutation(selected)] + [
            cases[index] for index in order.permutation(len(cases))]
    return dict(schema=PLAN, seed=SEED, generator="PCG64", streams=list(streams),
                numpy_version=np.__version__, windows=[list(w) for w in windows], excluded=8,
                eligible=months, storage_device_ids=ids, batches=batches)


def check_reachability(a, b, capacity, rating, periods, delta):
    if (not all(math.isfinite(x) for x in (a, b, capacity, rating, delta))
            or capacity <= 0 or rating <= 0 or delta <= 0 or not 0 <= a <= capacity
            or not 0 <= b <= capacity or abs(b - a) > periods * delta * rating):
        raise ValueError("Invalid or device-only unreachable battery endpoints")


def work(pairs):
    return [dict(id=socp_start_study.unit_id(pair["id"], phase), fixture=pair["id"],
                 phase=phase, revision="combined")
            for pair in pairs for phase in (socp_start_study.PHASES if pair["ordinary_first"]
                                             else ("donor", "seeded", "solve"))]


def kwargs_for(prepared, pair, ids):
    arm = dict(window=pair["date"], start=pair["start"], stop=pair["stop"], rho=1/3,
               throughput=.01, formulation="ac", initial_soc_mwh=pair["initial_soc_mwh"],
               terminal_soc_mwh=pair["terminal_soc_mwh"])
    return e3_prepared.kwargs_for_arm(prepared, arm, ids, assembly="component_first")


def physical_record(kwargs):
    neutral = dict(kwargs, options=replace(kwargs["options"], numerical_preparation=e3_prepared.NumericalPreparation()))
    neutral.pop("formulation")
    return e3_prepared.e3.input_digest(neutral)
