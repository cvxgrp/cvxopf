# Independent Arizona model

## July 2024 inventories

The [study plan](../ARIZONA_MODEL_PLAN.md) starts with geographic
Arizona. The first two checkpoints are available for review. We have
an inventory and a way to check possible connections; hourly demand,
physical interchange and the operating model are still open.

| Evidence | Review question |
|---|---|
| [Monthly demand and validation design](DEMAND.md) | How do we reconcile local customer estimates with sector sales and on-site generation? |
| [Industrial customers](INDUSTRIAL.md) and [mine locations](MINE_SCREEN.csv) | Which large loads can we account for separately, and where might they connect? |
| [Generating fleet](FLEET.md) and [storage](STORAGE.md) | Which units could operate during July, and which share equipment? |
| [Interchange and common clock](EXCHANGE.md) | What is behind the discrepancy between a geographic state and three reporting areas? |
| [Plant screen](STATIONS.md) and [map](STATION_MAP.md) | Which plants need a collector, a feeder or a network extension? |

Each note gives its inputs and rebuild commands. Start with the network
below. Rebuild the fleet and demand before the plant screens. For an
offline test after caching sources and Python dependencies:

```sh
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 --with openpyxl==3.1.5 --with pyarrow==25.0.1 python -m pytest -q experiments/gridsfm_arizona/reconstruction
```

Some tests skip when archives are unavailable. The source-specific
verification commands require the inputs. No prior dispatch solution
or old device assignment is required to rebuild the inventories.

## Network review

This is the first checkpoint in the [independent model plan](../ARIZONA_MODEL_PLAN.md).
The 04:00 and 16:00 files give the **same 730-bus network** after
we separate the operating case from the network. We can now identify
where a plant, load or boundary connection might attach. We still need
to establish which equipment is present, how it operates and which
stations serve customers.

[Map and county coverage](GEOGRAPHY.md) · [Field provenance](PROVENANCE.md) ·
[Interstate connections](BORDER.md)

![Arizona network and possible interstate connections](GEOGRAPHY.png)

## Which network should carry the inventory?

Use the state file's bus and circuit IDs as the starting crosswalk.
It has one connected component, 822 lines and 534 transformer records
on a 100 MVA base. We kept parallel circuits separate: 225 bus pairs
have two or more branches. We grouped the 730 buses into **604 possible
stations** for review, without collapsing any voltage levels.

Two findings affect how we use it.

1. The [40 circuit questions](CIRCUITS.csv) are internal to Arizona.
   Three lines join 69 kV buses but have 230 kV keys and parameters.
   All five stations involved also contain a possible 230 kV terminal.
   The other 37 rows describe transformers with nonzero lengths, up to
   70.4 km. At 25 of those rows both sites have buses at the voltage
   in the circuit key. The last two columns give those bus IDs; a blank
   means no candidate at that site. Check station diagrams before
   moving a terminal or replacing a transformer with a line.
2. The [40 interstate candidates](BORDER.csv) are a different set.
   Western adds three connections to the main Arizona component beyond
   the 28 that attach to existing buses. The other nine connect to
   smaller groups without a path to the main grid inside the state.
   Keep these groups separate when reviewing service territories.
   Neither the Western nor Desert Southwest electrical data can be
   copied into the state case unchanged: on all 1,356 shared circuits
   their ratings double and their resistances fall to one third.

## What needs a decision before power flow?

- **Limits and controls.** Preserve branch impedances, charging, taps,
  orientation, angle limits and A/B/C ratings as source estimates.
  Review A at both ends and distinguish seasonal and emergency ratings.
  The old 1.10 p.u. ceilings identify exactly the old 67 generator and
  reference buses. Set voltage ranges and regulating roles independently
  with the new fleet. For bookkeeping, the smallest ID in each connected
  component (currently bus 1) is an angle datum only.
