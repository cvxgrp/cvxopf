"""Run with uv run --extra notebook marimo run notebooks/time_dependent_generators.py."""

import marimo

__generated_with = "0.23.13"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import matplotlib.pyplot as plt
    import networkx as nx
    import numpy as np

    from cvxopf import build_opf_multistep, extract_results, gen_from_matpower
    from cvxopf.load import loads_from_matpower
    from cvxopf.testcases import case30

    T = 24
    case = case30()
    case["bus"][:, 2:4] = case["bus"][:, 2:4].mean(axis=0)
    loads = loads_from_matpower(case["bus"])
    return T, build_opf_multistep, case, extract_results, gen_from_matpower, loads, mo, np, nx, plt


@app.cell
def _(T, mo):
    model = mo.ui.dropdown(
        {"AC": "ac", "SOCP relaxation": "socp", "Lossy DC": "lossy_dc",
         "Single-node DC": "singlenode_dc"},
        value="AC", label="Network model",
    )
    offer_window = mo.ui.range_slider(0, T, step=1, value=(16, 21), debounce=True,
                                      show_value=True, label="Offer window (start and end hours)")
    quadratic = mo.ui.slider(0.005, 0.08, step=0.005, value=0.04, debounce=True,
                             show_value=True, label="Bus 1 quadratic coefficient ($/(MW²·h))")
    max_power = mo.ui.slider(10, 80, step=5, value=25, debounce=True,
                             show_value=True, label="Bus 1 maximum power (MW)")
    upper_slope = mo.ui.slider(2, 8, step=0.5, value=3, debounce=True,
                               show_value=True, label="Bus 2 cost above 40 MW ($/MWh)")
    mo.vstack([
        mo.md(r"""
        # 24-hour dispatch on Case30

        Every bus draws an equal share of Case30's real and reactive demand throughout
        the day. The sliders change the generators' offers from the start hour up to
        the end hour. Outside that window, bus 1 has an 80 MW limit and a quadratic
        coefficient of 0.02. Bus 2 bids \$2/MWh for its first 40 MW all day and
        \$4/MWh above 40 MW outside the window.
        """),
        model, offer_window, quadratic, max_power, upper_slope,
    ])
    return max_power, model, offer_window, quadratic, upper_slope


@app.cell
def _(T, build_opf_multistep, case, gen_from_matpower, loads, max_power, model,
      offer_window, quadratic, upper_slope):
    _start, _end = offer_window.value

    def _offer(base, offer):
        if _start == _end or base == offer:
            return base
        if (_start, _end) == (0, T):
            return offer
        return (base,) * _start + (offer,) * (_end - _start) + (base,) * (T - _end)

    generators = gen_from_matpower(case["gen"], case["gencost"])
    _bus1, _bus2 = generators[:2]

    _c0, _c1, _c2 = _bus1.cost_coeffs
    _bus1.cost_coeffs = (_c0, _c1, _offer(_c2, quadratic.value))
    _bus1.p_max_mw = _offer(_bus1.p_max_mw, max_power.value)

    def _curve(price):
        return ((0, 0), (40, 80), (80, 80 + 40 * price))

    upper_price = _offer(4.0, upper_slope.value)
    _bus2.cost_type = "piecewise_linear"
    _bus2.cost_coeffs = None
    _bus2.cost_points = _offer(_curve(4.0), _curve(upper_slope.value))

    build = build_opf_multistep(case, T=T, delta=1.0, formulation=model.value, loads=loads,
                                generators=generators)
    build.solve()
    return build, generators, upper_price


@app.cell
def _(build, extract_results, mo, model):
    mo.stop(build.prob.status not in ("optimal", "optimal_inaccurate"),
            mo.md(f"{model.selected_key} solve returned **{build.prob.status}**."))
    result = extract_results(build)
    _cost = build.expressions["generator_cost"].value
    mo.md(f"**24-hour generation cost** \\${_cost:,.2f}")
    return (result,)


@app.cell
def _(case, nx):
    branches = case["branch"][:, :2].astype(int)
    grid = nx.from_edgelist(branches)
    # Schematic bus positions leave room for the branch flow labels.
    positions = {
        1: (-3, 6), 2: (0, 5), 3: (-5, 5), 4: (-3, 3), 5: (3, 6),
        6: (4, 3), 7: (5, 5), 8: (6, 2), 9: (1, 2), 10: (2, 0),
        11: (-1, 2), 12: (-5, 1), 13: (-7, 2), 14: (-7, -1), 15: (-5, -2),
        16: (-3, 0), 17: (-1, 0), 18: (-3, -2), 19: (-1, -2), 20: (0, -1),
        21: (4, -1), 22: (2, -2), 23: (-4, -4), 24: (-1, -4), 25: (2, -5),
        26: (1, -6), 27: (5, -4), 28: (6, 0), 29: (8, -3), 30: (7, -5),
    }
    return branches, grid, positions


