"""Render two predeclared comparisons from the local CSV replays, no solves."""

from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent


def chart():
    t = pd.read_csv(HERE / "sensitivity.csv")
    guards = pd.read_csv(HERE / "guard.csv").query('batch=="guard" and draw>=0')
    wide = pd.read_csv(HERE / "wide.csv").query("draw>=0")
    fig, (a, b) = plt.subplots(
        1,
        2,
        figsize=(11.5, 4.4),
        gridspec_kw={"width_ratios": [1.38, 1]},
        layout="constrained",
    )
    for policy, label, c, marker in [
        ("loss", "Priced loss", "#087062", "o"),
        ("double", "2× price", "#3e65af", "s"),
        ("isotropic", "Isotropic", "#ce7a12", "^"),
        ("diagonal", "Diagonal", "#a03b75", "D"),
        ("half", "½ price", "#684798", "v"),
        ("economic", "No penalty", "#686868", "x"),
    ]:
        group = t[t.policy == policy]
        assert len(group) == 40
        x = range(1, 9)
        values = [((group.outcome == "passed") & (group.calls <= k)).sum() for k in x]
        a.plot(
            x,
            values,
            label=label,
            color=c,
            marker=marker,
            markersize=5,
            lw=2.6 if policy == "loss" else 1.6,
            ls="--" if policy in ("diagonal", "half") else "-",
            zorder=6 if policy == "loss" else 3,
        )
    a.set(
        xlabel="Correction calls available",
        ylabel="AC-feasible starts (of 40)",
        xticks=x,
        yticks=[0, 10, 20, 30, 40],
        ylim=(-1, 42),
    )
    a.legend(
        ncols=2,
        fontsize=8,
        loc="center right",
        bbox_to_anchor=(1, 0.415),
        framealpha=0.98,
    )
    a.set_title(
        "Loss pricing at a fixed 0.064 pu radius",
        loc="left",
        fontweight="bold",
        fontsize=12,
        pad=12,
    )

    for j, group in enumerate(
        [guards[guards["mode"] == "fixed"], guards[guards["mode"] == "adaptive"], wide]
    ):
        assert len(group) == 64
        total = group["paid" if j == 2 else "calls"].sum()
        n = group.infeasible.sum()
        b.bar(
            j,
            total - n,
            color="#365a72",
            width=0.64,
            label="Returned step" if not j else None,
        )
        b.bar(
            j,
            n,
            bottom=total - n,
            color="#e49637",
            width=0.64,
            label="Infeasible" if not j else None,
        )
        b.text(j, total + 4, str(total), ha="center", fontweight="bold", fontsize=10)
        b.text(j, total - n / 2, str(n), ha="center", va="center", fontsize=9)
    b.set(
        xticks=range(3),
        xticklabels=["Fixed\n0.256", "Adaptive\nfrom 0.128", "Adaptive\nfrom 0.256"],
        ylim=(0, 370),
        ylabel="Solver calls across 64 perturbed starts",
    )
    b.set_title(
        "Initial radius and subsequent resizing",
        loc="left",
        fontweight="bold",
        fontsize=12,
        pad=12,
    )
    b.set_yticks(range(0, 301, 50))
    b.legend(frameon=False, loc="upper center", fontsize=9, ncols=2)
    for ax in (a, b):
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#dce4e8")
        ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(HERE / "trust.png", dpi=150)


if __name__ == "__main__":
    chart()
