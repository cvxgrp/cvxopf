"""Post-inventory comparisons only. Never write or select an assignment."""

import pandas as pd
from . import border
from .stations import GEOD, HERE, verify


def current():
    stations = pd.read_csv(HERE / "STATIONS.csv").set_index("plant_code")
    western = border.read_model("western")
    for code in (7179, 8902, 55282, 55372, 67285):
        site = stations.loc[code]
        choices = []
        for k, bus in western["bus"].items():
            distance = (
                GEOD.inv(site.longitude, site.latitude, bus["lon"], bus["lat"])[2]
                / 1000
            )
            if distance < 5 and bus["base_kv"] in (float(site.voltages_kv), 500):
                choices.append(
                    (round(distance, 3), int(k), bus["base_kv"], bus["name"])
                )
        print(code, site["name"], sorted(choices)[:3])
    return stations


def historical(stations):
    old = HERE.parent / "generator_sources/SOLAR_PLANTS_2024.csv"
    verify(old, "66a4d19c8ea1b08e91c84ae2cbf6e16ca0a2bbbad6364b2394fa8157a3c66585")
    df = pd.read_csv(old)
    selected = df.loc[df.mapping.isin(["existing_solar", "same_plant"])].set_index(
        "plant"
    )
    joined = selected.join(stations, how="left", rsuffix="_new", validate="one_to_one")
    if joined.screen.isna().any():
        raise ValueError("missing July site")
    print(
        joined[
            ["name", "bus", "bus_1", "bus_2", "screen", "july_equipment_mw"]
        ].to_string()
    )
    return joined


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--historical", action="store_true")
    args = cli.parse_args()
    table = current()
    if args.historical:
        historical(table)
