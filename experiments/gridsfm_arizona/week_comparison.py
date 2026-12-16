"""Offline comparison of the two accepted schedules for either Arizona fleet."""

import argparse

import numpy as np

from .day_model import BATTERY_IDS, battery_capacity_mwh
from .day_run import (
    EIA_WEEK,
    WEEK,
    WEEK_LONG,
    accepted,
    check_point,
    read_point,
    run,
    verify_revised_pair,
    verify_week_starts,
)


def trajectories(root, arm):
    """Return energies in MWh and injections in MW, both battery first."""
    folder = root / arm
    p, _ = read_point(folder)
    request = run.read(folder / "request.json")["identity"]
    rows = [request["ids"]["gen"].index(str(k)) for k in BATTERY_IDS]
    power = p["Pg"][rows] * 100.0
    e = p["E_mwh"]
    np.testing.assert_allclose(np.diff(e, axis=1), -power, rtol=0, atol=1e-4)
    return e, power


def summarize(arm, audit, energy, power, *, eia=False):
    cap = battery_capacity_mwh(arm, eia=eia)
    print(arm, "energy capacity (MWh)", sum(cap))
    print("Generator, MWh min, max, charged, discharged, min MW, max MW")
    for k, e, p in zip(BATTERY_IDS, energy, power, strict=True):
        print(
            k,
            *np.round(
                [
                    min(e),
                    max(e),
                    np.maximum(-p, 0).sum(),
                    np.maximum(p, 0).sum(),
                    min(p),
                    max(p),
                ],
                4,
            ),
        )
    selected = np.isin(BATTERY_IDS, (75,) if eia else (51, 60, 75))
    print("Discharge by varied units (MWh)", np.maximum(power[selected], 0).sum())
    print("Other units (MWh)", np.maximum(power[~selected], 0).sum())
    print("Fleet at midnight (MWh)", energy.sum(axis=0)[::24].round(3))
    print("Fleet energy range (MWh)", audit["fleet_energy_range_mwh"])
    print(
        "Daily costs ($)",
        np.array(audit["hourly"]["cost"]).reshape(7, 24).sum(axis=1).round(2),
    )
    for name in ("battery_charge_mw", "battery_discharge_mw"):
        print(
            name,
            "daily sums (MWh)",
            np.array(audit["hourly"][name]).reshape(7, 24).sum(axis=1).round(3),
        )

    for name in (
        "cost",
        "battery_charge_mwh",
        "battery_discharge_mwh",
        "branch_loss_mwh",
        "peak_loading_fraction",
        "interface_min_mw",
        "interface_max_mw",
    ):
        print(name, audit[name])
    print("Fuel (MWh):", audit["dispatch_mwh"])
    bids = sum(audit["cost_by_generator"][str(k)] for k in BATTERY_IDS)
    print("Battery bids ($):", bids, "Other generation ($):", audit["cost"] - bids)
    print(
        "Peak charging/discharging MW:",
        -power.sum(axis=0).min(),
        power.sum(axis=0).max(),
    )


def original_pair():
    root = WEEK.root
    control = accepted(root / "short")
    accepted(root / "long")
    if (
        run.read(root / "long" / "request.json")["identity"]["short_reference"]
        != control["artifacts"]
    ):
        raise ValueError("different control")
    verify_week_starts(root)
    short = check_point(root / "short", study=WEEK)
    mapped = check_point(root / "short", mapped=True, study=WEEK_LONG)
    long = check_point(root / "long", study=WEEK_LONG)
    return short, mapped, long


def compare(*, eia=False):
    root = EIA_WEEK.root if eia else WEEK.root
    short, mapped, long = verify_revised_pair(root) if eia else original_pair()
    print("Short mapped to long ($):", mapped["cost"])
    e1, p1 = trajectories(root, "short")
    e4, p4 = trajectories(root, "long")
    summarize("short", short, e1, p1, eia=eia)
    summarize("long", long, e4, p4, eia=eia)
    saving = short["cost"] - long["cost"]
    print("Savings ($, %):", saving, 100 * saving / short["cost"])
    change = (p4 - p1).sum(axis=0)
    print(
        "Fleet power change long-short: min, max, mean abs (MW)",
        change.min(),
        change.max(),
        np.abs(change).mean(),
    )
    # Equal initial/final fractions give different amounts of starting energy.
    gap = (e4 - e4[:, :1]) - (e1 - e1[:, :1])
    print(
        "Fleet energy change relative to initial: min, max (MWh)",
        gap.sum(axis=0).min(),
        gap.sum(axis=0).max(),
    )
    return e1, p1, e4, p4


def plot(e1, p1, e4, p4, *, eia=False):
    """Compare inventories above the respective initial conditions, not extra endowments."""
    import matplotlib.pyplot as plt

    t = np.arange(169)
    subset = np.isin(BATTERY_IDS, (75,) if eia else (51, 60, 75))
    varied = "#75" if eia else "#51, #60, #75"
    fig, axes = plt.subplots(3, 1, figsize=(12, 7.8), sharex=True)
    fig.subplots_adjust(left=0.12, right=0.983, top=0.859, bottom=0.095, hspace=0.2)
    fig.suptitle("Arizona battery dispatch  ·  July 15–21, 2024", fontsize=17, y=0.976)
    for e, b, color, label, ls in (
        (
            e1,
            p1,
            "#146596",
            f"1 h for {varied}",
            "-",
        ),
        (
            e4,
            p4,
            "#b84810",
            f"4 h for {varied}",
            "--",
        ),
    ):
        delta = e - e[:, :1]
        style = dict(lw=2.05, color=color, ls=ls, label=label)
        axes[0].plot(t, delta.sum(axis=0), **style)
        axes[1].plot(t, delta[subset].sum(axis=0), **style)
        axes[2].stairs(b.sum(axis=0), t, baseline=None, fill=False, **style)

    for ax, label in zip(
        axes,
        (
            "Fleet energy\nvs. start (MWh)",
            ("#75 energy" if eia else "Three units’ energy") + "\nvs. start (MWh)",
            "Fleet power\n(MW)",
        ),
        strict=True,
    ):
        ax.set(xlim=(0, 168))
        ax.set_ylabel(label, fontsize=12)
        ax.tick_params(labelsize=11)
        ax.grid(axis="both", lw=0.65, color=".88")
        ax.axhline(0, color=".65", lw=0.8, zorder=1)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_yticks([-1500, -750, 0, 750, 1500])
    axes[1].set_yticks([-100, 0, 100, 200] if eia else [-400, -200, 0, 200, 400])
    axes[-1].set_xticks(t[::24], [""] * 8)
    axes[-1].set_xticks(
        t[12::24],
        ["Mon 15", "Tue 16", "Wed 17", "Thu 18", "Fri 19", "Sat 20", "Sun 21"],
        minor=True,
    )
    axes[-1].tick_params(axis="x", which="minor", length=0, labelsize=12, pad=7)
    axes[-1].set_xlabel("Arizona local time (MST)", labelpad=7, fontsize=11)
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc="upper center",
        bbox_to_anchor=(0.535, 0.932),
        ncol=2,
        frameon=False,
        fontsize=12,
    )
    folder = (EIA_WEEK.root if eia else WEEK.root) / "figures"
    folder.mkdir(exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(folder / f"duration_comparison.{ext}", dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--week-eia", action="store_true", help="compare the revised fleet"
    )
    revised = parser.parse_args().week_eia
    plot(*compare(eia=revised), eia=revised)
