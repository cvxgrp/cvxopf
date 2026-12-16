"""Compare prices, storage losses or endpoint choices on the revised Arizona week."""

import argparse
from math import fsum

import numpy as np

from . import day_run, snapshots
from .day_model import BATTERY_IDS, battery_capacity_mwh
from .week_comparison import trajectories


def reprice(model, audit, power, *, throughput):
    """Price a fixed schedule twice. Power is signed MW, one hour per column."""
    # The audit already repriced nonbattery Pg from the original unit curves.
    # Retain that bill under both rules for this schedule, not across schedules.
    other = fsum(
        audit["cost_by_generator"][k]
        for k, unit in model["gen"].items()
        if unit["fuel_type"] != "battery"
    )
    discharge_pu = np.maximum(power, 0) / model["baseMVA"]
    bids = np.array(
        [
            np.polyval(model["gen"][str(k)]["cost"], p)
            for k, p in zip(BATTERY_IDS, discharge_pu, strict=True)
        ]
    )
    # Sum magnitudes by unit, before netting charging against discharging.
    fees = 0.01 * np.abs(power)
    actual = fees if throughput else bids
    np.testing.assert_allclose(
        actual.sum(axis=1),
        [audit["cost_by_generator"][str(k)] for k in BATTERY_IDS],
        atol=0.01,
        rtol=0,
    )
    np.testing.assert_allclose(
        other + fsum(actual.flat), audit["cost"], atol=0.01, rtol=0
    )
    return np.array([other, fsum(bids.flat), fsum(fees.flat)])


def _summary(label, audit, energy, power, capacity, *, gross_discharge=None):
    generation = np.sum(
        [
            mw
            for fuel, mw in audit["hourly"]["dispatch_mw"].items()
            if fuel != "battery"
        ],
        axis=0,
    )
    net = power.sum(axis=0)
    fleet = 100 * energy.sum(axis=0) / capacity.sum()
    discharge = np.maximum(power, 0) if gross_discharge is None else gross_discharge
    charge = discharge - power
    charging = charge.sum(axis=0)
    discharging = discharge.sum(axis=0)
    # Opposing flows across the fleet are distinct from the audit's
    # within-device simultaneous charge/discharge test.
    offset = np.minimum(charging, discharging).sum()
    net_discharge = np.maximum(net, 0).sum()
    np.testing.assert_allclose(
        net_discharge + offset, audit["battery_discharge_mwh"], atol=1e-5, rtol=0
    )
    print(f"\n{label} schedule")
    print("Generation by fuel (MWh; battery is net):", audit["dispatch_mwh"])
    print("Nonbattery generation (MWh):", generation.sum())
    print(
        "Nonbattery generation min/max/std (MW):",
        generation.min(),
        generation.max(),
        generation.std(),
    )
    print(
        "Charge / discharge / net / total throughput (MWh):",
        audit["battery_charge_mwh"],
        audit["battery_discharge_mwh"],
        audit["battery_net_mwh"],
        charging.sum() + discharging.sum(),
    )
    print(
        "Net fleet discharge / offset by concurrent charging (MWh):",
        net_discharge,
        offset,
    )
    print("Discharged MWh / fleet capacity (MWh):", discharging.sum() / capacity.sum())
    print("Fleet MW min/max (discharge positive):", net.min(), net.max())
    print("Fleet SoC min/max (%):", fleet.min(), fleet.max())
    print("Fleet midnight SoC (%; initial through final):", fleet[::24].round(3))
    print("Fleet daily high SoC (%):", fleet[:-1].reshape(7, 24).max(axis=1).round(3))
    print(
        "Daily gross discharge (MWh):", discharging.reshape(7, 24).sum(axis=1).round(2)
    )
    peak_hour = int(np.argmax(audit["hourly"]["demand_mw"]))
    print(
        "Fleet MW at peak demand:",
        net[peak_hour],
        audit["hourly"]["utc_start"][peak_hour],
    )
    print("Generator, capacity MWh, SoC min/max %, charge/discharge MWh, min/max MW")
    for k, cap, e, p, c, d in zip(
        BATTERY_IDS, capacity, energy, power, charge, discharge, strict=True
    ):
        print(
            k,
            *np.round(
                [
                    cap,
                    100 * e.min() / cap,
                    100 * e.max() / cap,
                    c.sum(),
                    d.sum(),
                    p.min(),
                    p.max(),
                ],
                3,
            ),
        )
    print(
        "Branch losses / solar curtailed (MWh):",
        audit["branch_loss_mwh"],
        audit["solar_curtailed_mwh"],
    )
    print(
        "Peak MVA loading (%), branch, end, hour:",
        100 * audit["peak_loading_fraction"],
        audit["peak_loading_branch"],
        audit["peak_loading_terminal"],
        audit["peak_loading_utc_start"],
    )
    print(
        "Interface min/max (MW):", audit["interface_min_mw"], audit["interface_max_mw"]
    )
    print("Voltage min/max (p.u.):", audit["min_vm"], audit["max_vm"])
    return fleet, net, generation