@app.cell
def _(T, mo):
    hour = mo.ui.slider(0, T - 1, step=1, value=16, show_value=True, full_width=True,
                        label="Network dispatch at hour")
    hour
    return (hour,)


@app.cell
def network_view(branches, generators, grid, hour, model, nx, plt, positions, result):
    _h = hour.value
    _dispatch = {g.bus: f"{g.bus}\n{mw:.1f}"
                 for g, mw in zip(generators, result["Pg"][_h], strict=True)}
    _sizes = [570 if bus in _dispatch else 185 for bus in grid]
    network_figure, _ax = plt.subplots(figsize=(9, 6.5), layout="constrained")
    nx.draw_networkx_edges(grid, positions, ax=_ax, edge_color="#c7d1d8")
    _flows = result.get("branch_p_from", result.get("p_flows"))
    if _flows is None:
        _flow_key = "Single-node DC pools all buses. Gray lines show the Case30 topology."
    else:
        _labels = {
            ((f, t) if mw > 0 else (t, f)): f"{abs(mw):.1f}"
            for (f, t), mw in zip(branches, _flows[_h].round(1), strict=True) if mw
        }
        nx.draw_networkx_edges(
            grid, positions, ax=_ax, edgelist=list(_labels), node_size=_sizes,
            arrows=True, arrowstyle="-|>", arrowsize=13, edge_color="#316684",
        )
        nx.draw_networkx_edge_labels(grid, positions, ax=_ax, edge_labels=_labels,
                                     font_size=7, font_color="#245571", rotate=False)
        _flow_key = "Arrows show real power flow (MW)."
    nx.draw_networkx_nodes(
        grid, positions, ax=_ax, node_size=_sizes, edgecolors="white",
        node_color=["#f4c377" if bus in _dispatch else "#e3ebef" for bus in grid],
    )
    nx.draw_networkx_labels(grid, positions, ax=_ax, font_size=8,
                            labels={bus: _dispatch.get(bus, str(bus)) for bus in grid})
    _ax.set_title(f"{model.selected_key} dispatch · {_h:02d}:00–{_h + 1:02d}:00", loc="left")
    _ax.set_xlabel(f"Orange buses show generator output (MW).  {_flow_key}")
    _ax.set_aspect("equal")
    for _spine in _ax.spines.values():
        _spine.set_visible(False)
    network_figure
    return (network_figure,)


@app.cell
def _(T, generators, np, plt, result, upper_price):
    _edges = np.arange(T + 1)
    figure, (_power, _quadratic, _price) = plt.subplots(
        3, 1, sharex=True, height_ratios=(2.4, 1, 1), figsize=(9, 6.5), layout="constrained",
    )
    for _k, _gen in enumerate(generators):
        _power.stairs(result["Pg"][:, _k], _edges, baseline=None, label=f"Bus {_gen.bus}")

    def _plot_offer(ax, value, **style):
        if np.isscalar(value):
            ax.axhline(value, **style)
        else:
            ax.stairs(value, _edges, baseline=None, **style)

    _plot_offer(_power, generators[0].p_max_mw, color="C0", linestyle="--", label="Bus 1 limit")
    _power.set_ylabel("Generator output (MW)")
    _power.set_ylim(bottom=0)
    _power.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=4, frameon=False)

    _plot_offer(_quadratic, generators[0].cost_coeffs[2], color="C0")
    _quadratic.set_title("Bus 1 quadratic coefficient", loc="left", fontsize=10)
    _quadratic.set_ylabel("$/(MW²·h)")
    _plot_offer(_price, upper_price, color="C1")
    _price.set_title("Bus 2 marginal price above 40 MW", loc="left", fontsize=10)
    _price.set_ylabel("$/MWh")
    _price.set(xlabel="Hour of day", xlim=(0, T), xticks=range(0, T + 1, 4))
    for _ax in figure.axes:
        _ax.grid(axis="y", alpha=0.25)
    figure
    return (figure,)


if __name__ == "__main__":
    app.run()
