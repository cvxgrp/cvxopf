# Modeling Arizona's electric grid with CVXOPF

On a hot summer afternoon, a battery can supply power now or save its
energy for the evening, when solar generation falls. Where the battery
connects to the grid matters too: a heavily loaded transmission line
can limit how much of that power reaches the customers who need it.

We use CVXOPF to study these decisions on the 730 buses and 1,356 branches
of Microsoft's [GridSFM Arizona model](https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/16h/arizona_model.json).
Given hourly demand, available generation, equipment limits and costs,
the optimization chooses how much each plant generates and when each
battery charges or discharges. We started by reproducing a published AC
optimal power flow (OPF) solution for a single hour. Our largest full AC
OPF study to date covers **an entire week in one optimization**.

## A week of AC dispatch in under six minutes

In the [latest run (Week009)](LAB_NOTES.md#2026-12-14--week009-result-accepted),
CVXOPF scheduled generation and 12 batteries jointly over all 168 hours
of July 15–21, 2024. Each battery could choose its starting charge and
had to return to it at the end of the week, accounting for charging,
discharging and standing losses. There were no daily resets.

| Week009 on Apple silicon | Measured |
|---|---:|
| Decision variables | 2,251,884 |
| Equality and inequality constraints | 3,194,123 |
| IPOPT iterations | 62 |
| Time in IPOPT | 342.1 s |
| Total worker wall time, including setup, archiving and audit | 355.7 s |
| Peak sampled worker memory (RSS) | 7.68 GiB |

The [previous run](LAB_NOTES.md#2026-12-14--week008-result-accepted) used
one Phoenix sunlight profile for all photovoltaic generators. Replacing
it with [site-specific estimates](#week009-site-specific-photovoltaic-availability)
changed total battery discharge by less than 1 MWh out of 18,146 MWh.
But at Friday's 5 p.m. demand peak, the fleet discharged **204 MW instead
of 473 MW**, leaving more energy for the evening.

## Reconstructing Arizona's grid for July 2024

The weekly results describe a GridSFM scenario. For example,
[sixteen unverified 100 MW solar ratings](LAB_NOTES.md#2026-12-14--week009-interpretation-the-repeated-solar-ratings)
accounted for nearly three quarters of Week009's solar generation.
For our [independent Arizona model](reconstruction/README.md), we retain
the network geography and electrical parameters as a starting point and
reconstruct demand, generation, storage and interstate exchanges from
separate sources.

![Arizona transmission network by voltage and potential interstate connections](reconstruction/GEOGRAPHY.png)

The left panel shows the Arizona network. The right panel identifies
40 possible interstate circuits from GridSFM's Western model. None are
in the standalone Arizona case. Lines connect bus coordinates; they
are not surveyed routes. [Map details](reconstruction/GEOGRAPHY.md) ·
[Border connections](reconstruction/BORDER.md)

Our [Arizona model plan](ARIZONA_MODEL_PLAN.md) covers all 744 hours of
July so we can compare demand and generation with monthly records before
extracting July 15–21. We've compiled the [network and equipment inventories](reconstruction/README.md).
Our next step is to estimate how much power customers draw from each
substation each hour.

### Estimating and checking hourly demand

In the [weekly studies](#week008-spatially-varying-demand-unchanged-weekly-energy),
we used county estimates to redistribute a fixed amount of demand among
buses each hour. In the new model, we want to estimate the total as well
as its location and timing. In an [early comparison](data_sources/LAB_NOTES.md#2026-12-14--reconstructing-demand-for-an-arizona-boundary),
two estimates with the same weekly energy put peak demand **3.5 GW apart**,
on different days. Matching energy alone leaves a lot of uncertainty
about when and where the grid will be under stress.

We'll start with [simulated electricity use by customer sector](reconstruction/DEMAND.md)
in all 15 counties. For homes and commercial buildings, we'll use a
statistical model (TSGAM) to estimate hourly demand from July 2024 weather
and calendar patterns. First we need to resolve [gaps in the 2018 inputs](reconstruction/SECTOR_CHECKS.md):
the building models account for only 17.0 TWh of the 29.7 TWh reported
as commercial sales that year.

Large industrial customers need a different approach. The [Morenci and
Safford copper mines](reconstruction/INDUSTRIAL.md) are in different
counties. Their combined electricity use in 2024 matches the utility's
industrial sales to within rounding, but the monthly sales figures
don't tell us how much each mine used. We'll remove any overlap with
the county estimates, model the two sites separately and test how much
the assumed split matters.

Before scheduling generation, we'll use a separate optimization to
[reconcile the estimates with reported electricity use](ARIZONA_MODEL_PLAN.md#32-adapt-regrow-to-the-observations).
This method, developed under REGROW, adjusts each profile's average
demand and the size of its hourly swings while keeping the profile close
to the original estimate. Monthly utility sales by sector help constrain
the averages. Where available, peak demand and hourly readings help
constrain the swings. In each comparison we need to account for
[what the meter sees](reconstruction/DEMAND.md#what-the-meter-sees),
including electricity customers generate and use on site.

Finally, we'll use utility service maps and the locations of buildings
and large customers to estimate which substations serve them. We'll reserve
July substation measurements of real and reactive power (MW and MVAr)
for an [independent check](reconstruction/DEMAND.md#validation-design-for-review-before-a-fit)
of both the original and adjusted estimates. **The new load model has
not yet been fitted or validated.**

### Generation, storage and power exchanged with neighboring states

We used U.S. Energy Information Administration records to identify
[power plants](reconstruction/FLEET.md) and [28 batteries](reconstruction/STORAGE.md)
in operation before July, compared with 12 batteries in the earlier studies.
We're checking [where these facilities connect](reconstruction/STATIONS.md)
and which share a connection limit. For solar and wind plants, the plan
is to use local weather and equipment specifications to estimate how much
power each could produce each hour. The optimizer decides how much to use.

We also need to distinguish [utility transactions from physical power
flows](reconstruction/EXCHANGE.md). For example, a solar plant in Arizona
can serve customers in California. We need to represent both the generation
at the plant and the export on the transmission network. Monthly sales
alone tell us neither the hour nor the route of that delivery.

To extract and verify the network without using a published dispatch or
running an optimizer, follow the [reconstruction instructions](reconstruction/README.md#rebuild-without-the-operating-case-or-past-results).

## Completed AC studies

| Study | Results | Instructions |
|---|---|---|
| July 15 snapshots | [Independent solves](LAB_NOTES.md#2026-12-11--independent-results-pair002) matched the published 16:00 cost within $0.001/h and tested 04:00 profiles on the same equipment. | [Replay without solving](#reproduce-from-a-clone) · [Solve both snapshots](#independent-snapshots) |
| July 15, 24 hours | Modeled as generators, the batteries supplied 936 MW all day without charging. [Enforcing a battery energy budget](DAY_RESULTS.md) raised the cost of serving the same demand by 11.7%. | [One-day study](#one-day-battery-study) |
| July 15–21, 168 hours | [Battery duration, pricing, losses and cyclic endpoints](WEEK_RESULTS.md). All 168 hours are optimized together, with no daily reset. | [Weekly studies](#one-continuous-week) |
| Same week, revised inputs | [Summer generator ratings and solver tolerance](LAB_NOTES.md#2026-12-13--week007-result-accepted-after-six-additional-iterations), [county demand](LAB_NOTES.md#2026-12-14--week008-result-accepted) and [site-specific solar](LAB_NOTES.md#2026-12-14--week009-result-accepted). | [Summer ratings](#combined-cycle-summer-sensitivity-week006) · [Demand](#week008-spatially-varying-demand-unchanged-weekly-energy) · [Solar](#week009-site-specific-photovoltaic-availability) |

The [lab notebook](LAB_NOTES.md) records the assumptions, solver runs,
independent checks and reasons for revising the inputs.

## Reproduce from a clone

The snapshot replay, independent solves, one-day study and baseline week
can each start from public inputs and the files in this repository.
Later comparisons reuse earlier results. Starting with [Week007](#week007-tighter-ipopt-constraint-tolerance),
the runner requires specific historical results and a matching environment.
Those solver archives are not included in a clone.

### Replay the published 16:00 solution without solving

The replay assigns GridSFM's published voltages, generation and branch
flows to the CVXOPF model and checks the cost, balances and operating limits.
The reference is a local AC solution, not a measured dispatch.

From the repository root, with the [CVXOPF prerequisites](../../README.md) installed:

```sh
uv run --frozen python -m experiments.gridsfm_arizona --fetch
uv run --frozen python -m experiments.gridsfm_arizona
uv run --frozen --extra dev pytest -q experiments/gridsfm_arizona
```

Only the first command fetches study data. It retrieves the
[model](https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/16h/arizona_model.json)
and [AC result](https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/16h/arizona_ac_results.json)
from a fixed dataset revision into the ignored `results/inputs/` directory.
Alternatively, place those two files there under their original names.
Fetch and replay both check their bytes against [the pinned hashes](inputs.py).
The DC angles used for reconstruction are **in the model**; no separate DC
result, Julia installation, or new DC solve is required.

The second command runs offline after dependencies and inputs are available and
prints JSON. [FROZEN_REPLAY.json](FROZEN_REPLAY.json) is the retained readout
using CVXOPF `597057cf9` and the project lock (CVXPY 1.9.4, SparseDiffPy
0.10.0). Acceptance uses numerical tolerances rather than bit-identical
floating-point residuals. With no cached inputs the full-case pytest checks
explicitly skip; the replay command itself fails, never substitutes a case.

## What the adapter preserves

[The adapter](adapter.py) orders buses, generators and branches by numeric
source ID and joins by external bus ID. It draws fixed demand from the 730
load records (7,821.68 MW, 3,332.02 MVAr); the bus-table demand fields are
zero. It converts powers, shunts at unit voltage, ratings and polynomial cost
coefficients from the 100 MVA system base. All 78 generators keep their P/Q
boxes, including the 28 solar units whose empty cost polynomials mean zero
cost. All 1,356 branches retain series impedance, split charging, taps, and
apparent-power limits at both terminals.

Two constraint families must be added to the standard single-period AC graph:

- Both angle bounds on every branch's from-minus-to voltage angle. In this
  snapshot the limits are ±30°, ±45°, or ±60°, depending on the branch.
- The AZPS-to-PACW interface: the **signed sum of from-end active powers** on
  source branches 89, 92, 107, 122, 123, 125, 195 and 318 must lie within
  ±2,100 MW. This follows the [producer's interface construction](https://github.com/microsoft/GridSFM/blob/f09034d8f3e3274d1759967932e290f79f5c2e60/power_grid/US/topology_solver_pipeline/run_opf_relaxation.jl#L1004-L1041).
  It is not a sum of magnitudes. Both families are slack at the reference;
  regression tests deliberately cross both limits to check the actual graph.

### Why add six reactors to a file that already contains 667 shunts?

With just the published shunt table, the producer's own terminal flows leave
reactive imbalances of **0.030–0.939 MVAr at six buses**. Its AC result
reports six shunts; the [producer's code](https://github.com/microsoft/GridSFM/blob/f09034d8f3e3274d1759967932e290f79f5c2e60/power_grid/US/topology_solver_pipeline/run_opf_relaxation.jl#L1651-L1675)
counts *additions*, not all shunts in the model. The original 667 stay in place.

[The reconstruction](shunts.py) uses the embedded DC angles and the source
reactive budgets: demand, generator capability, existing shunts and branch
charging. For the loss estimate only, it divides the squared angle difference
by the absolute series reactance and allocates half to each end. Applying the
published margin and trigger predicts six additional reactors at external
buses **74, 102, 154, 226, 367, 724**, absorbing **2.020 MVAr at unit
voltage**. The six susceptances are frozen individually. The AC result is a
check on that prediction, never an input to it.

The [public Julia routine](https://github.com/microsoft/GridSFM/blob/f09034d8f3e3274d1759967932e290f79f5c2e60/power_grid/US/topology_solver_pipeline/run_opf_relaxation.jl#L807-L825)
now adjusts reactance for transformer taps in this estimate. That variant
predicts 28 additions here, not six. The untapped estimate reconstructs the
published point; it does **not** authenticate the historical solver revision.
The AC transformer equations themselves always use the actual taps.

## Frozen checks at the published point

| Quantity | Measured | Replay acceptance |
|---|---:|---:|
| Generator cost in the assembled graph | $131,431.94239154/h | Within $0.000001/h of published cost; also check source polynomials and each generator |
| Largest nodal P / Q mismatch, using published terminal flows and reconstructed shunts | < 4 × 10⁻¹³ MW / 2.0 × 10⁻⁷ MVAr | ≤ 10⁻⁶ MW / 10⁻⁵ MVAr |
| Largest nodal P / Q mismatch, using CVXOPF's admittance matrix and published voltages | 1.65 × 10⁻⁶ MW / 1.15 × 10⁻⁵ MVAr | ≤ 3 × 10⁻⁵ in each physical unit |
| Largest terminal P / Q differences, recomputed from voltages | 5.16 × 10⁻⁷ MW / 6.56 × 10⁻⁶ MVAr | ≤ 2 × 10⁻⁵ in each physical unit |
| Closest angle bound; peak thermal loading; signed interface flow | 18.58° headroom; 73.77%; +127.27 MW | Within the source angle, both-end thermal and interface bounds |

[The replay](replay.py) assigns the voltages and generation without clipping
the producer's small bound violations (largest: 0.0000135 MW on active
generation). It derives nodal injections and auxiliary voltage products from
the assembled admittance matrix, assigns the published terminal flows, and
evaluates every CVXPY constraint and variable bound. This verifies a
reference point and the adapter. It is not a fresh optimum, a timing
comparison, or evidence that CVXOPF converges from the producer's DC start.

## Independent snapshots

After the two original inputs are cached, obtain the
[04h model](https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/04h/arizona_model.json)
and check both builds without solving:

```sh
uv run --frozen python -m experiments.gridsfm_arizona.snapshots fetch-04h
uv run --frozen python -m experiments.gridsfm_arizona.snapshots check
```

Manual download name: `results/inputs/arizona_04h_model.json`. The morning
case uses that file's load and solar availability on the 16h network,
including the afternoon generators and shunts. Its cost should **not** be
compared as a reproduction of the producer's 04h case. See the
[input differences](morning/LAB_NOTES.md).

Only the next two commands start optimizers. Use the same fresh label for
the pair, from the repository root on macOS or Linux. Run sequentially:

```sh
uv run --frozen python -m experiments.gridsfm_arizona.snapshots run 16h mypair
uv run --frozen python -m experiments.gridsfm_arizona.snapshots run 04h mypair
```

Each command launches one single-threaded worker with a flat voltage start.
The solver gets 120 s and 3,000 iterations; the worker gets 180 s including
setup. Inspect `results/snapshots/mypair/<hour>/worker.log` and
`status.json`. Only an accepted status represents completion. Ctrl-C stops
the current attempt. An unstarted hour can be run separately. An attempted
hour is never overwritten or automatically retried; keep any failures and
use a fresh label for a new study. The accepted pair recorded in the
[notebook](LAB_NOTES.md) used label `pair002`.

To verify a completed pair and compare 16h to the published AC result
without solving:

```sh
uv run --frozen python -m experiments.gridsfm_arizona.compare mypair
```

The [hourly data notes](data_sources/LAB_NOTES.md) cover demand, timestamps
and solar inputs. The [storage inventory](battery_sources/LAB_NOTES.md)
distinguishes verified equipment ratings from unresolved assumptions.

## One-day battery study

Read the [three-arm results](DAY_RESULTS.md), [scientific plan](DAY_PLAN.md)
and [lab notes](LAB_NOTES.md).
Use the default input directory and the installation above. From the repository
root, `python -m experiments.gridsfm_arizona --fetch` and
`python -m experiments.gridsfm_arizona.snapshots fetch-04h` under
`uv run --frozen` supply the case files. The [hourly record](DAY_INPUTS.json)
ships with the experiment. No past solutions or API keys are needed.
An independent reconstruction from raw API responses is described in the
[data notes](data_sources/LAB_NOTES.md). The only solver here is IPOPT.

```sh
uv run --frozen --extra dev python -m pytest -q experiments/gridsfm_arizona
uv run --frozen python -m experiments.gridsfm_arizona.day_run check
```

The checks build the three problems and prepare derivatives without
optimizing. Make sure the supervisor can execute `ps -o rss= -p PID`
on macOS; Linux uses /proc. On this 36 GiB Mac, each worker is limited
to 16 GiB sampled RSS, 480 seconds of IPOPT wall time and 600 seconds
total. The following three invocations each run **one** new arm. Check
the outcome before proceeding: generator, then short, then long.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run next
uv run --frozen python -m experiments.gridsfm_arizona.day_run next
uv run --frozen python -m experiments.gridsfm_arizona.day_run next
```

`next` also resumes after a break between arms. It checks the completed
prefix, refuses changed execution inputs and never repeats an attempted
arm. Before long it verifies the short solution on the larger energy
boxes; the mapped solution is not used to start the optimizer. Ctrl-C stops
the active worker and consumes its slot. If an attempt is incomplete or
rejected, stop and investigate. No automatic retry or settings changes.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run status
uv run --frozen python -m experiments.gridsfm_arizona.day_run verify
```

These last commands do not solve. Look under `results/day001/<arm>/`:
`worker.log` for IPOPT, `resources.jsonl` for samples, `supervision.json`
for observed exit, `request.json` for provenance, `start.json.gz` and
`point.json.gz` for numerical coordinates, and `result.json` for outcome,
audit and hourly dispatch. `verify` reconstructs physical checks from saved
coordinates; a missing arm is not counted as a result.

## One continuous week

[Results and daily energy accounting](WEEK_RESULTS.md) · [Lab notes](LAB_NOTES.md)

For July 15–21, 2024 in Arizona, use the same installation and two case
downloads as above. [Weekly inputs](WEEK_INPUTS.json) and the day-one
cross-check ship here. No prior solves are needed for the baseline.
It uses the [short fleet](DAY_PLAN.md): 12 batteries, 936 MW, 2,694 MWh.
Each starts and ends the **week** at half capacity, with no daily resets.
All other physical, price and acceptance rules are the same as for the day.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week check
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week next
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week status
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week verify
```

Only `--week next` solves, once, under `results/week001/short/`. The worker
limit is 1,050 seconds including preparation and archival; IPOPT gets
900 seconds and 3,000 iterations. A supervisor samples worker RSS every
0.5 s and stops above 20 GiB. See `phase.json`, `resources.jsonl` and
`worker.log` for live progress. Ctrl-C stops the worker. One joint solve
has no resumable interior checkpoint: `next` reuses a completed attempt
and refuses an incomplete or rejected one. Retain that evidence and
reassess before a new attempt. The day and week use separate records.

### Weekly duration sensitivity

After a successful short week, in the same environment, increase the
durations of #51, #60 and #75 from one to four hours (3,369 MWh fleet).
The short and long requests must agree on data, network, solver options,
resources and environment. The historical short result predates support
for long in the three local model, audit and runner files. That exception
is specific to the recorded pilot. A fresh pair uses the same source.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-long check
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-long next
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-long status
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-long verify
```

Only `--week-long next` launches an additional solve, under
`results/week001/long/`, with the same limits and no retries. It first
checks the short solution on both models using the [energy translation](DAY_PLAN.md)
and writes `results/week001/embedded.json`. The long worker independently
starts flat; it checks the actual IPOPT start and options against short
before optimization. The same stop and monitoring rules apply to both.

To re-audit the pair, print dispatch and cost comparisons and overlay
energy changes and power in `results/week001/figures/duration_comparison.{png,pdf}`
without solving:

```sh
uv run --frozen --extra notebook python -m experiments.gridsfm_arizona.week_comparison
```

### Revised fleet: vary only #75

Use the weekly installation, network files and profiles above. This pair
does not require the earlier solves. The [site evidence](battery_sources/LAB_NOTES.md)
motivates 30 MW / 60 MWh for #51 and 25 MW / 100 MWh for #60.
The model contains these ratings; no spreadsheet or REGROW checkout is
required to run it. The same 866 MW fleet has 2,729 or 3,029 MWh as
#75 changes from 100 to 400 MWh. Q limits and discharge bids stay fixed.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-eia check
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-eia next
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-eia status
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-eia next
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-eia verify
```

Each `next` runs at most one new case under `results/week002/`, with the
same monitoring, limits and stop rules as week001. Resume between cases
with the same command. Check that short was accepted before starting long.
The runner first rechecks short, then adds 150 MWh to #75 alone at every
boundary and audits that dispatch against long. The optimizer starts flat
in both cases. `verify` replays completed results offline.

To reproduce the [revised comparison](WEEK_RESULTS.md#revised-fleet)
and its line plots in `results/week002/figures/` without solving:

```sh
uv run --frozen --extra notebook python -m experiments.gridsfm_arizona.week_comparison --week-eia
```

### Revised fleet: battery pricing

Start with the accepted **short** week from `--week-eia` above (#75 at
100 MW / 100 MWh). The four-hour run is optional for this comparison.
Use the same checkout, inputs, packages and native solver libraries.
The new run replaces all twelve battery discharge bids with a charge of
$0.01 per MWh entering or leaving each battery. It retains the original
reactive bounds, ideal storage dynamics and half-full weekly endpoints.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-pricing check
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-pricing next
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-pricing status
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-pricing verify
uv run --frozen --extra notebook python -m experiments.gridsfm_arizona.weekly_pricing --plot
```

`check` verifies the reference, reprices its entire dispatch on the new
model and compiles without solving. Only `next` runs IPOPT, once, under
`results/week003/short/`. It uses the same flat start as the reference,
checks the starting vector and options before optimization, and uses the
same monitoring and stop rules. The archived reference is not a warm start.
`verify` rechecks both dispatches offline. The final command prices both
schedules under each rule and plots fleet energy, net battery power and
nonbattery generation in `results/week003/figures/pricing_comparison.png`.

### Revised fleet: lossy batteries

Use the same checkout and environment after the ideal throughput-priced
week above. This comparison needs only `week002/short` and `week003/short`
from those instructions, not either four-hour solve. It keeps the
$0.01/MWh throughput charge, independent P/Q limits and weekly targets.
The [loss assumptions](LAB_NOTES.md#2026-12-12--week004-lithium-ion-storage-assumptions-before-the-run)
are 95% in each direction and 2% self-discharge per 730 hours.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-lossy check
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-lossy next
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-lossy status
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-lossy verify
uv run --frozen --extra notebook python -m experiments.gridsfm_arizona.weekly_pricing --lossy --plot
```

`check` validates the ideal control and compiles the lossy problem without
solving. Only `next` runs an optimizer. The worker checks the actual flat
start and IPOPT options against the ideal week. Repeating `next` skips an
accepted attempt. Ctrl-C stops the worker; an incomplete, interrupted or
rejected attempt consumes the one allowed solve. Keep its evidence and
stop. The same weekly resource limits apply.

`verify` rechecks both schedules from disk, including each device's
standing and conversion losses, energy balance and simultaneous operation
(at most 0.001 MW of overlap per battery-hour). The final command reports
the comparison and saves the line plots under
`results/week004/figures/loss_comparison.png`. Neither command solves.

### Revised fleet: free cyclic weekly endpoints

Use the same environment and the accepted lossy short week above. For each
battery separately, choose its starting energy within its capacity and
return to that energy after 168 hours. There is no daily reset. No other
inputs, costs, losses or solver settings change.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-cyclic check
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-cyclic next
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-cyclic status
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-cyclic verify
uv run --frozen --extra notebook python -m experiments.gridsfm_arizona.weekly_pricing --cyclic --plot
```

`check` replays the fixed-half point in both models at the same cost.
Only `next` solves; it allows one attempt in `results/week005/short` and
checks the flat start and IPOPT settings against week004. The same limits,
Ctrl-C and no-retry rules apply. `verify` checks both solutions independently
and repeats the fixed schedule comparison. The last command prints each
chosen endpoint and saves `results/week005/figures/cyclic_comparison.png`.

### Combined-cycle summer sensitivity (week006)

Start from the accepted free-cyclic week above. The [EIA component table](generator_sources/BLOCKS.json)
is included; [the generator notebook](generator_sources/LAB_NOTES.md)
explains the source archives, extraction and device assumptions. Change
only the 11 active-power maxima. Keep the same environment and native
libraries. Use `check` for solver-free replay and compilation. `next`
admits at most one attempt under `results/week006/short`. Same limits
and Ctrl-C policy as week005; repeating `next` skips an accepted result
and refuses a failed or incomplete one.

```sh
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-summer check
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-summer next
uv run --frozen python -m experiments.gridsfm_arizona.day_run --week-summer status
```

For an accepted pair use `--week-summer verify`. The original attempt
instead stopped at the [graph residual check](LAB_NOTES.md#2026-12-12--week006-solver-success-audit-rejection).
With that exact retained attempt, replay the rejection and inspect the
dispatch without solving or changing acceptance:

```sh
uv run --frozen python -m experiments.gridsfm_arizona.generator_sources.diagnose_summer
```

### Week007: tighter IPOPT constraint tolerance

This diagnostic requires the **original rejected week006 archive** as an
input, along with its controls and matching environment. It changes only
`constr_viol_tol` to 1e-7. From the repository root in that environment:

```sh
python -m experiments.gridsfm_arizona.day_run --week-summer-tight check
python -m experiments.gridsfm_arizona.day_run --week-summer-tight next
python -m experiments.gridsfm_arizona.day_run --week-summer-tight status
python -m experiments.gridsfm_arizona.day_run --week-summer-tight verify
```

Only `next` solves. It uses a fresh worker under `results/week007/short`
with the same limits and Ctrl-C policy. Repeating it skips a completed
success and refuses to overwrite or retry an unsuccessful attempt.
`verify` is for an accepted result; it rechecks the point on the summer
model and the wider week005 model without changing the old archives.

### Week008: spatially varying demand, unchanged weekly energy

Compare the accepted week007 point to one joint 168-hour AC solve.
The [data notes](data_sources/LAB_NOTES.md) explain the geography and
the 2018 control. Only the P/Q demand arrays change. The
[manifest](COUNTY_INPUTS.json) records source and output digests; the raw
county series and local estimates stay under ignored `results/county_inputs/`.

**Reconstruct the profiles.** Use the archive base URL supplied by the
maintainer as `AZ_ARCHIVE_URL`. From the repository root, prepare a
separate environment (Python 3.12; see the manifest for the exact
package versions). This is not the AC worker environment.

```sh
uv venv --python 3.12 --no-project experiments/gridsfm_arizona/results/county_inputs/.venv
AZ_DATA_PY=experiments/gridsfm_arizona/results/county_inputs/.venv/bin/python
uv pip install --python "$AZ_DATA_PY" 'tsgam-estimator @ git+https://github.com/nimish/estimator.git@f54d3a76f4ae375e99895539dc854f8f89eb1a5f' requests
"$AZ_DATA_PY" -m experiments.gridsfm_arizona.data_sources.county_fetch "$AZ_ARCHIVE_URL"
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
"$AZ_DATA_PY" -m experiments.gridsfm_arizona.data_sources.county_estimate 2018
"$AZ_DATA_PY" -m experiments.gridsfm_arizona.data_sources.county_estimate 2024
```

The preparation reuses saved county results from the same inputs, script
and environment. The 2024 stage checks all 15 controls before forecasting.
The included [bus mapping](data_sources/AZ_COUNTIES.json) needs no GIS
libraries at run time. To check it separately, use GeoPandas with the
pinned REGROW shapefile:

```sh
python -m experiments.gridsfm_arizona.data_sources.county_map /path/to/regrow/data/weather/c_05mr24.shp
```

**Run with the week007 AC interpreter**, not the estimation environment.
This matched replay requires the original accepted week007 archive and
its historical inputs. Exact estimate hashes are platform-sensitive;
keep any new data generation distinct if these change.

```sh
python -m experiments.gridsfm_arizona.county_inputs
python -m experiments.gridsfm_arizona.day_run --week-county check
python -m experiments.gridsfm_arizona.day_run --week-county next
python -m experiments.gridsfm_arizona.day_run --week-county status
python -m experiments.gridsfm_arizona.day_run --week-county verify
```

Only `next` launches IPOPT. Use Ctrl-C to stop. The one allowed attempt
is retained in `results/week008/short/`; starting again skips success or
stops on incomplete/rejected evidence. Same budgets as week007.
`verify` independently audits both points and compares starts and settings.

### Week009: site-specific photovoltaic availability

Run one July 15–21 AC week against the accepted Week008 county solution.
Keep the same county loads, network constraints, summer ratings, storage,
solver settings and starting vector. Replace the hourly upper bounds on
27 PV generators. Leave Solana (#14, solar thermal) unchanged.

[Source and method](data_sources/LAB_NOTES.md#2026-12-14--site-specific-pv-for-july-1521-2024-week009)
· [Hourly PV input](SOLAR_INPUTS.json) · [Weekly notes](LAB_NOTES.md)

The AC worker uses the frozen caps directly. It **does not need pvlib or
internet access**. This paired experiment requires the original accepted
Week008 archive and its inputs; see above. From the root, use the same
interpreter as the Week008 solve:

```sh
python -m experiments.gridsfm_arizona.day_run --week-solar check
python -m experiments.gridsfm_arizona.day_run --week-solar next
python -m experiments.gridsfm_arizona.day_run --week-solar status
python -m experiments.gridsfm_arizona.day_run --week-solar verify
```

`check` rechecks the control and compiles without solving. Only `next`
solves. It runs one worker with the Week008 limits and records the
attempt under `results/week009/short/`. Ctrl-C consumes the sole attempt.
Reinvocation skips an accepted result and stops on an incomplete or
rejected attempt. `verify` compares the saved native starts and settings
and replays both accepted points independently of IPOPT.

**Optional input reconstruction.** Supply the original 16h GridSFM
model in `results/inputs/` and the [EIA-860 2024 ZIP](https://www.eia.gov/electricity/data/eia860/xls/eia8602024.zip)
as `results/battery_sources/eia8602024.zip`. The first command uses curl to
cache missing USPVDB and ECMWF IFS / Open-Meteo responses. Run the second
in its own preparation environment. It regenerates and compares the
record byte for byte when present; a revision of a data product or a
different numerical environment can break this check. Do not overwrite
the study inputs to force a match.

```sh
python -m experiments.gridsfm_arizona.data_sources.solar_weather
uv run --no-project --python 3.12 --with pvlib==0.15.1 --with pandas==3.0.3 --with numpy==2.4.6 --with scipy==1.17.1 --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.data_sources.solar_pv
```