def compare():
    """Re-audit each physical point before comparing costs under a common rule."""
    control, trial = day_run.verify_pricing_pair()
    e0, p0 = trajectories(day_run.EIA_WEEK.root, "short")
    e1, p1 = trajectories(day_run.PRICING_WEEK.root, "short")
    capacity = battery_capacity_mwh("short", eia=True)
    model = snapshots.load_model("16h")
    a = reprice(model, control, p0, throughput=False)
    b = reprice(model, trial, p1, throughput=True)
    print(
        "Weekly cost ($)                   GridSFM schedule   Throughput schedule   Difference"
    )
    print(
        "Difference = throughput schedule minus GridSFM schedule, same prices within each row."
    )
    for label, x, y in (
        ("Nonbattery generation", a[0], b[0]),
        ("Battery: GridSFM bids", a[1], b[1]),
        ("Battery: $0.01/MWh throughput", a[2], b[2]),
        ("Total at GridSFM bids", a[0] + a[1], b[0] + b[1]),
        ("Total at $0.01/MWh throughput", a[0] + a[2], b[0] + b[2]),
    ):
        print(f"{label:<30} {x:>18,.2f} {y:>21,.2f} {y - x:>+13,.2f}")

    first = _summary("GridSFM", control, e0, p0, capacity)
    second = _summary("Throughput", trial, e1, p1, capacity)
    print("\nAbsolute schedule changes: mean, maximum")
    for name, x, y in zip(
        ("Fleet SoC (pp)", "Fleet MW", "Nonbattery MW"), first, second, strict=True
    ):
        change = np.abs(y - x)
        print(name, change.mean(), change.max())
    print("Generator, mean/max |change| in MW, mean/max |change| in SoC (pp)")
    for k, dp, ds in zip(
        BATTERY_IDS,
        np.abs(p1 - p0),
        100 * np.abs(e1 - e0) / capacity[:, None],
        strict=True,
    ):
        print(k, *np.round([dp.mean(), dp.max(), ds.mean(), ds.max()], 3))
    return first, second


def compare_losses():
    """Compare two independently verified AC schedules at the same throughput price."""
    ideal, lossy = day_run.verify_loss_pair()
    e0, p0 = trajectories(day_run.PRICING_WEEK.root, "short")
    capacity = battery_capacity_mwh("short", eia=True)
    folder = day_run.LOSSY_WEEK.root / "short"
    x, _ = day_run.read_point(folder)
    ids = day_run.run.read(folder / "request.json")["identity"]["ids"]["gen"]
    p1 = 100 * x["Pg"][[ids.index(str(k)) for k in BATTERY_IDS]]
    first = _summary("Ideal", ideal, e0, p0, capacity)
    second = _summary(
        "Lossy", lossy, x["E_mwh"], p1, capacity, gross_discharge=100 * x["D_pu"]
    )
    print(
        "Conversion loss / self-discharge (MWh):",
        lossy["battery_conversion_loss_mwh"],
        lossy["battery_self_discharge_mwh"],
    )
    print("Maximum same-device overlap (MW):", lossy["residuals"]["split_mw"])
    print(
        "Weekly grid discharge retained (%):",
        100 * lossy["battery_discharge_mwh"] / ideal["battery_discharge_mwh"],
    )
    # Compare the five complete days away from the two half-full endpoints.
    delta_soc = np.abs(second[0] - first[0])
    for label, changes in (("Week", delta_soc), ("Tue–Sat", delta_soc[24:145])):
        print(
            label,
            "mean/max absolute fleet SoC change (pp):",
            changes.mean(),
            changes.max(),
        )
    print(
        "Observed discharge / charge:",
        lossy["battery_discharge_mwh"] / lossy["battery_charge_mwh"],
    )
    for label, point in (("Ideal", ideal), ("Lossy", lossy)):
        fee = point["battery_throughput_cost"]
        print(
            label,
            "generation / cycling / total ($):",
            point["cost"] - fee,
            fee,
            point["cost"],
        )
    print(
        "Cost change ($, %):",
        lossy["cost"] - ideal["cost"],
        100 * (lossy["cost"] / ideal["cost"] - 1),
    )
    return first, second