- **Reactive power.** Line charging injects 5,886 MVAr at nominal
  voltage. It remains in the branch model. Both files identify all 667
  bus shunts as synthetic adjustments. All change and 20 switch sign;
  net injection is −3,981 versus −2,455 MVAr at nominal voltage. No row
  qualifies as independently verified fixed equipment. Their settings
  remain available for comparison. Absence of a record in the network
  extract means **unresolved**, not zero installed compensation.
  Request installed banks and switching schedules. If unavailable, one
  scenario to review is partial versus full local compensation of
  estimated line charging at high-voltage terminals, keeping any
  documented equipment separate. Set the rule before inspecting
  dispatch; neither scenario would reconstruct actual operation.
- **Internal path.** Keep the eight lines. Opening them splits the
  state graph into groups of 677, 40, 12 and one bus. Withhold the
  aggregate ±2,100 MW constraint until its members, signs and July
  applicability are confirmed. No boundary injections have been added.

## Validation data

For July 2024, the [study plan](../ARIZONA_MODEL_PLAN.md) calls for
independent checks of the network, device connections and hourly flows.
The following records would resolve different sources of uncertainty:

- **Network.** Station diagrams and equipment records can resolve the
  voltage levels of circuits 280, 282 and 348 and distinguish lines from
  transformer banks in the other 37 cases. Compare impedances, charging,
  taps, summer ratings, outage dates and voltage controls at each site.
- **Customers and plants.** Feeder service maps and hourly substation
  P/Q measurements connect sector estimates to the grid. Document whether
  meters include local generation, storage and losses. Match plant and
  storage units to their connection points and check shared import,
  export and apparent-power limits.
- **Interchange.** Compare signed hourly P/Q at each physical terminal,
  retaining both ends and their loss conventions. Account for scheduled
  exchanges, pseudo-ties and through flows separately.

Record units, meter boundaries, sign conventions, time zones, interval
labels and missing values before comparing the 744 hours. Reserve
validation meters before fitting. Keep restricted readings and identifiers
local and verify release permissions separately for derived aggregates.

## Rebuild without the operating case or past results

Run from the repository root with the [project prerequisites](../../../README.md).
The first command downloads just the two pinned raw Arizona JSON files,
not a published solution. For the other steps obtain the [four REGROW
county polygon files](GEOGRAPHY.md#rebuild) and set `az_shape` to the
path of the `.shp` file. The border command downloads seven more model
files from the same revision. Omit both `--fetch` flags for offline use
after caching inputs and dependencies.

```sh
uv run --locked python -m experiments.gridsfm_arizona.reconstruction.network --fetch --verify
az_shape=/path/to/regrow/data/weather/c_05mr24.shp
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 python -m experiments.gridsfm_arizona.reconstruction.border "$az_shape" --fetch
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 python -m experiments.gridsfm_arizona.reconstruction.geography "$az_shape" --verify
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 python -m pytest -q experiments/gridsfm_arizona/reconstruction
```

[NETWORK.json](NETWORK.json) records the source revision, hashes,
counts and parameter ranges. The ignored `results/reconstruction/`
directory contains the following derived files:

- `network.json` contains the bus and branch fields listed by
  [network.py](network.py) in the source per-unit convention. It is
  **not** an OPF input. It has no device data, bus roles or starts.
- `snapshot_settings.json` preserves both raw shunt settings joined by
  shunt and bus ID, the original voltage bounds and the signed internal
  interface for review only. The six extra reactors from the old
  reconstruction never enter either file.
- `circuit_questions.csv`, `GEOGRAPHY.csv` and `GEOGRAPHY.png` reproduce
  the review copies. The border command compares the independently
  derived crossing table with [BORDER.csv](BORDER.csv).

The checks compare the two projections and exercise removal, corruption
and reordering of the old case data after source verification. Deliberately
unusable cached crosswalks and absent AC results give the same network hash.
This establishes independence of our extraction from legacy device inputs.
It cannot undo choices the original publisher made when constructing
the topology and branch parameters.
