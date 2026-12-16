"""Show voltage and distance screens without drawing proposed connections."""

import argparse
from hashlib import sha256
from pathlib import Path

from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
import pandas as pd

from .geography import HERE, RESULTS, inventory, load_counties, read_network


STATIONS_SHA = "b6fd4fec1c63f7b3c1b941a7940e1d9492ea8874d3e2b77be70d1524ec3806b2"
INK = "#20364d"
DISTANT, ABSENT, FEEDER = "#b94612", "#7744a4", "#007973"
# Plant code, shortened label and number offset on the map (points).
GROUPS = [
    (
        "Border hydro • physical shares unresolved",
        DISTANT,
        [
            (8902, "Hoover Dam (AZ)", 15, 9),
            (7179, "Headgate Rock", 17, 5),
        ],
    ),
    (
        "Other sites over 15 km from a matching bus",
        DISTANT,
        [
            (66110, "Babbitt Ranch*", 16, 10),
            (58833, "Red Horse 2", 16, 11),
            (57379, "Poseidon Wind", 16, -9),
            (63349, "OE_AZ1", -14, 10),
            (60285, "Red Horse III", 16, -10),
        ],
    ),
    (
        "Reported voltage absent from the network",
        ABSENT,
        [
            (55372, "Harquahala", -12, 16),
            (55282, "Arlington Valley", -24, -4),
            (67285, "Sun Streams 3", 7, -21),
        ],
    ),
    (
        "Below 69 kV • sites with at least 50 MW",
        FEEDER,
        [
            (6088, "North Loop", -15, 11),
            (59020, "Gila Bend Hybrid", -10, -17),
            (57098, "Dry Lake Wind", -14, 11),
            (62964, "El Sol BESS", 9, 16),
        ],
    ),
]


def draw(sites, buses, spans, counties):
    fig = Figure(figsize=(14, 8.3))
    ax = fig.add_axes([0.015, 0.065, 0.49, 0.82])
    az = counties[counties.STATE == "AZ"]
    az.plot(ax=ax, facecolor="#f5f7f8", edgecolor="#cbd2d4", linewidth=0.65)
    az.dissolve().boundary.plot(ax=ax, color="#798994", linewidth=1)
    ax.set(xlim=(-115.24, -108.65), ylim=(31.15, 37.25))
    ax.set_axis_off()
    xy = buses.loc[spans[["f_bus", "t_bus"]].to_numpy().ravel(), ["lon", "lat"]]
    ax.add_collection(
        LineCollection(
            xy.to_numpy().reshape(-1, 2, 2), colors="#a0b2c0", linewidths=0.65
        )
    )
    ax.scatter(buses.lon, buses.lat, s=3, c="#849cad", lw=0)
    low = sites[sites.screen == "below_network"]
    ax.scatter(
        low.longitude,
        low.latitude,
        s=30,
        marker="o",
        color=FEEDER,
        edgecolor="white",
        linewidth=0.5,
        zorder=4,
    )
    ax.plot([-115, -113.95], [31.47] * 2, color=INK, lw=1)
    ax.text(-114.475, 31.54, "100 km", ha="center", color=INK, fontsize=9)
    table = fig.add_axes([0.52, 0.055, 0.465, 0.815])
    table.set(xlim=(0, 1), ylim=(0, 1))
    table.set_axis_off()
    fig.text(
        0.04,
        0.93,
        "Arizona plant connection screens",
        color=INK,
        fontsize=21,
        weight="bold",
    )
    fig.text(
        0.04,
        0.89,
        "July 2024   /   Plant locations only, no bus assignments",
        fontsize=12,
        color="#526578",
    )
    for x, title in [(0.076, "Plant"), (0.665, "MW"), (0.815, "kV"), (0.985, "km")]:
        table.text(
            x,
            0.985,
            title,
            ha="left" if x < 0.5 else "right",
            color=INK,
            fontsize=11,
            weight="bold",
        )
    selected = sites[
        (sites.screen.isin(["distant", "no_modeled_voltage"]))
        | ((sites.screen == "below_network") & (sites.reference_mw >= 50))
    ]
    if set(selected.index) != {i for _, _, group in GROUPS for i, _, _, _ in group}:
        raise ValueError("update plant labels to match the screen")
    y = 0.968
    number = 0
    for heading, color, group in GROUPS:
        table.axhline(y, color="#cbd2d4", lw=0.8)
        y -= 0.036
        table.text(0.01, y, heading, color=color, fontsize=11, weight="bold")
        for code, name, dx, dy in group:
            row = sites.loc[code]
            number += 1
            y -= 0.044
            point = (row.longitude, row.latitude)
            ax.scatter(*point, s=42, color=color, edgecolor="white", lw=0.7, zorder=5)
            ax.annotate(
                str(number),
                point,
                (dx, dy),
                textcoords="offset points",
                ha="center",
                va="center",
                fontsize=9,
                color="white",
                weight="bold",
                bbox=dict(boxstyle="circle,pad=.27", fc=color, ec="white", lw=0.7),
                arrowprops=dict(
                    arrowstyle="-", color=color, lw=1, shrinkA=0, shrinkB=2
                ),
                zorder=6,
            )
            table.text(0.01, y, str(number), color=color, fontsize=11, weight="bold")
            table.text(0.076, y, name, color=INK, fontsize=11)
            mw = row.reference_mw if pd.notna(row.reference_mw) else row.unresolved_mw
            km = f"{row.km_1:.1f}" if pd.notna(row.km_1) else "—"
            for x, value in [
                (0.665, f"{mw:,.1f}"),
                (0.815, row.voltages_kv),
                (0.985, km),
            ]:
                table.text(x, y, value, color=INK, ha="right", fontsize=11)
        y -= 0.019
    table.text(
        0.01,
        y - 0.012,
        f"All {len(low)} sub-69 kV sites shown in teal",
        color=FEEDER,
        fontsize=10,
    )
    table.text(
        0.01,
        y - 0.051,
        "* July start unresolved. MW are nameplate ratings.",
        color=INK,
        fontsize=10,
    )
    table.text(
        0.01,
        y - 0.086,
        "km to nearest same-voltage bus;  —  no voltage match",
        color=INK,
        fontsize=10,
    )
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shp", type=Path)
    parser.add_argument("--output", type=Path, default=RESULTS)
    args = parser.parse_args()
    path = HERE / "STATIONS.csv"
    if sha256(path.read_bytes()).hexdigest() != STATIONS_SHA:
        raise ValueError("changed station screen")
    sites = pd.read_csv(path, index_col="plant_code", dtype={"voltages_kv": str})
    buses, spans = inventory(read_network(RESULTS / "network.json"))
    draw(sites, buses, spans, load_counties(args.shp)).savefig(
        args.output / "STATION_MAP.png", dpi=180
    )