def compare_cyclic():
    """Contrast individual weekly energy closure with prescribed 50% endpoints."""
    fixed, cyclic = day_run.verify_cyclic_pair()
    capacity = battery_capacity_mwh("short", eia=True)

    def describe(label, study, audit):
        folder = study.root / "short"
        x, _ = day_run.read_point(folder)
        ids = day_run.run.read(folder / "request.json")["identity"]["ids"]["gen"]
        power = 100 * x["Pg"][[ids.index(str(k)) for k in BATTERY_IDS]]
        energy = x["E_mwh"]
        series = _summary(
            label, audit, energy, power, capacity, gross_discharge=100 * x["D_pu"]
        )
        print("Battery, initial MWh, final MWh, initial SoC (%)")
        for k, cap, e in zip(BATTERY_IDS, capacity, energy, strict=True):
            print(k, *np.round([e[0], e[-1], 100 * e[0] / cap], 5))
        print("Max endpoint mismatch (MWh):", np.max(abs(energy[:, -1] - energy[:, 0])))
        print("Initial fleet energy (MWh):", energy[:, 0].sum())
        print("Last two hours net charging (MWh):", -series[1][-2:].sum())
        print(
            "Conversion / standing losses (MWh):",
            audit["battery_conversion_loss_mwh"],
            audit["battery_self_discharge_mwh"],
        )
        print("Total cost ($):", audit["cost"])
        return series

    first = describe("Fixed 50%", day_run.LOSSY_WEEK, fixed)
    second = describe("Free cyclic", day_run.CYCLIC_WEEK, cyclic)
    print(
        "Cost change ($, %):",
        cyclic["cost"] - fixed["cost"],
        100 * (cyclic["cost"] / fixed["cost"] - 1),
    )
    # Boundaries include both ends of the indicated interval.
    for name, start, stop in (("Mon", 0, 24), ("Tue–Sat", 24, 144), ("Sun", 144, 168)):
        print(
            name,
            "free minus fixed cost ($), charge and discharge (MWh):",
            *(
                fsum(cyclic["hourly"][key][start:stop])
                - fsum(fixed["hourly"][key][start:stop])
                for key in ("cost", "battery_charge_mw", "battery_discharge_mw")
            ),
        )
        print(
            name,
            "max absolute change in fleet SoC (pp), power (MW):",
            np.abs(second[0][start : stop + 1] - first[0][start : stop + 1]).max(),
            np.abs(second[1][start:stop] - first[1][start:stop]).max(),
        )
    return first, second


def plot(first, second, *, lossy=False, cyclic=False):
    """Show stored energy at boundaries and power over intervals."""
    import matplotlib.pyplot as plt

    t = np.arange(169)
    fig, axes = plt.subplots(3, 1, figsize=(12, 7.8), sharex=True)
    fig.subplots_adjust(left=0.12, right=0.983, top=0.859, bottom=0.095, hspace=0.2)
    if cyclic:
        topic = "weekly endpoints"
        labels = ("Fixed 50% at both ends", "Free cyclic, per battery")
        target = day_run.CYCLIC_WEEK.root / "figures" / "cyclic_comparison.png"
    elif lossy:
        topic = "losses"
        labels = ("Ideal storage", "Lossy storage")
        target = day_run.LOSSY_WEEK.root / "figures" / "loss_comparison.png"
    else:
        topic = "pricing"
        labels = ("GridSFM discharge bids", "$0.01/MWh of charge and discharge")
        target = day_run.PRICING_WEEK.root / "figures" / "pricing_comparison.png"
    fig.suptitle(f"Arizona battery {topic}  ·  July 15–21, 2024", fontsize=17, y=0.976)
    for (soc, net, generation), color, label, ls in (
        (first, "#146596", labels[0], "-"),
        (second, "#b84810", labels[1], "--"),
    ):
        style = dict(lw=2.05, color=color, ls=ls, label=label)
        axes[0].plot(t, soc, **style)
        axes[1].stairs(net, t, baseline=None, **style)
        axes[2].stairs(generation, t, baseline=None, **style)

    for ax, label in zip(
        axes,
        ("Fleet SoC (%)", "Fleet MW\n(+ discharge)", "Nonbattery\ngeneration (MW)"),
        strict=True,
    ):
        ax.set(xlim=(0, 168))
        ax.set_ylabel(label, fontsize=12)
        ax.tick_params(labelsize=11)
        ax.grid(axis="both", lw=0.65, color=".88")
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set(ylim=(-4, 104), yticks=[0, 25, 50, 75, 100])
    axes[1].axhline(0, color=".65", lw=0.8, zorder=1)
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
    target.parent.mkdir(exist_ok=True)
    fig.savefig(target, dpi=165)
    plt.close(fig)
    print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--lossy",
        action="store_true",
        help="hold throughput pricing fixed and compare storage losses",
    )
    mode.add_argument(
        "--cyclic",
        action="store_true",
        help="compare fixed-half and free cyclic lossy weeks",
    )
    parser.add_argument("--plot", action="store_true", help="save the three-panel PNG")
    args = parser.parse_args()
    pair = (
        compare_cyclic()
        if args.cyclic
        else compare_losses()
        if args.lossy
        else compare()
    )
    if args.plot:
        plot(*pair, lossy=args.lossy, cyclic=args.cyclic)
