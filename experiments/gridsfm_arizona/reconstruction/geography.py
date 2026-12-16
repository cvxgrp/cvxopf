"""Map the independent network, without changing its buses or adding ties."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd

from .network import components, station_groups

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "reconstruction"
SHAPES = {
    ".shp": "e4ac8285586b1284d10f52360df633aac8dc7e2624c16df361f8dbb768d4d375",
    ".shx": "c628fca487732d617e63a3bd1a5b87399e88edc2da5c1bde7c865ae58115e43e",
    ".prj": "f92a8f3964b01f8797721b2ad0cb5c28c5ea47c20ac4ed5d19a1c8006bc8443a",
    ".dbf": "cf2d7b9e043ba9e3db9523515c6870134a068f5017ceaef14b1511680112b15a",
}


def load_counties(shp):
    import geopandas as gpd

    for ext, expected in SHAPES.items():
        if sha256(shp.with_suffix(ext).read_bytes()).hexdigest() != expected:
            raise ValueError(f"changed REGROW {ext}")
    counties = gpd.read_file(shp)
    if counties.crs.to_epsg() != 4269 or (counties.STATE == "AZ").sum() != 15:
        raise ValueError("expected 15 Arizona counties in NAD83")
    return counties


def read_network(path):
    # The bus table alone cannot detect a missing parallel circuit.
    data = path.read_bytes()
    expected = json.loads((HERE / "NETWORK.json").read_bytes())["sha256"][
        "network.json"
    ]
    if sha256(data).hexdigest() != expected:
        raise ValueError("changed network; rebuild with network --verify")
    return json.loads(data)


def inventory(network):
    """Give provisional sites and in-service islands stable, distinct keys."""
    buses = pd.DataFrame(network["bus"].values()).set_index("bus_i").sort_index()
    buses = buses[["name", "base_kv", "lat", "lon"]].copy()
    for name, groups in [
        ("site", station_groups(network)),
        ("component", components(network)),
    ]:
        buses[name] = {i: group[0] for group in groups for i in group}
    lines = pd.DataFrame(network["branch"].values())
    external = lines.f_bus.map(buses.site) != lines.t_bus.map(buses.site)
    spans = lines.loc[(lines.br_status == 1) & external].copy()
    spans["kv"] = spans.f_bus.map(buses.base_kv).mask(spans.transformer, 0)
    return buses, spans


def locate(buses, counties):
    """Preserve every external bus. Distances screen proximity, not service."""
    import geopandas as gpd
    import shapely

    points = gpd.GeoDataFrame(
        buses, geometry=gpd.points_from_xy(buses.lon, buses.lat), crs=4326
    ).to_crs(counties.crs)
    az = counties[counties.STATE == "AZ"]
    joined = points.sjoin(az, how="left", predicate="within")
    if joined.FIPS.isna().any() or not joined.index.is_unique:
        raise ValueError("expected exactly one interior Arizona county per bus")
    outline = az.geometry.union_all().boundary
    edges = {
        code: outline.intersection(
            counties[counties.STATE == code].geometry.union_all()
        )
        for code in ("CA", "NV", "UT", "NM")
    }
    # The remaining exterior must be the connected southern boundary.
    edges["MX"] = shapely.line_merge(
        outline.difference(shapely.union_all(list(edges.values())))
    )
    if edges["MX"].geom_type != "LineString" or edges["MX"].bounds[3] > 33:
        raise ValueError("could not isolate Arizona's southern border")
    result = buses.join(joined[["FIPS", "COUNTYNAME"]])
    projected = points.to_crs(26912)
    for code, edge in gpd.GeoSeries(edges, crs=counties.crs).to_crs(26912).items():
        result[f"km_{code}"] = (projected.distance(edge) / 1000).round(3)
    return result


def draw(buses, spans, counties, ties):
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D
    import matplotlib.patheffects as pe

    fig = Figure(figsize=(15, 8))
    grid, border = fig.subplots(1, 2)
    fig.subplots_adjust(left=0.012, right=0.988, top=0.86, bottom=0.03, wspace=0.045)
    az = counties[counties.STATE == "AZ"]
    ink = "#20364d"
    for ax in (grid, border):
        az.plot(ax=ax, facecolor="#f3f5f5", edgecolor="#cbd2d4", linewidth=0.65)
        az.dissolve().boundary.plot(ax=ax, color="#798994", linewidth=1.1)
        ax.set(xlim=(-115.43, -108.45), ylim=(31.06, 37.43))
        ax.set_axis_off()
        for label, x, y in [
            ("NEVADA", -114.85, 36.74),
            ("UTAH", -112.7, 37.2),
            ("MEXICO", -113.2, 31.53),
            ("CALIFORNIA", -115.02, 33.92),
            ("NEW MEXICO", -108.71, 32.05),
        ]:
            ax.text(
                x,
                y,
                label,
                ha="center",
                va="center",
                fontsize=9,
                color="#657983",
                rotation=90 if len(label) > 7 else 0,
            )
        ax.plot([-115.16, -114.1], [31.29] * 2, color=ink, lw=1.4)
        ax.text(-114.63, 31.35, "100 km", fontsize=9, color=ink, ha="center")

    def label(ax, bus, name, dx, dy):
        leader = None
        if ax is grid and max(abs(dx), abs(dy)) >= 10:
            leader = dict(arrowstyle="-", color=ink, linewidth=0.6, shrinkB=3)
        ax.annotate(
            name,
            buses.loc[bus, ["lon", "lat"]],
            (dx, dy),
            textcoords="offset points",
            ha="right" if dx < 0 else "left",
            va="center",
            color=ink,
            fontsize=9,
            arrowprops=leader,
            path_effects=[pe.withStroke(linewidth=3, foreground="white")],
        )

    handles = []
    for kv, color, width in [
        (0, "#677887", 0.85),
        (69, "#8fa6ab", 0.55),
        (115, "#33867d", 0.85),
        (138, "#336895", 1),
        (230, "#154765", 1.25),
        (345, "#874997", 1.6),
        (500, "#d65319", 1.9),
    ]:
        group = spans[spans.kv == kv]
        xy = buses.loc[group[["f_bus", "t_bus"]].to_numpy().ravel(), ["lon", "lat"]]
        style = "-" if kv else "--"
        grid.add_collection(
            LineCollection(
                xy.to_numpy().reshape(-1, 2, 2),
                colors=color,
                linewidths=width,
                linestyles=style,
            )
        )
        handles.append(
            Line2D(
                [],
                [],
                color=color,
                lw=2.2,
                ls=style,
                label=str(kv) if kv else "Mixed kV",
            )
        )
    sites = buses.sort_values("base_kv").drop_duplicates("site", keep="last")
    grid.scatter(
        sites.lon,
        sites.lat,
        s=4 + sites.base_kv / 22,
        color=ink,
        edgecolor="white",
        linewidth=0.4,
        zorder=4,
    )
    handles.append(Line2D([], [], marker="o", ls="", color=ink, label="Site"))
    grid.legend(
        handles=handles[::-1],
        loc="lower center",
        bbox_to_anchor=(0.5, 1),
        frameon=False,
        ncol=len(handles),
        handlelength=1.4,
        handletextpad=0.4,
        columnspacing=0.8,
        fontsize=9,
    )
    for spec in [
        (188, "Glen Canyon", -8, -1),
        (194, "Moenkopi", 7, 7),
        (190, "Flagstaff", 7, 11),
        (94, "Dugas", -10, -8),
        (200, "Coronado", -3, 13),
        (202, "Greenlee", -7, 16),
        (173, "North Gila", 6, -9),
        (217, "Saguaro", -16, -13),
        (123, "Palo Verde", -17, 22),
        (91, "Vail", -21, -21),
    ]:
        label(grid, *spec)

    # Preserve Western endpoint geometry, even when no Arizona bus matches.
    xy = ties[["az_lon", "az_lat", "far_lon", "far_lat"]].to_numpy()
    border.add_collection(
        LineCollection(
            xy.reshape(-1, 2, 2), colors="#607992", linewidths=1.2, linestyles="--"
        )
    )
    for matched, marker, color, name in [
        (False, "s", "#b53e65", "No AZ match"),
        (True, "o", "#006c78", "Matched AZ bus"),
    ]:
        group = ties[ties.az_bus.notna() == matched]
        border.scatter(
            group.az_lon,
            group.az_lat,
            marker=marker,
            s=80 if not matched else 32,
            color=color,
            edgecolor="white",
            linewidth=0.7,
            label=name,
            zorder=4,
        )
    south = buses[buses.km_MX <= 10]
    border.scatter(
        south.lon,
        south.lat,
        marker="^",
        s=40,
        color="#de7314",
        edgecolor="white",
        linewidth=0.6,
        label="Within 10 km of Mexico",
        zorder=4,
    )
    border.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1),
        frameon=False,
        ncol=3,
        fontsize=9,
        handletextpad=0.35,
        columnspacing=1,
    )
    for spec in [
        (189, "Glen Canyon", -9, -9),
        (195, "Kayenta", -5, 7),
        (194, "Moenkopi", 6, -8),
        (154, "Black Mesa", 9, 10),
        (198, "Springerville", -9, 3),
        (202, "Greenlee", -9, -2),
        (574, "Perkins", 7, 3),
        (173, "North Gila", 8, -2),
        (690, "Valencia", -3, 14),
        (742, "Hereford", -4, 10),
        (807, "San Pedro", 3, 10),
    ]:
        label(border, *spec)
    for x, title in [
        (0.25, "Arizona network  ·  nominal voltage (kV)"),
        (0.75, "Western model crossings and Mexico proximity"),
    ]:
        fig.text(
            x, 0.948, title, ha="center", fontsize=15, fontweight="bold", color=ink
        )
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shp", type=Path)
    parser.add_argument(
        "--verify", action="store_true", help="check reviewed bus table"
    )
    parser.add_argument("--output", type=Path, default=RESULTS)
    args = parser.parse_args()
    counties = load_counties(args.shp)
    buses, spans = inventory(read_network(RESULTS / "network.json"))
    geo = locate(buses, counties)
    ties = pd.read_csv(HERE / "BORDER.csv")
    drawing = draw(geo, spans, counties, ties)
    if args.verify and geo.to_csv().encode() != (HERE / "GEOGRAPHY.csv").read_bytes():
        raise SystemExit("inventory differs from GEOGRAPHY.csv")
    geo.to_csv(args.output / "GEOGRAPHY.csv")
    drawing.savefig(args.output / "GEOGRAPHY.png", dpi=180)
