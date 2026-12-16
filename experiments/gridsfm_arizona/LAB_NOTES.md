# Arizona AC snapshots — lab notebook

## 2026-12-11 | Before solving

Question: can CVXOPF recover the 16h reference cost independently, and can
the very same network operate at the 04h demand and solar availability?
These are two independent single-hour optimizations, not a day of dispatch.
We keep the battery-labelled generators as supplied; neither energy nor
charge/discharge chronology is being modeled.

- Work in this folder on `az-study`, base `597057cf9`. Retain the reviewed
  solver-free [replay](README.md) as the check against the original AC point.
  Pin the three files to GridSFM `2d770f48cb79cd8e5eae662a780edcb3ecec6c14`.
  Solve workers read only model files. The 16h DC angles enter the six-reactor
  reconstruction, not the IPOPT start.
- Hold the 730 buses, 1,356 branches, 78 generators, shunts (667 plus six
  reconstructed reactors), branch angle bounds and signed 2,100 MW interface
  fixed. At 04h substitute load P/Q and solar availability by ID. The morning
  source itself has 77 generators and different shunts. See the
  [input comparison](morning/LAB_NOTES.md).
- Two fresh processes, one after the other, starting with 16h. One attempt
  each, ordinary CVXOPF flat voltage start, exact IPOPT Hessian, library
  defaults except logging and limits (3,000 iterations, 120 s IPOPT wall;
  180 s per child including setup). One thread per math library. No recovery,
  tuning, or automatic retries. A failed solve is not a proof of infeasibility.
- Require native success (0), CVXPY optimal, finite primal and a separate
  audit: 0.0001 MW or MVAr for balances, terminal equations and generator
  bounds, 0.0001 MVA thermal excess, 0.0001 MW interface excess, 1e-6 p.u.
  voltage and 1e-6 rad angle/reference error, 1e-6 for graph rows and leaf
  bounds in their own coordinates, and $0.000001/h cost reconstruction.
  Compare the accepted afternoon cost to the published value only afterward;
  use 1e-6 relative as the comparison threshold. This is not a uniqueness
  or global optimality test.
- No changes to CVXOPF or the earlier reference data. Check both profiles,
  the reference point, rejection controls and attempt handling without
  solving before the first run. Raw evidence belongs in ignored `results/`.

Parallel investigations: [hourly data and alignment](data_sources/LAB_NOTES.md)
and [battery identities and capacities](battery_sources/LAB_NOTES.md).

## 2026-12-11 | Rehearsal and pre-solver failure

Both models built with 13,380 variables. The published point passed the
independent checks; reversing reactor signs and shifting angles failed as
expected. The original frozen replay was unchanged. Simulated timeouts,
interruptions and nonzero exits did not produce accepted results.

`pair001/16h` stopped in the pre-solve start-record callback. The existing
gzip publisher requires an iteration index for a time series. It wrote the
start, then raised before the call to native IPOPT. That attempt remains
intact. Switched both single-snapshot records to the project's immutable
plain JSON writer and exercised the entire publication path with an assigned
point in a temporary test directory. Six snapshot tests passed. Proceed
under `pair002` with the original settings and one native call per hour.

## 2026-12-11 | Independent results, pair002

Both solves passed all checks. The 16h solve cost **$131,431.943322/h**
versus **$131,431.942392/h** in GridSFM: +$0.000930/h, or +7.08 × 10⁻⁹
relative. Comparing generators and buses by source ID, maximum absolute
differences were 0.000207 MW, 0.2385 MVAr, 0.0000286 p.u. in voltage and
0.000401° in angle. This is strong agreement on real dispatch and cost.
The reactive dispatch differs slightly. Both are local AC solutions.

| Measured | 16h | 04h profiles on 16h equipment |
|---|---:|---:|
| Cost ($/h) | 131,431.94 | 88,686.54 |
| Demand (MW) | 7,821.68 | 5,162.93 |
| Solar dispatched (MW) | 1,154.97 | 22.21 |
| Gas + gas turbine dispatch (MW) | 2,723.26 | 1,182.97 |
| Branch real losses (MW) | 39.21 | 24.91 |
| Signed interface flow (MW) | +127.27 | +73.15 |
| Maximum branch loading | 73.77% | 76.74% |
| Smallest angle margin (degrees) | 18.58 | 21.43 |
| Voltage range (p.u.) | 0.9893–1.0555 | 0.9757–1.0500 |
| Generator reactive injection (MVAr) | +248.48 | −1,010.72 |
| Battery-labelled P (MW) / Q (MVAr) | 936 / +79.21 | 936 / −95.82 |
| Maximum nodal P / Q error (MW / MVAr), from voltages | 1.25e−9 / 3.13e−9 | 2.72e−9 / 4.30e−8 |
| IPOPT iterations / seconds | 35 / 0.747 | 24 / 0.530 |
| CVXOPF solve call / worker wall (s) | 0.816 / 1.652 | 0.592 / 1.439 |

The workers used the project lock versions (CVXPY 1.9.4, SparseDiffPy
0.10.0, cyipopt 1.7.0, IPOPT 3.14.19). The recorded IPOPT handoffs are
identical: voltage magnitudes one, all other coordinates zero, 13,380
entries. Effective options include tol 1e−7, adaptive barrier, no bound
relaxation. IPOPT returned 0 in each fresh process. Timings describe these
two runs only. The [comparison](compare.py) checked both workers' saved
hashes, code and environment agreement, rebuilt the models and audited
the saved points offline. The [morning notes](morning/LAB_NOTES.md) also
check conservation directly from terminal flows.

Two implications for the temporal study:

1. With the same reactive compensation the lighter hour has **higher**
   peak loading. At the receiving terminal of branch 515, signed P/Q change
   from +212.77/−9.92 to +220.32/+23.63 MW/MVAr. Both active and reactive
   magnitudes increase. A system demand peak alone need not select the
   most loaded hour on a given line.
2. All twelve battery rows dispatch at maximum in both cases. This is
   permitted by their generator boxes. A day built by repeating that
   dispatch would require 22,464 MWh of delivered energy. Even an ideal
   battery with equal initial and final energy must charge to supply every
   MWh it delivers. The next experiment should replace those rows, keep
   their buses, and specify the P/Q capability as well as the energy budget.
   Their reactive contribution changes sign across the two hours.

For a first day, use synchronized UTC inputs for the Arizona local day,
not two balancing authorities' local clocks spliced together. Keep the
two published demand checks separate from that scenario. The GridSFM
paper gives a seasonal solar profile description, but I did not locate
the full hourly factors in the [public solver pipeline](https://github.com/microsoft/GridSFM/tree/f09034d8f3e3274d1759967932e290f79f5c2e60/power_grid/US/topology_solver_pipeline).
Use a declared source for PV availability and resolve or explicitly bound
the unmatched battery assumptions before a chronological solve.

## Verification

Following the [reproduction steps](README.md#independent-snapshots) with
the existing lock-compatible environment, I rechecked all seven artifact
hashes per completed hour and the 95 recorded source files. The shared
start receipt SHA-256 was
`d469dcb31333d4133f3d9e7cb832bff0c121fbdedfc5b252d70806a58a1fe4b3`.
The solver-free replay matched the frozen JSON. The experiment and network
tests passed (86 tests; macOS OpenMP import warning), as did Ruff checks
and formatting. No chronological dispatch or additional OPF solves ran.

## 2026-12-11 | July 15 day study — before solving

[DAY_PLAN.md](DAY_PLAN.md) received independent scientific review. The one
finding led to an offline short-to-long feasible-point check and a revised
interpretation of any cost reversal. Rereview was clean. The three arms
and limits are fixed there. See [commands](README.md#one-day-battery-study).

Hourly record SHA-256 `ce3ec7d4ac961cfc6b2d34dea1c8baae728e37a1276fbf9c3c1fff82e7957d7b`;
demand 158,042.7986 MWh, solar availability 17,445.940904 MWh. No solver
starts are taken from any archive. Compilation alone uses the same default
leaf initialization as CVXPY (the direct reduction chain initially stopped
on unset Pg before we added that step). Native variables / constraints:
321,120 / 454,860 for generator and 321,708 / 456,348 for each storage arm.
The original 16h replay is unchanged. The provisional suite passed 108
tests, including an assigned AC point, a cyclic two-device witness, negative
controls and publication tests. A test child with a missing request exited
unsuccessfully; supplying the test request verified actual supervision, RSS
sampling and clean exit. On this machine ps from a Python subprocess and
pmset require execution outside the default sandbox. No scientific solves
were used for these checks.

## 2026-12-11 | day001 complete

[Results and interpretation](DAY_RESULTS.md). Three fresh processes, one
per arm in the planned order, no retries. Accepted 3/3, 86.76 worker-seconds
in total. All 108 experiment and network tests passed after the sources
were frozen; Ruff and format checks passed. A known macOS OpenMP import
warning appeared; the workers used one thread per math library. No other
solver ran. Raw records are ignored, under `results/day001/`.

With the original inputs and locked dependencies I used
`python -m experiments.gridsfm_arizona.day_run` under uv, actions
`check`, `next` (once per arm), `status` and `verify`. Verified all three
execution identities against the checkout. The stored starts have 17,520
unit voltage magnitudes and all other entries zero. The mapped short point
passed the long audit before the last launch, with no start transfer.
Reopening the saved primals independently of the day audit confirmed power
balance from stored terminal flows to 1.8 × 10⁻¹⁰ MW system-wide and the
cost, charge, discharge and endpoint calculations. Compressed primal SHA-256:

- generator: `8852ec7cc328ff24b10e75b8209930c97076a83f97369e9a161b01099703d567`
- short: `52594ca1abc5bd413e7c9b201ab33d050a6cc47a469ecff62ad5821dfc302197`
- long: `f23e5ae33005d7b9e206b8fbbddef39023efce77f8b4d65e014627fbccf0188b`

The main effect is loss of the generator representation's 22,464 MWh of
net energy. Changing the three unverified durations did not bind on this
day, even at one hour. Do not use this contrast to infer the value of
storage versus no storage.

## 2026-12-11 | week001 design, before launch

The owner requested a larger run after the day took ~30 s and ~2.39 GiB
sampled worker RSS. Can we solve a full Arizona week jointly, and will
the fleet move energy between days when only the weekly endpoint is fixed?
One full AC problem for July 15–21, 2024 local time, 168 consecutive
one-hour intervals. Use the short fleet alone (one hour for #51, #60,
#75); the day showed no material sensitivity to these three durations.
This does not establish insensitivity for a week. Keep the day network,
price, charge/discharge, Q and energy assumptions; 169 energy states per
battery, half full at both ends, no intermediate targets. No load slack,
fallback, additional optimization or claim of global optimality.

Check source coverage, first-day equivalence, and the continuous graph,
then prepare derivatives without solving. Use one fresh ordinary start,
same locked environment, exact IPOPT settings and audits as
[day001](DAY_PLAN.md) except for the [larger time and RSS budgets](README.md#one-continuous-week).
Linear scaling of the short day's sampled peak would suggest ~16.7 GiB;
factorization can scale differently. Check monitoring before launch,
retain even a failed attempt and do not retry. Verify the saved primal
independently. Report cost, energy balances, midnight inventories, binding
limits and usage. Monday's ending energy may differ from the single-day
target, so Monday cost alone cannot measure the value of a longer horizon.

## 2026-12-11 | week001 complete

[Weekly results](WEEK_RESULTS.md) · [commands](README.md#one-continuous-week) ·
[inputs](data_sources/LAB_NOTES.md). One short-fleet solve, no retries.
The original 38 Arizona tests passed before edits; 117 Arizona and network
tests plus six supervisor checks passed before launch. Ruff lint/format
passed. The day evidence still audits under the generalized reader; its
archived execution hashes are unchanged and predate the week extension.
Verified a live child RSS reading and thermal telemetry with the same
permissions as the numerical run. macOS reported no thermal warnings at
preflight. As in the day run there was an OpenMP import warning; worker
thread limits were one. No additional solver or alternate start was used.

Solver-free preparation: 2,251,884 variables, 3,194,148 constraints,
11,393,556 Jacobian and 1,861,944 Hessian entries. Observed 0.314 s for
reductions and 4.288 s for derivative setup. Native start: 122,640 ones
(one voltage magnitude per bus-hour), all other coordinates zero. At
about 110 s wall the worker had yet to print iteration 0. A one-second
macOS sample found the compute thread in MUMPS symbolic factorization
(`mumps_cst_amf_`) during multiplier initialization for all 91 samples.
This locates work during that sample, not a measurement of total time
spent ordering. No intervention. Iteration 3 was visible by ~162 s.

One supervised worker exited 0 and was reaped; 750 RSS samples. CVXPY
optimal and IPOPT status 0. Verified the request against the execution
identity and used `--week verify` to re-audit the archived primal from the
source equations. An additional hourly power check using the archived
terminal flows closed within 2.5 × 10⁻¹⁰ MW. Digests (SHA-256):

- WEEK_INPUTS.json: `9d1cd4c9b4e52f2e4d2aec9cef53f4e5b161fa381fc4f409a7e7d72379e741e8`
- results/week001/short/request.json: `6831d63bb8253dd82ed50004b81c41d1db1e57d5f6faaae7add775e9adc370e2`
- results/week001/short/point.json.gz: `ea2175d343a2605e4e367fc14bcd305046780cc1fa649d61105a4f0d05b64a2b`

## 2026-12-11 | Week duration sensitivity, before launch

Owner approved one additional joint 168-hour solve. Test the sensitivity
of the dispatch and cost to the assumed durations of #51, #60, #75, which
all reached both energy limits in the short week. Increase 100/25/100 to
400/100/400 MWh. Hold MW ratings, prices, hourly series and network fixed.
The 50% per-device boundary rule adds 337.5 MWh at both weekly endpoints,
with zero net supply. Compare changes from initial energy as well as SoC
fractions. The short optimum is not known globally. The mapped short
solution defines a feasible cost comparator under the daily accounting
rule; any higher cost beyond twice the accounting tolerance would be
a worse local result. Report changes in generation mix, losses, loading,
hourly battery dispatch and use of energy beyond the short inventory.

Verified the full original identity and independently audited the control
before enabling the long week. Only the model/audit arm restrictions and
local runner changed within execution scope. Reused the [single-worker
protocol](README.md#weekly-duration-sensitivity), no rerun of short.
The real short solution and its long embedding passed at the same cost
($22,031,339.596529); derivative dimensions unchanged. 122 tests passed,
including a solver-free control/long rehearsal, and Ruff passed. A live
sample of a disposable child and a thermal query passed before launch.

## 2026-12-11 | Week duration sensitivity complete

One new solve via `day_run --week-long next`. The prior short point passed
both source and mapped audits before launch. The complete native starts
and option receipts matched (identical compressed SHA-256). Both arms
retain 168 hours and 169 energy boundaries. IPOPT 0 / CVXPY optimal,
59 iterations, 368.274 s in IPOPT, 374.169 s solve call, 380.426 s worker
wall. Clean exit, worker reaped, 732 samples peaking at 7,279.17 MiB.
The original monitoring, budgets and tolerances held without retry.

Offline verification and [comparison](week_comparison.py) confirmed both
solutions; the larger case had worst nodal residuals under 7 × 10⁻⁹ MW
and MVAr, exact endpoints, cumulative drift below 6 × 10⁻¹³ MWh and
objective disagreement below $0.000002. A separate calculation from the
archived coordinates and original bids confirmed the $333.06 reduction,
including the offsetting $1,454.78 increase in discharge costs. See
[full results](WEEK_RESULTS.md#four-hour-sensitivity).

- Long request SHA-256: `5b25b4238f6f8ade622b79c655fd8f7a21eb8199cc93d3f4e4909a6e00b94880`
- Long point SHA-256: `c961f33ff4941fd9565972eacbe619aab2cb7dd3a6409b8caa382a43a53f9ef5`

## 2026-12-11 | week002: revisiting the fleet before launch

The [site evidence](battery_sources/LAB_NOTES.md#2026-12-11--eia-site-candidates-and-a-revised-weekly-sensitivity)
changes the question. In week001, #51 accounted for 164.12 MWh of the
198.08 MWh additional discharge from the three units. It exceeded 30 MW
in magnitude in 14 and 20 hours respectively. Both its power and its
energy excursion exceeded Wilmot's 2024 ratings. The synthetic model
may represent something different; the site match is an assumption.

With owner approval, run the same July 15–21 week twice with #51 set to
30 MW / 60 MWh and #60 to 25 MW / 100 MWh. How much of the duration
sensitivity remains when only #75 varies? Keep #75 at 100 MW with
100 or 400 MWh. Total 866 MW and 2,729 or 3,029 MWh. The source Q boxes
(including ±32.87 MVAr at #51), discharge prices and all other inputs
stay fixed. These are not reconstructed inverter capabilities or bids.
Any difference from week001 combines several assumptions; the comparison
within week002 isolates #75's duration under the half-full endpoint rule.

Use the original weekly limits and [audit](DAY_PLAN.md) and a fresh
single-thread worker per case. One attempt each, short then long, stop
on failure. Recheck the short point in both graphs before launching
long, adding 150 MWh only to #75 at all 169 boundaries. The mapped point
must have unchanged cost and pass the full audit. Both solves start flat.
Compare individual and fleet dispatch, energy relative to starting levels,
cost components, losses and binding limits. Report local results only.

Confirmed matching inputs, solver settings and runtime against week001.
Both new graphs compiled without solving (2,251,884 variables and
3,194,148 rows each). A disposable subprocess returned a positive RSS
sample and clean exit; macOS reported no thermal warning.

## 2026-12-11 | week002: two accepted 168-hour solutions

Ran `day_run --week-eia next` twice in order, with the same environment
as week001. Both workers exited normally and were reaped. No retries.
IPOPT returned status 0, CVXPY optimal. The native coordinate layouts,
`x0` vectors, fixed values and options matched. The start receipts differ
only in the run index (0 versus 1). Before the second solve, moving all
169 #75 energy boundaries up by 150 MWh preserved the entire short
dispatch and its $22,031,410.17 cost. This check did not initialize IPOPT.

| #75 | Iterations | IPOPT (s) | Solve call (s) | Worker (s) | Peak MiB | RSS samples |
|---|---:|---:|---:|---:|---:|---:|
| 1 h | 58 | 350.910 | 356.944 | 364.194 | 8,859.5 | 701 |
| 4 h | 57 | 345.866 | 352.070 | 358.332 | 8,018.6 | 690 |

Both `--week-eia verify` and `--week-long verify` passed offline. In the
new pair the largest nodal residual was under 7 × 10⁻⁹ MW or MVAr,
terminal energy errors were zero and accumulated drift was below
7 × 10⁻¹³ MWh. Independent repricing from the saved points confirmed
both objectives within $0.000002 and the difference of −$105.59.
The larger battery shifted energy across days, with a 342.89 MWh swing
between full and minimum charge. It exceeded the translated one-hour
range on 120 of 169 boundaries (0.0001 MWh threshold). The net effect on
cost is small because discharge bids offset $487.78 of the $593.37
reduction in other generation costs. [Weekly comparison](WEEK_RESULTS.md#revised-fleet).

SHA-256 under `results/week002/`:

- `short/request.json`: `78813878ab7eea8a7b073005f0cda1e0b934790e23b81ea185fa26c10d762149`
- `short/point.json.gz`: `939a52eff44eed9482ca00bd177be52b25a10c91a1920933224cc8992072ccd2`
- `long/request.json`: `31ff021237c6834ee86b402c8549e412054fe8673549b11ce421709289c5aabb`
- `long/point.json.gz`: `108f9f5881d3d84327e1e7fb48c270039e7bc538f5543c03e7ae8bd8d6a66d91`

Before launch: 149 tests passed, two opt-in checks skipped. After adding
the offline `week_comparison --week-eia` option, 128 Arizona and network
tests passed, with the known macOS OpenMP import warning. Ruff checks
passed. Recreated the PNG and PDF under `results/week002/figures/`.
The original comparison remains the no-argument default.

## 2026-12-11 | Visualizing the study in ppedit

I checked the [API guide](https://www.eudoxys.com/ppedit/ppedit.html) and
[ppedit source at a5228be](https://github.com/eudoxys/ppedit/tree/a5228bec18dd8e9c0159122fa8aba76e1231c35e).
This was a source and data review with an in-memory JSON layout check.
I did not install ppedit, open it in a browser, send it a case or run
a solver through it.

The existing adapter supplies the four numerical PYPOWER tables. Add
`geodata` with external bus number, latitude, longitude and searchable
name/device tags. All 730 buses have coordinates (724 distinct points).
There are 1,356 branches across 855 bus pairs, 225 with parallel circuits.
Keep the six additional reactors in bus Bs. For the map copy only, set
the MATPOWER ratio field to zero for the 822 source nontransformers:
all have unity tap and zero shift. Otherwise [the renderer](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/ppedit/static/app.js#L2050-L2083)
marks them as transformers along with the actual 534.

Attach the 12 [storage rows](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/ppedit/case.py#L288-L301)
to generator **row numbers starting at one**, not GridSFM IDs.
#51, #60, #75 become 49, 56, 70. Bus 566 has both #40 and #75, rows 40
and 70. The geographic view sums generator output by bus, whereas the
bus inspector lists individual generator rows and links to storage.
Use names and original IDs as metadata. For a solved snapshot, align
the load, solar limits, generator powers, voltages and battery energies
to the same selected hour; distinguish start and end energy.
Do not present the raw 16h generator setpoints as the revised fleet.

Use ppedit for inspection first. Its [multistep adapter](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/ppedit/_cvxopf.py#L705-L744)
models separate charge and discharge. Our ideal signed MW can be split
for **display** into positive discharge and positive charging magnitudes.
The default aging price of $0.01/MWh is absent from this study. Nor did
I find our experiment's custom angle and eight-line interface constraints
in that solve path. Loading a case and pressing OPF would not establish
a replay of this experiment. A read-only results import would let us
inspect an existing solution without changing the case or solving again.

### Suggestions for ppedit

- Make selected-hour demand, storage injection and end-of-hour SoC
  visible in the network inspector. The [Steps plot](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/ppedit/static/app.js#L3518-L3555)
  already reports net storage MW. The [diagram](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/ppedit/static/app.js#L2135-L2149)
  uses case demand and sums generator MW; the [adapter](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/ppedit/_cvxopf.py#L895-L907)
  separates charging from those rows. For modeled storage, count each
  discharge once and assign charging to its actual bus. This is a display
  concern inferred from source, not a finding about the optimization.
- At Desert Sands on Saturday July 20, 09:00–10:00 MST (interval 129,
  counting from zero), the short case has #40 idle while #75 charges at
  21.28 MW (53.24 → 74.52 MWh). The long case has #75 idle and #40
  charging at 2.34 MW (32.38 → 34.72 MWh). Preserve per-device IDs even
  when two storage symbols share a bus.
- The [multistep overview](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/README.md#L320-L325)
  says the steps are uncoupled. The [storage section](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/README.md#L384-L392)
  and energy recurrence above show that storage links them.

### Applying the 118-bus animation to the Arizona week

Reviewed the energy-research-overview checkout at `6055bcc`: `src/BranchFlows.tsx`,
`src/BatteryEnergy.tsx`, `provenance/extract_{pes,branch_flows}.py`.
The film animates the fixed-schedule full AC replay from `pes.json`.
Its moving markers encode direction; speed is for legibility. Reuse
the visual convention, not the film renderer or its one-battery-per-bus
assumption.

Offline check of both accepted week002 points: convert the per-unit
terminal injections to MW. For each branch compute (Pf − Pt)/2, reverse
its sign if the from bus number is greater than the to bus number, and
sum parallel branches. Both terminal powers are positive into the line;
their sum reproduces the audited losses. A pair counts as reversing if
its weekly minimum is below −10 MW and maximum above +10 MW. This is a
display threshold. **92 of 855 pairs** reversed in short, **93** in long;
six exceeded 100 MW both ways in each case. In short the three circuits
between Hassayampa (105) and Palo Verde (123) together carried 179.18 MW
toward Hassayampa Monday at 10:00 and 289.30 MW toward Palo Verde Friday
at 18:00. These are modeled hourly transfers, not measured flows.

Use the [step selector](https://github.com/eudoxys/ppedit/blob/a5228bec18dd8e9c0159122fa8aba76e1231c35e/ppedit/static/app.js#L3445-L3474)
as the study clock. Add play/pause and scrubbing; animate just the marker
layer between step changes without rebuilding the diagram. Keep direction
visible at a paused hour, with a static alternative. Use a common MW
scale for both runs; leave line color for loading. On the overview,
aggregate parallels and suppress markers on tiny or coincident spans.
Click to inspect circuits separately: retain both terminal P/Q, ratings
and loading. Never use midpoint MW for an interface or overload check.
Keep labels and plots on actual solved steps; intermediate animation
frames are not AC solutions.

Link a selected battery to a plot of 12 normalized energy traces and
total MWh divided by total capacity. Show 168 power intervals and 169
energy boundaries with one shared cursor. A first demo could replay
Saturday on the map, focusing on the 09:00 battery switch between cases
and the direction change on 105–123 from 10:00 to 11:00. No ppedit
changes, animation renders or additional solves were made for this review.

## 2026-12-11 | Opened the Arizona network in ppedit

At the owner's request, installed ppedit 0.5.1 (a5228be) with pypower8
(c23c984) in a temporary Python 3.12 environment, separate from the study.
Used `results/ppedit/display.py` to recheck the accepted week002 short
point and export interval 139, Saturday July 20, 19:00–20:00 MST. Demand
was 8,509.02 MW; net battery discharge peaked at 458.46 MW. The file
`results/ppedit/Arizona_Sat_2024_07_20_1900_MST.json` had SHA-256
`272fd9759e445654e95c01bbdc8c5f98bcdd56fe9bb9541ad2c80e345e08d39b`
when opened. Both files are local to the ignored results directory.

The display copy uses that hour's demand, available solar, dispatch,
voltages and battery boundary energies. It retains the reconstructed
shunts and uses MATPOWER's zero tap code for the nontransformers.
Station and device tags include the original generator IDs. At bus 566,
#40 and #75 discharge 13.89 and 39.00 MW respectively. ppedit read all
730 bus locations, 1,356 branches, 78 generators and 12 storage records;
`ppedit check` reported no issues. Opened Geodata and Force layout in
separate tabs, Simple style, with labels off. Both tabs share a case.

This is a display of one archived hour. It does not load the study as
a ppedit solver result or reproduce the weekly objective and constraints.
No PF or OPF was run.

## 2026-12-12 | week003: battery economics only, before the solve

Question: how much does the revised one-hour fleet's weekly behavior depend
on using the source's generator discharge bids for the batteries? Compare
the accepted week002/short dispatch to **one** new 168-hour AC solve with
$0.01/MWh of individual battery throughput, in either direction. Keep the
same 866 MW / 2,729 MWh fleet (#75 at one hour), network, time series, ideal
energy accounting, weekly endpoints and solver settings. No daily resets.
I expect more cycling; whether it meaningfully reduces nonbattery generation
cost or peak output is open. Compare the schedules under both cost functions;
a price change on unchanged actions is not a dispatch benefit.

Reuse the existing discharge epigraph d >= max(p, 0), in p.u., with positive
p for injection. Pay 0.01 times baseMVA times (2d - p) summed over devices
and one-hour periods. This gives |p| at a tight epigraph. Independently price
absolute battery MW and audit tightness. Before solving, the original point
passed the new physical and cost checks: $22,031,410.17 as published by
week002/short and $21,969,100.39 repriced. The difference ($62,309.78)
requires no schedule change. Native model size: 2,251,884 variables and
3,194,148 constraints. Check the full native start and options before IPOPT.

The original temporary environment was incomplete. Recreated from the frozen
lock in a fresh temporary environment and reused the original surviving
cyipopt extension (a new build had a different binary hash). Checked the
interpreter and package versions, platform, native extension and IPOPT hashes
against week002. Environment path differs. Control request SHA-256 starts
78813878; control point 939a52ef. Rehearsed worker RSS sampling and pmset
under the launch permissions. Same one-worker, 20 GiB sampled RSS, 1,050 s
worker, 900 s IPOPT and 3,000 iteration limits. No retries.

## 2026-12-12 | week003: accepted, audited and repriced

One `day_run --week-pricing next` at 08:10 UTC. IPOPT returned status 0
in 64 iterations (396.643 s). Worker 409.01 s; 781 samples, 8.06 GiB peak.
The two start archives are byte-identical (SHA-256 prefix 41936f30);
the new point SHA-256 is
`f194bd5f9ddf64c5ed96a6bb7c2a6a4aeb17f8b99edbe86b22ece5ddc7031092`.
Removing bid curvature reduced Hessian entries by 2,016; both Jacobian
counts matched. Maximum P/Q mismatch 7.63e-10 MW / 3.82e-9 MVAr, trajectory
error 9.10e-13 MWh or less, fee discrepancy under $0.000002. Both weekly
endpoints matched. No rejected checks. The Arizona, network and supervisor
tests passed (153 passed, 2 skipped; existing OpenMP import warning).
Offline verification passed for week003, week002 and week001.

The [weekly comparison](WEEK_RESULTS.md#battery-pricing) changed my
interpretation of interday storage. Under the new rule the fleet fills
every day and carries effectively nothing across the six internal
midnights. Discharge rose from 4,017.65 to 19,995.49 MWh. At the same
throughput prices the change in dispatch reduces the bill by $170,040.52;
the old bids instead favor the old dispatch by $92,022.93. Only 21.23 MWh
of the new discharge offsets simultaneous charging by other units.
The new rule is equivalent here to $0.02 per discharged MWh because
endpoints match and efficiency is ideal. We changed the bid level and
curvature together. No loss, duration or daily reset follow-up was run.

## 2026-12-12 | week004: lithium-ion storage assumptions before the run

Question: do the daily cycles of week003 survive realistic conversion and
standing losses? Keep the July 15–21 inputs, revised short fleet, 50%
individual weekly endpoints (no interior targets), $0.01/MWh on each
direction and all GridSFM P/Q boxes. Compare one new 168-hour AC solve to
the archived ideal throughput schedule, not to the discharge-bid case.

The cached [EIA-860 2024](https://www.eia.gov/electricity/data/eia860/archive/xls/eia8602024.zip)
storage workbook, Operable sheet U:X, reports LIB (lithium-ion) alone for
the seven matched generators, #74's plant and candidate sites #51 and #60.
See [the matching evidence and worksheet rows](battery_sources/LAB_NOTES.md).
These account for 2,599 of the 2,729 modeled MWh. Assume the same family
for #57 and #75; no subtype or unit-specific efficiency is established.

[DNV, Table 26](https://www.faraday.ac.uk/wp-content/uploads/2021/10/TEA_Report_Faraday_BESS_FINAL.pdf#page=191)
gives 90–92% AC round trip at the power conversion system and 2–3%
self-discharge per month. Use 95% each way (90.25% before standing loss),
2% self-discharge per 730 hours and hourly retention 0.98^(1/730).
This is an inverter-terminal scenario, without separately modeled site
loads such as HVAC. Keep the original usable MWh bounds. The same AC
network already represents branch losses.

Use CVXOPF's StorageUnitLossy coupling and throughput functions. In each
original generator row, discharge = baseMVA × D and charge = baseMVA ×
(D − Pg), in MW. Both are nonnegative, with net injection baseMVA × Pg.
These coordinates keep the same start, injections and independent P/Q
limits. We do not add a second injection or assume a circular inverter
rating. Verify the entire energy path, both endpoints, gross throughput,
conversion and standing losses and per-device energy closure. Reject
same-device overlap above CVXOPF's 0.001 MW limit. Different devices can
operate in different directions. The energy price threshold for arbitrage
increases, so discharge and the extent of daily cycling may fall.

One supervised worker, 20 GiB sampled RSS, 1,050 s worker, 900 s IPOPT,
3,000 iterations, no retries. Start layout and all 2,251,884 flat-start
values matched week003 in a solver-free reduction. Verify the native
handoff and options again before optimization. Worker RSS and pmset
rehearsed successfully. Archive in `results/week004/short/`.

A control with week003 injections and states unchanged passed physical
network, box and price checks but missed the lossy transition by as much
as 13.713 MWh. Independent replay and the graph agreed. The 35 focused
tests and final solver-free compilation passed (11,395,572 Jacobian and
1,859,928 Hessian entries).

## 2026-12-12 | week004: accepted and rechecked

One `day_run --week-lossy next` at 08:42 UTC. IPOPT status 0 in 64
iterations, 398.039 s native, 417.73 s worker. Peak 7.04 GiB over 791
samples; the final RSS lookup coincided with observed clean exit and
the supervisor reaped the child. Start SHA-256 identical to week003
(41936f30…). New point SHA-256:
`1b385e7d47a92ce39d98606c23942c1257ee82bad043e62df5ed5b39e8dc822c`.
Offline checks of both points passed. Peak balance residuals were below
2e-10 MW and 3.4e-9 MVAr; max same-device overlap 3.19e-10 MW or less,
per-device loss-adjusted closure below 4e-13 MWh, maximum reconstructed
trajectory discrepancy below 9e-13 MWh. No retries or setting changes.

[Weekly comparison](WEEK_RESULTS.md#lossy-batteries): the new fleet
delivered 17,750.06 MWh and lost 1,923.69 MWh, of which only 5.79 MWh
was self-discharge. Daily filling and emptying persisted. Both schedules
start and end at half capacity; the main differences in fleet SoC were
on the first and last days. Verified each schedule with its own physics
and matched prices. The plots and numerical comparison are regenerated
offline using `weekly_pricing --lossy --plot`. The original pricing
comparison also replays unchanged. The final Arizona suite passed
(67 tests), as did Ruff lint and formatting.

## 2026-12-12 — week005: free cyclic endpoints (before the run)

Question: is the late Sunday charge driven by the prescribed 50% endpoint?
Keep the week004 lossy week, dispatch costs and solver setup fixed. Instead
of fixing each battery at half capacity twice, require only that its energy
at the end of Sunday equal its own energy at the start of Monday; choose
the initial energy within its bounds. No intermediate resets. Compare the
chosen endpoints, first and last day and intervening days, cost, throughput
and losses. A fixed-half trajectory is feasible in the larger set, but IPOPT
can find a different local solution; a cost improvement is not guaranteed.

One new supervised solve, no retries. Week004 is the archived control, not a
warm start. Its full point passed both models' audits at $21,865,161.04.
Native start and layout matched all 2,251,884 coordinates before solving.
3,194,136 constraints (12 fewer). Preflight compared the control hashes,
inputs, loss terms, settings, environment and all but the three local
files implementing the boundary change. The worker rechecks effective
IPOPT settings and start. Tested individual non-half endpoints, opposing
errors with zero fleet residual, first-boundary bounds and no repeat of
a successful attempt. A disposable process returned positive RSS under
launch permissions; pmset responded with no warnings recorded. The same
900 s IPOPT, 1,050 s worker and 20 GiB RSS limits apply.

## 2026-12-12 — week005: result

The solver-free selection (Arizona, network and shared runner tests) passed
162 tests with two host-only skips. In the extra host checks, the injected
missing-RSS/exit race twice took longer than the 250 ms grace period under
heavy CPU load. Both times the supervisor stopped and reaped the fake
worker. After CPU headroom returned both host checks passed at unchanged
settings. No solver launch until then. Ruff lint and formatting passed.
The repeated CVXPY OpenMP import warning was also present for the control.

One attempt at 01:04:41 PST, normal exit, worker 766.16 s, IPOPT 729.25 s,
62 iterations, 7.13 GiB peak sampled RSS (1,406 samples). The host load rose
again during the run. Almost five minutes elapsed from IPOPT entry to the
first printed iterations. The runtime difference from week004 is not an
isolated measurement of the cost of changing the boundary. No retries.
The two archived native start files have the same SHA-256:
`41936f3074ae4d64e560d08ecd08ab254813a26a6417ff7eff4a0418766d1ff4`.
The week005 request and point SHA-256 values are respectively
`0a2681bbbed5d1b4e581cce6d44cc76adbbf9d942e1625d722caa170fc81ba07`
and `3738289fc6d6eb42033c213ed30f5f14400f984e19b5d7095a04f390b9bc5881`.

Independent replay of both points passed. The new point had maximum
balance errors below 2e-10 MW and 3.1e-9 MVAr. Maximum same-device overlap
was 2.59e-10 MW, energy closure error below 4e-13 MWh, and every battery
returned to its own initial energy. The fleet began and ended at about
1e-7 MWh in total. [The daily comparison](WEEK_RESULTS.md#free-cyclic-weekly-endpoints)
shows where the $2,730.37 saving came from. The two-hour terminal charge
disappeared; all five interior days agreed to numerical precision at fleet
level. No daily reset or requirement to empty was imposed.

## 2026-12-12 | Generator identity and operating assumptions

I checked all 66 nonbattery rows against EIA-860 and compared the retained
free-cyclic week with July EIA-923 production. The [generator inventory
and dispatch checks](generator_sources/LAB_NOTES.md) distinguish unit IDs
from plant references and identify where summer capacity, combined-cycle
operation, hydro budgets and solar technology could affect dispatch.
No new solves or changes to the modeled fleet.

## 2026-12-12 | Week006: combined-cycle summer limits, before solving

How much does seasonal capacity of the represented combined-cycle units
change the July dispatch and storage schedule? One approved 168-hour AC
solve versus week005. The only change is the maximum real power of 11
existing generator rows. For each, preserve the fraction of block nameplate
represented in GridSFM and apply it to the corresponding EIA-860 net summer
MW. Group components by plant and Unit Code, never by steam turbine alone
or by all units at a plant. The case is a partial system: this is an
equivalent-generator assumption, not a finding about rights to capacity.

The 31 components (nine 2:1 and two 1:1 blocks) reduce modeled capacity
from 2,889.70 to 2,502.79 MW. The reference dispatch exceeds the new limits
by 37.36 GWh summed across units and hours. This requires redispatch.
Compare cost, thermal output, storage discharge and inventory, solar,
losses, and network loading. A feasible revised solution must also pass
the original model at the same cost. No claim of global optimality.
Do not add generation, change minimum outputs or refit any costs.

Week005 is the exact archived control, not a warm start. Keep free cyclic
endpoints, losses, cycling price, all P/Q loads and other limits. Same
flat-start handoff and solver options required. One attempt (no retry),
900 s IPOPT, 1,050 s worker, 20 GiB RSS. Solver-free check passed:
2,251,884 variables, 3,194,136 constraints, reference $21,862,430.67.
The checkout .venv had CVXPY 1.9.3/SparseDiffPy 0.6.1; the identity
check stopped it before execution. The control's separate Python 3.11
environment matches the current lock (1.9.4/0.10.0), native binaries and
checkout source. 76 Arizona tests passed there, including the new block
checks and single-attempt rehearsal. A disposable subprocess reported
positive RSS and exited cleanly. pmset reported no recorded warnings.

## 2026-12-12 | Week006: solver success, audit rejection

One attempt, no retry. Worker exited 0 and was reaped after 342.63 s,
660 RSS samples with peak 8.00 GiB. IPOPT 3.14.19/MUMPS took 330.69 s
and 59 iterations (native 0, CVXPY optimal). Scaled NLP error 4.86e−8.
The runner correctly stopped with `audit_rejection`. The unchanged graph
limit is 1e−6, and the maximum unscaled constraint error was 3.4941e−6
in both the IPOPT log and the restored CVXPY graph. Other checks passed.
The weekly native start file was byte-identical to week005. Request SHA:
`b794c45476adda7a6df61287724fa21698f470a553e01ca1b8f2623c50a3eac8`;
point SHA:
`fd92eec845e690db2c997e1b6549a05353d79540aaf344464ae236d354255cd1`.

The [offline diagnosis](generator_sources/diagnose_summer.py) reproduces
the rejection, then evaluates the individual reactive terms directly from
complex voltages and admittance. Twelve entries of Q_vec exceed the limit
at 03:00 and 04:00 MST on Monday. They involve buses 49/306 (five parallel
branches) and 296/704 (one very short electrical link). The largest is
the diagonal term at bus 49 at 04:00: 3.49e−6 p.u. on a 14,402.42 p.u.
term, about 2.43e−10 relative. These are intermediate admittance products,
not measured line flows. Large opposing errors nearly cancel within the
bus sums. Independent terminal-flow reconstruction finds maximum balance
errors of 5.57e−7 MW and 3.07e−7 MVAr, with zero thermal or interface
excess. Maximum battery energy closure error 3.13e−13 MWh. Cost discrepancy
below $4e−9. No point was projected or corrected.

**Diagnostic comparison only.** Combined-cycle generation fell 28.87 GWh;
coal rose 11.80 GWh, simple-cycle GTs 8.53 GWh, other gas including
Copper Crossing 7.88 GWh. Line losses fell 183.86 MWh. The objective rose
from $21,862,431 to $22,131,127 (+$268,697, 1.23%). Battery discharge was
18,145.67 vs 18,145.83 MWh, but fleet energy differed by up to 96.83 MWh
(3.55% of capacity). Both traversed the full 2,729 MWh range. Branch 448
was still the most heavily loaded at 96.23%. These numbers describe the
returned point, not an accepted replacement for week005.

**First numerical follow-up, not run.** The recorded native options set
`tol=1e-7` and `bound_relax_factor=0`, but do not set `constr_viol_tol`.
[IPOPT's stopping rules](https://www.coin-or.org/Ipopt/OPTIONS.html)
distinguish scaled NLP error from the absolute unscaled constraint limit
(default 1e−4). Before changing any equations, test an explicit
`constr_viol_tol=1e-7` against the unchanged 1e−6 graph check in a separate
attempt. This would be a solver-settings diagnostic, not the original
matched comparison. It does not guarantee convergence.

**Potential library work:** investigate scaling the Ybus P/Q defining
equalities or eliminating redundant intermediate coordinates, with matched
derivative and original-unit checks. The absolute graph criterion itself
belongs to this experiment. Keep it separate from a physical tolerance
and from the solver's scaled stopping rule. Do not change it retroactively.
See the [fleet study](generator_sources/LAB_NOTES.md) for the block mapping,
EIA-923 interpretation correction and other device API needs.

## 2026-12-13 | Week007: tighter unscaled constraint limit, before solving

Does asking IPOPT for `constr_viol_tol=1e-7` let the same summer week
pass the existing absolute graph check (1e-6)? If so, how much do cost,
dispatch and stored energy change relative to the returned week006 point?
Week006 remains a rejected diagnostic reference, never a warm start.

One new supervised attempt under `results/week007/short`. Compare the
whole execution identity with the archived request, except the runner
source that adds this mode and the one new solver option. Require the
same actual starting coordinates, layout and options at both the adapter
and native IPOPT handoffs apart from this explicit limit. Keep `tol=1e-7`,
all physical and graph checks, and 900 s IPOPT / 1,050 s worker / 20 GiB
RSS limits. Stop on rejection, interruption or resource failure. No
automatic retry. Do not replace the result of the original comparison.

The week006 environment matched in full before editing: CVXPY 1.9.4,
SparseDiffPy 0.10.0, cyipopt 1.7.0 and the same native libraries.
Solver-free compilation reproduced 2,251,884 variables and 3,194,136
constraints. The host rehearsal read positive RSS from a disposable
child, reaped it and found no recorded macOS thermal warning.

## 2026-12-13 | Week007 result: accepted after six additional iterations

The tighter stopping rule was sufficient on this case. All printed IPOPT
iteration rows from 0 through 59 matched week006 exactly. The earlier run
stopped there. This time the unscaled constraint residual crossed the graph
limit at iteration 61, crossed 1e−7 at 62, and reached 2.66e−10 at 65,
when IPOPT returned native status 0 and CVXPY reported optimal. This is
a local AC solution. No model equation, start or audit limit changed.

| Measurement | Week006 (rejected) | Week007 (accepted) |
|---|---:|---:|
| IPOPT iterations | 59 | 65 |
| Maximum graph residual (limit 1e−6) | 3.4941e−6 | 2.6557e−10 |
| Maximum nodal imbalance, MW | 5.57e−7 | 1.96e−10 |
| Maximum nodal imbalance, MVAr | 3.07e−7 | 3.46e−9 |
| Weekly objective, $ | 22,131,127.4837 | 22,131,127.4575 |
| Combined-cycle dispatch, MWh | 398,839.386 | 398,839.387 |
| Gross battery discharge, MWh | 18,145.833 | 18,145.832 |
| IPOPT / worker wall, s | 330.69 / 342.63 | 371.56 / 384.83 |
| Peak sampled worker RSS, GiB | 8.00 | 7.29 |

The graph error fell by a factor of about 13,157 for a $0.0262 decrease
in cost. Comparing the two saved points in generator-ID order, the
largest absolute real-power change was 0.00754 MW for nonbattery units
and 0.211 MW for batteries (#71 at 03:00 MST Monday). Fleet net battery
power changed by at most 0.00686 MW. Across all 169 boundaries the largest
energy difference was 0.229 MWh for an individual device and 0.00541 MWh
for the fleet. The extra iterations resolved the audit discrepancy without
materially changing the dispatch conclusions. The wall-time difference
includes host variation and is not an estimate of the cost per extra step.

Relative to the accepted week005 cost of $21,862,430.67, the accepted
summer point costs $268,696.78 more (+1.229%). This comparison now uses a
tighter unscaled constraint limit for the summer point; week006 remains
the original matched-settings attempt and is still rejected. The tighter
setting has not been adopted as a default.

**Verification.** The 79 Arizona tests passed, including negative controls
for mismatched options and starting coordinates. One supervised attempt,
18:13:49–18:20:14 PST, normal exit and child reaped, 739 RSS samples.
All 2,251,884 native initial values and the full layout matched. Both
recorded option dictionaries differ only by the new explicit limit. The
start archive hash changes because it also stores those options. The
independent [verification command](README.md#week007-tighter-ipopt-constraint-tolerance)
passed the summer point under both sets of physical limits at the same
cost, and rechecked the original week005 point. Energy closure error
was 5.68e−13 MWh, cost reconstruction error $3.73e−9, and thermal and
interface excesses were zero.

Archive: `results/week007/short/`. Request SHA-256:
`c762c83ab18323c52ee308662363e2835b423ac04737a4bd2af349f41ed2915b`;
point: `c0b3b96a2c1452ebef4e232f4b674bb80c272e8e6720dce0321d586fe7ff104a`;
result: `1aba8ab1fa78d49e80ff10027c58574962156ac08bedda168c9d5c0ed37759ff`.

## 2026-12-14 | Week008: isolate spatial variation in hourly loads

Would the same aggregate demand change losses, congestion, dispatch and
storage use if the hourly load shapes differed across counties? Compare
against accepted week007 for July 15–21, 2024. Keep its hourly AZPS and
0.1111 × PACE withdrawals, each bus's weekly MWh and Q/P, and all solar
availability, devices, limits, start, solver and acceptance settings.
Use positive county load profiles as weights and alternate rescaling
within each group to the hourly and bus energy totals. This tests
spatial redistribution, not observed utility service territories.

The archive listing has 2018 estimates but no 2024 estimates for AZ.
Owner approved local estimation using the published TSGAM procedure
conditional on reproducing 2018. Check every county-hour within 1e−8 MW
before using any 2024 prediction. The upstream estimator restores the
reference series in 2018; this checks the training target and clock, not
out-of-sample accuracy. Use the actual 2024 county weather and calendar.
See [source notes](data_sources/LAB_NOTES.md) for inputs and limitations.
One new full AC attempt at most, no retry or relaxation of week007 checks.
The 79 existing Arizona tests passed before changes.

**Preflight.** All 131,400 reference hours reproduced exactly after CSV
parsing. The 2024 forecasts use actual archived weather, not 2018
proxies. All 2,520 selected county hours are finite, positive and free
of lag fills. The county assignment covers all 730 buses. A separate
reconstruction using county/group cells rather than individual columns
agreed within 5.36e−12 MW on all 122,640 bus-hours. The largest weekly
bus discrepancy was 7.54e−10 MWh, hourly group discrepancy 2.00e−11 MW,
and Q/P discrepancy 1.11e−16. Half the sum of absolute bus MW changes
averages 125.439 MW, peaking at 226.962 MW on July 20 at 19:00 MST.

The original $22,131,127.46 week007 passed offline replay; its solar
array, summer limits, clocks and environment match. Compilation gave
2,251,884 variables and 3,194,136 constraints. Input manifest SHA-256
`fdf4877b4a652818aafc922f81ddd0a1458149b4f9107a4f841163b09b1d798c`.
The 89 Arizona tests passed, including the one-attempt rehearsal.
The host saw positive child RSS, reaped it and reported no thermal
warning. Keep 900 s native / 1,050 s worker / 20 GiB, the two 1e−7
IPOPT tolerances and the existing independent graph and physical audits.
Compare all actual starting coordinates and options before IPOPT runs.

## 2026-12-14 | Week008 result: accepted

One supervised joint AC solve, July 15–21, 2024 MST. Both saved
points passed independent replay (`--week-county verify`), including
matching starting coordinates and IPOPT settings. The prior summer
comparison also still passes its own offline replay. The county case
preserves hourly group demand, weekly bus energy and the original
solar caps. See [data notes](data_sources/LAB_NOTES.md) for the separate
REGROW solar investigation.

| Measurement | Week007 | Week008 (county shapes) |
|---|---:|---:|
| Demand (MWh) | 1,141,252.96 | 1,141,252.96 |
| Total cost ($) | 22,131,127.46 | 22,132,779.14 |
| AC branch losses (MWh) | 5,526.98 | 5,585.03 |
| Solar dispatched (MWh) | 114,895.88 | 114,895.88 |
| Gross battery charge (MWh) | 20,111.879 | 20,111.860 |
| Gross battery discharge (MWh) | 18,145.832 | 18,145.833 |
| Peak branch loading (%) | 96.23 | 96.14 |
| Hours × branches at or above 90% | 17 | 18 |
| Peak interface flow (MW) | 826.17 | 827.61 |
| Minimum voltage (p.u.) | 0.97584 | 0.97398 |
| IPOPT iterations | 65 | 64 |
| Native IPOPT time (s) | 371.56 | 361.51 |
| Worker wall time (s) | 384.83 | 374.99 |
| Sampled peak RSS (GiB) | 7.29 | 7.59 |

Cost rose by $1,651.69 (0.00746%) and losses by 58.05 MWh (1.05%).
The two gas categories together produced 66.06 MWh more. Neither case
encountered a binding branch thermal limit. Both peaked on the from end
of branch 448 at noon Monday. At the hour of largest load redistribution
(Saturday 19:00), branch 163 fell from 45.45% to 39.24% of its rating,
the largest absolute change in branch loading. The maximum absolute
hourly change in interface flow was 17.13 MW. Compare the larger of
the apparent powers at the two terminals to each branch rating.

**Where the charge went.** With only weekly closure imposed, the fleet
again filled to 2,729 MWh daily and was essentially empty at each local
midnight. The largest hourly change in fleet power was 8.22 MW, and
the largest change across all 169 fleet energy boundaries was 26.97 MWh.
But at 07:00 Thursday July 18, #65 at bus 710 held 714.02 instead of
629.08 MWh and #71 at bus 606 held 147.53 instead of 209.75 MWh.
Together with the other ten batteries the fleet held just 3.92 MWh less.
The largest individual power difference was #71 at 04:00 Friday:
charging at 1.06 instead of 28.83 MW. These are differences between
two local solutions; they show how much fleet totals can hide, not
that every change was required by feasibility or cost.

**Checks.** Native optimal exit. Unscaled constraint violation 2.64e−8;
independent peak bus residuals 3.95e−9 MW and 1.64e−8 MVAr. Energy
closure error 5.12e−13 MWh, maximum charge/discharge split discrepancy
3.38e−8 MW, no thermal, voltage, endpoint or interface excess. Rebuilt
cost agrees to the reported precision. Worker ran 19:37:07–19:43:22 UTC
(721 RSS samples), exited normally and was reaped. One attempt; no retry.

Archive: `results/week008/short/`. Request SHA-256:
`e3216b662b6a1b69289f61bf10a23832e757f5eb1d2dbdabd3ce94d908ca9d86`;
point: `8cc83c11181cff3d1bf54d98d008ce04425a26401129afdc84a40cf839336ba2`;
result: `ca270534a71147c0b426e5199dfb537b937f48115f196637cae3d6fb662d8f46`.

## 2026-12-14 | Week009: replace the common PV proxy

Question: how do solar availability, evening dispatch, cost and battery
cycling change with site-level PV conversion rather than the single
Phoenix GHI multiplier? Compare July 15–21 against the accepted week008
county loads. Replace only the 27 PV rows of the 28-row hourly solar
ceiling, never their installed AC MW. Keep the 140 MW Solana thermal
row's existing proxy. Separate unit matches from equipment assumptions.
This one comparison changes both the irradiance inputs and conversion
model; it cannot isolate geographic diversity by itself.

Use USPVDB centroids and EIA-860 equipment for keyed PV, the published
Chirreon DC rating, and local bus proxies elsewhere. Use 2024 ECMWF
IFS hourly historical weather via Open-Meteo; check sites, clock, units,
coverage and darkness. Apply pvlib transposition, thermal and DC power
models and an explicit inverter efficiency curve and AC clipping. No
new rooftop subtraction, load adjustment, or fit to the earlier solar MWh.
Check hourly solar bounds, demand hashes, identities and dispatch
headroom before launching. Keep native starts, settings, caps on resources,
and acceptance criteria unchanged. One supervised attempt, then replay
both saved points. The original 89 Arizona tests passed before changes.

**Preflight.** The frozen [PV input](SOLAR_INPUTS.json) reproduced
byte for byte (SHA-256
`7be8f95ab0f995feab31abc0895ce47b9779d8b88123f005d7f9d9c6a8e235a9`).
Independent review checked both cached source hashes, 23 locations,
all 27 × 168 PV caps and clocks. Nine keyed units, one project-level
match and 17 proxies (1,602 MW). Estimated availability including
unchanged Solana: 138,272.43 vs 114,895.88 MWh. Peak solar falls from
2,172.86 to 2,049.89 MW. At peak load, Friday 17:00 MST, solar rises
from 719.75 to 1,125.04 MW. Ignoring losses and network and storage
constraints, nonbattery supply leaves 15 hours requiring at least
5,822 MWh discharge vs 19 hours and 7,476 MWh before. Minimum margin
including 866 MW batteries is 168.65 MW; this does not prove feasibility.

Week008 replay passed at $22,132,779.14. Both county array digests
match. Thirteen more zero PV bounds replace two inequalities with one
equality each (3,194,123 native rows, still 2,251,884 variables).
96 Arizona tests, Ruff, and the solve-free compile passed. Verified
checkout import, lock versions (CVXPY 1.9.4, SparseDiffPy 0.10.0,
cyipopt 1.7.0, IPOPT 3.14.19), positive RSS and reaped a disposable
child, no thermal warning. Reuse the Week008 interpreter, 900 s native,
1,050 s worker, 20 GiB, tol and constr_viol_tol both 1e−7.

## 2026-12-14 | Week009 result: accepted

Both saved points passed `--week-solar verify` with identical native
starts and solver options. The additional solar mainly displaced gas
generation (19,713.42 MWh across gas and gas turbines) and coal
(3,287.37 MWh). Biomass and unspecified generation together fell
272.05 MWh. The balance closes: 23,376.55 MWh more solar minus
23,272.83 MWh less nonbattery, nonsolar supply and 0.14 MWh more
net storage consumption accounts for the 103.58 MWh increase in losses.

| July 15–21, 2024 | Week008: Phoenix proxy | Week009: site PV |
|---|---:|---:|
| Fixed county demand (MWh) | 1,141,252.96 | 1,141,252.96 |
| Total cost ($) | 22,132,779.14 | 21,375,998.21 |
| Solar dispatched, including Solana (MWh) | 114,895.88 | 138,272.43 |
| Solar curtailed (MWh) | <0.001 | <0.001 |
| Branch losses (MWh) | 5,585.03 | 5,688.61 |
| Peak branch loading (%) | 96.14 | 92.08 |
| Branch-hours at or above 90% loading | 18 | 9 |
| Peak interface flow (MW) | 827.61 | 827.61 |
| Battery charge (MWh) | 20,111.86 | 20,111.49 |
| Battery discharge (MWh) | 18,145.83 | 18,145.32 |
| Maximum hourly battery discharge (MW) | 811.82 | 857.48 |

The two local AC solutions differ in cost by $756,780.93 (3.42% lower).
This includes both changed weather and the modeled conversion of sunlight
to AC power. The 17 bus proxies account for 79% of incremental solar;
see [equipment and weather assumptions](data_sources/LAB_NOTES.md#2026-12-14--site-specific-pv-for-july-1521-2024-week009).
These results describe the GridSFM scenario, not expected utility savings.

**Storage timing.** Sum the gross charge/discharge arrays by local
hour across the seven days. Intervals include the start, exclude the end.

| Weekly MWh by local window (MST) | Week008 | Week009 |
|---|---:|---:|
| Charging 00–06 | 3,567.46 | 135.33 |
| Charging 07–10 | 7,089.89 | 14,238.49 |
| Discharging 18–22 | 14,145.25 | 16,258.64 |

The fleet still filled to 2,729 MWh each day and emptied by midnight
under weekly free cyclic closure. The largest change in total stored
energy was at 07:00 Thursday (1,329.35 → 227.14 MWh). At peak demand
on Friday 17:00–18:00, actual solar rose 719.75 → 1,125.04 MW while
battery discharge fell 472.78 → 203.66 MW. By 19:00 the fleet had
346.68 MWh more stored energy than in week008. The most heavily loaded
line was still #448, now at 10:00 Monday instead of noon. Some lines
saw much more use: #566 rose from 23.56% to 82.16% Thursday at 08:00.

**Verification.** One attempt, 20:22:06–20:28:02 UTC. IPOPT native
optimal exit after 62 iterations, 342.08 s native, 348.46 s solve,
355.71 s whole worker, 7.68 GiB peak over 684 RSS samples. Clean exit
and reaped child. Unscaled constraint violation 4.77e−8, independent
balance errors at most 2.08e−9 MW and 1.60e−8 MVAr. Split discrepancy
3.00e−9 MW, energy closure error 1.37e−12 MWh. Zero thermal, voltage,
interface and terminal energy excess; reconstructed cost matches.

Archive: `results/week009/short/`. Request SHA-256:
`84e8f47ec190ec0ff1efe4764cb199789b1be2a52a66c9e83ca5f138e1fce4f5`;
point: `cf87e7b81e35c030b37949f42d1eca61e6cce48db0634a05d87d4babe28a01b6`;
result: `e97389e3c9274427ddcb3f3314b1d740d78732a22c890a3a6127789185cd0a9a`.

## 2026-12-14 | Week009 interpretation: the repeated solar ratings

The [generator notebook](generator_sources/LAB_NOTES.md#2026-12-14--where-did-the-sixteen-100-mw-solar-ratings-come-from)
records the source investigation, OSM IDs, independent equipment checks
and saved-dispatch calculation. No new solves or model changes.

The original GridSFM snapshots assign sixteen solar rows 100 MW each
(1,600 of 2,221.1 MW). All lack EIA unit matches. For all sixteen we
found nearby OSM plant features tagged with electrical output `yes`
rather than a numerical rating. The two other unmatched solar rows
preserve numeric OSM ratings of 10 and 2 MW. A default for missing
ratings is the likely explanation; the upstream parser was not available
to verify the exact rule. The named ASU north array (#22) has a
[500 kW AC inverter](https://cfo.asu.edu/solar-tracker-1), not 100 MW.

The sixteen supplied **101,149 of 138,272 MWh** of Week009 solar and
**79% of the solar energy increase** from Week008. The two groups of
three at buses 505 and 822 correspond plausibly to multiple mapped
arrays on two campuses. They alone account for 27.5% of Week009 solar.
The sixteen also absorbed up to 133 MVAr at night.

The comparison still measures the effect of changing the PV profiles
on a fixed benchmark fleet. It cannot support estimates of Arizona
solar production or savings without reconciling actual 2024 capacity,
site aggregation, load netting and reactive limits.

## 2026-12-14 | Reconstructed solar fleet, no new solve

The [plant-to-bus crosswalk](generator_sources/SOLAR_PLANTS_2024.csv)
and [unit inventory](generator_sources/SOLAR_UNITS_2024.csv) are a
separate reconstruction. See [methods, source evidence and reproduction](generator_sources/LAB_NOTES.md#2026-12-14--reconstructing-the-2024-solar-inventory).
Filter on `july_units > 0` for the July 15–21 study.

- EIA-860: 106 July plants, 144 units, 4,657.2 MW nameplate. Only
  ten solar units match GridSFM by ID. Seven more units at those plants
  and 127 units at 96 other plants have no keyed solar counterpart.
- Four independently documented project ratings reduce the proposed
  total to 4,305.5 MW, including 280 MW solar thermal. Preserve both
  columns. This is statewide equipment, not local deliverable power.
- 104 plants (4,258.1 MW) have candidate assignments to 74 buses.
  Of these, 27 plants (3,055.5 MW) have a station path or keyed site;
  77 rely on proximity, with voltage where available. Do not attach
  Bagdad or OE_AZ1 to remote buses without better evidence.
- Next decision is the supply boundary: the CISO sites account for
  1,272.5 MW on the proposed basis, and two sites report exclusively
  on-site use. Our county-weighted demand is not a statewide gross
  demand inventory. Keep hourly inputs and the original runs unchanged
  until exports, on-site use and shared plant limits are addressed.

Both tables reproduced byte-for-byte. Six solver-free tests passed.
No change to production code, AC inputs or archived results.

## 2026-12-14 | Solar customers and the demand boundary

[Plant evidence, interchange checks and accounting proposal](generator_sources/LAB_NOTES.md#2026-12-14--which-solar-serves-the-modeled-load)

The July reconstruction covers Arizona equipment. Week009 serves
AZPS plus 11.11% of PACE (1,141,253 MWh), with county shapes and no
external interchange. SRP alone reports another 1,009,376 MWh of
demand. Replacing the 28 solar rows with all 4,305.5 MW would give this
smaller load access to resources serving other customers.

- Seven plants (1,051.5 MW) have California purchaser or project links,
  including AZPS-coded Arlington Valley Solar II. For four of the seven,
  California utilities' annual purchases agree with plant generation
  within 0.3% in aggregate. Two other CISO sites (350 MW) have unresolved energy
  destinations. The two sides of three CISO interchange pairs disagree
  even on net direction for the pooled 11:00–16:00 MST hours.
- ASU Tempe and Mesa Carport (6.7 MW) report exclusive on-site use.
  Another 69.1 MW needs meter checks. Keep embedded production implicit
  in net demand unless we also reconstruct gross host load.
- Setting those groups and 47.4 MW without credible buses aside leaves
  2,780.8 MW, only 1,018.8 MW AZPS-coded. This is a possible benchmark
  sensitivity, not an estimate of supply available to AZPS.

Next: reconcile an hourly territory balance including non-solar supply,
storage and imports. To study California-bound flows we need both the
injections and the delivery schedules at the boundary. No new solve,
input change or adoption of an exclusion rule.

## 2026-12-14 | Can we reconstruct statewide demand?

[County, sales and interchange calculations](data_sources/LAB_NOTES.md#2026-12-14--reconstructing-demand-for-an-arizona-boundary)
· [Generator reconciliation and supply checks](generator_sources/LAB_NOTES.md#2026-12-14--conventional-generation-for-a-state-boundary)

**We can distribute statewide hourly loads over the existing 730 buses.
We cannot yet claim a historical hourly state balance.** The present
model serves part of a different population. Keep Week009 as its own
benchmark and construct a separate geographic case.

| July 15–21, 2024 | Week GWh | Peak MW |
|---|---:|---:|
| Week009, AZPS plus 11.11% of PACE | 1,141 | 8,839 |
| Sum of original county estimates | 1,937 | 17,953 |
| AZPS + SRP + TEPC, comparison only | 2,389 | 18,768 |
| July AZ retail sales distributed by the three-area hourly shape | 2,479 | 19,473 |
| Same 2,479 GWh using the raw county shape | 2,479 | 22,982 |

The two equal-energy cases differ by 3.5 GW at peak. Start with sector
calibration, especially commercial load. The 2018 county source already
falls 12.64 TWh below statewide commercial sales. Industrial and
agricultural demand is present but flat. The weather/calendar update
does not capture stock growth. County names alone also do not locate
feeders; check the largest reassignments and single-bus La Paz.

The three BAs' reported totals give 22.6 GWh net imports. Removing
internal pairs gives 8.2 GWh net exports on their own external reports
because the internal reports do not cancel. Neither is state trade.
Arlington Valley and Harquahala appear as imports to SRP from separate
BAs although both plants are in Arizona. Conversely, Four Corners
units in New Mexico appear under AZPS.

**Proposed order before any solve:**

1. Work on a full July clock first, then extract the week. Establish
   whether we want state-border flows or a particular utility's load
   and resources. For the state case anchor retail energy by sector;
   use county estimates for relative geography and timing. Check night
   load, peak timing and county shares against independent utility
   totals. Account once for host generation, direct use and distribution
   losses between customer meters and substations. Leave AC transmission
   losses to the network.
2. Restore complete generating blocks at known sites before adding new
   sites. Exact GridSFM unit keys cover only 31.2% of the selected
   statewide conventional summer MW; another 12.84 GW is at those
   same plants. Replace the 11 partial combined-cycle rows first,
   reconcile nuclear and hydro, and map wind, PV and storage with
   common plant limits. The current supply ceiling misses 109 of 168
   raw county hours even ignoring losses and battery energy limits.
3. Request the physical boundary bus list, hourly metered interchange
   with direction and time convention, pseudo-tie adjustments and
   utility load by substation or service area. Use interchange by
   physical crossing for the state case; track contracts separately.
   The existing internal interface is not that boundary. Verify
   generation + discharge + imports − charging − exports against
   substation withdrawals and loss estimates at the same meter
   boundary, with a separate residual. Without those records, use
   explicitly labeled exchange scenarios, not invented history.

The calculations used saved inputs and public records only. The two
trial allocations were checked in memory. No new load fits, model
changes, power flows or optimization runs.

## 2026-12-14 — Independent Arizona network and geography

First checkpoint of [the plan](ARIZONA_MODEL_PLAN.md). See the
[network review and rebuild instructions](reconstruction/README.md).
This work is separate from the snapshot replay and weeks 001–009.

**What survived removing the operating case?** The two raw snapshots,
projected independently, give byte-identical equipment files (SHA-256
`b5f5e2ef835cc04ba24278403b89f9a4382ec9825745f879f1507d9dff9ebf35`).
One connected network, 730 buses, 1,356 branches. Keeping only station
transformers for grouping gives 604 provisional sites. Every county
contains at least one bus, but the only La Paz bus is 500 kV. We cannot
assume it serves county customers. No demand or generation placed.

**Review before adopting parameters.** The old voltage ceilings encode
the old generator locations. All 667 shunts came from the DC preparation;
the absolute difference between their two settings totals 1,527 MVAr
at nominal voltage. Kept both settings and the internal interface out
of the extract, with their own review file. Preserved line charging.
The [40 internal circuit questions](reconstruction/CIRCUITS.csv)
include 37 positive-length transformers and three lines with 69 kV
terminals but 230 kV keys. In 28 cases the station groups already
contain possible terminals at the indicated voltage at both ends.
These are leads for checking diagrams, not corrections.

**The state boundary matters.** Compared the same 16:00 release for
five neighbors, Desert Southwest and Western. All 730 buses match
both regions by incident circuit keys. Both regions double every
shared rating and change the series and charging parameters. Use
the regional connectivity as evidence; don't splice in regional limits.
Of [40 Western crossings](reconstruction/BORDER.md), 28 match existing
buses, three connect through extra Arizona equipment, and nine reach
seven separate groups of 13 buses total after removing external paths.
Those customers and plants, if present, need explicit boundary accounting.
No international connection can be inferred from these US-only extracts.

**Checks.** Rebuilt independently of the old device tables and assignments.
Both review CSVs for geography and crossings and the rendered map
reproduced exactly. A read-only check caught that a missing parallel
line need not change the bus list; the plotting script now also verifies
the network hash. Fourteen reconstruction tests and five existing
morning/shunt tests passed. No new fit, power flow, OPF or production
change. No utility contact.

**Next decision.** Review the network and source assumptions before the
July demand, fleet and tie inventory. I would retain the state IDs as
the common key, track the omitted regions separately and request the
station and circuit crosswalk first. Later library needs to reassess:
explicit branch-angle and signed path constraints, and how to specify
an angle reference independently of the source's generator roles.

## 2026-12-14 — July 2024 customers, equipment and exchanges

Second [independent reconstruction checkpoint](reconstruction/README.md).
I used the geographic state, not the original operating case or a sum
of utility territories. All July hours have both UTC boundaries and
a fixed UTC−7 start. The 168-hour subset checks the earlier evidence;
no new weekly input or operating scenario was adopted.

**Inventory.** [EIA-860 and 923](reconstruction/FLEET.md) reconcile
552 unique component keys, 382 pre-July OP, 20 unresolved and 150
excluded. Annual status alone misses at least 84,432 MWh of July
standby output. Babbitt Ranch and Superstition started during July.
The 21 combined-cycle blocks include both 437 MW summer Red Hawk
blocks; 10 single-shaft units stay separate. Statewide July generation
closes to rounding only after including 34,075.505 MWh of PV reported
at 99999. That amount has no plant coordinates. This corrects the
earlier suggestion that named plants alone supplied the state PV total.

**Storage.** [28 batteries at 27 plants](reconstruction/STORAGE.md)
total 1,772 MW charge, 1,774 MW discharge and 6,537.2 nameplate MWh.
24 plant groups warrant PV-sharing review. Candidate proximity and
direct-support records cannot establish inverter or export limits.
Future CVXOPF needs: directional power bounds, free cyclic endpoints
and shared P/Q equipment constraints. No device code changed.

**Locations.** [Station review](reconstruction/STATIONS.md) joins only
after constructing the complete census. All 169 operating or uncertain
plant codes lie in Arizona; 48 sites cover 72.9% of pre-July nameplate
MW within 1 km of an exact-voltage bus. Another 74 need review below
69 kV. Check Hoover and Headgate Rock with the [Western geometry](reconstruction/BORDER.md)
rather than using state-only candidates 92 and 28 km away. The Nevada
Hoover point also plots in Arizona. Do not count the dam twice.
Of 14 legacy generator-based solar mappings, nine match the closest
voltage-compatible candidate; four match neither of the two candidates.
The earlier table was used only for this comparison.

**Customers.** [Demand evidence](reconstruction/DEMAND.md) accounts
for 11,006.180 GWh of July sales without assigning them to buses. The
2018 commercial gap persists even excluding adjustments. Two industrial
accounts at Morenci Water and Electric alone exceed the modeled
Greenlee industrial and agricultural total by 192.8 GWh in July 2018.
Don't add large loads wholesale to county profiles. Determine what is
already represented first. All 22 customer-sited facility sales records
overlap operating PV sites; the annual sales already include these
738,806 MWh. No blanket subtraction of small-scale PV.

**Boundary.** [Exchange audit](reconstruction/EXCHANGE.md) found
simultaneous opposing external reports every hour. For AZPS, SRP and
TEPC, the July sum of total interchange is −215,513 MWh versus −62,333
MWh on external pairs, positive outward. The difference comprises
−153,547 MWh on internal pairs and +367 MWh total-minus-pairs within
SRP's July 29 reports. No physical state schedule inferred.

**Disposition.** All 32 reconstruction tests passed. Fleet, storage,
demand, interchange and station rebuilds matched their retained
evidence. Keep all July utility station measurements reserved as in
the validation design. Before fitting, confirm the county producer's
commercial stock, end uses, timestamps, point loads and PV accounting;
seek feeder, collector and border metering records from the utility.
No external outreach, fit, hourly plant simulation, power flow or OPF.

## 2026-12-15 — Commercial coverage and Greenlee's industrial load

**Question.** Are the discrepancies in the source data or in how we
used them? [Analysis, source links and five questions about the data](reconstruction/SECTOR_CHECKS.md).

**Commercial.** Applied the county floor-area calculation to 6,014
ComStock annual building records. Both total electricity and the sum
of eleven end uses reproduce every county's archived annual commercial
energy within 1 MWh. The archive represents 17.05 TWh against 29.68 TWh
of 2018 commercial sales. The gap persists in every complete local month.
Check customer and building coverage before scaling. Restoring apartment
area would count space already represented in the residential model.

**Mining.** Greenlee's mining allocation reflects establishment count,
not mine size. Even in the source year (2014), the entire county's
industrial inventory including agriculture is 301 GWh versus 2,179 GWh
of industrial retail sales at Morenci Water & Electric alone. Ask how
to replace the proxy before assigning a large customer to a station.

**Agriculture.** All 168 Arizona county/NAICS agricultural records match
both the end-use subtotals and the detail rows separately. The industry
series already includes one copy. Adding the separate agriculture series
adds two more (2.221 TWh across the archived year). This affects the
training input; its effect on any forecast is unmeasured. Counting it
once would reduce Greenlee's July comparison from 27.403 to 25.577 GWh,
further below the utility's 220.230 GWh.

**Disposition.** The offline source check and five demand tests passed.
Retain the original inputs and prior weekly results. Resolve sector
definitions and large-customer overlap before fitting. No outreach,
adjusted demand profiles, fits or solves.

## 2026-12-15 — Separating major industrial loads from county estimates

**Correction to the preceding entry.** MW&E lists Greenlee, but its
filing identifies both Morenci (Greenlee) and Safford (Graham). Their
combined electricity agrees with industrial sales within reporting
precision in 2018 and 2024. Use July 2024's 224.153 GWh as a provisional
pair check. A split by annual shares would place about 48 of the 301 MW
in Graham; the July split and hourly meters remain unknown.

**Evidence.** [Industrial study and sources](reconstruction/INDUSTRIAL.md)
and [registry screen](reconstruction/MINE_SCREEN.csv). Six mine and
processing operations reported 4.822 TWh in 2024, equivalent to 549 MW.
Hackberry has a plausible 69 kV path to Safford. APS describes a 115 kV
radial from Willow Lake to Bagdad that the backbone does not represent.
Nearest-bus assignment would miss this distinction.

**Demand accounting.** Four Freeport mines alone exceeded the entire
statewide copper/nickel proxy in the 2018 series. Greenlee and Mohave
are coded 212234 but have subsector 42. The sector total includes them.
Check for downstream adjustments before replacing that category with
sites plus unresolved demand. [Mining follow-up](reconstruction/SECTOR_CHECKS.md#mining-follow-up).
Existing fixed P/Q load channels suffice; no core changes indicated.

**Checks.** Cached the two public MSHA archives; the offline script
reproduced the 22-row screen byte for byte. Nine geography and demand
tests passed; Ruff clean. No external messages, bus assignments, fits,
network changes or solves.

## 2026-12-15 — Designing a first utility comparison

**Proposed comparison:** choose one local planning question and compare
the county estimates with utility measurements for the same customers
and time intervals. See [validation data](reconstruction/README.md#validation-data).

**Who covers the comparison?** Sum the specified utility IDs in
[DEMAND_SALES.csv](reconstruction/DEMAND_SALES.csv) for period 2024-07,
divide by the matching statewide sector sum over **all 23 rows** including
customer-sited sales and the adjustment. Reconciled to the
[EIA totals](reconstruction/DEMAND.json). Shares of **retail MWh**,
not peak demand, area, or coverage of physical power flows:

| Cumulative providers | Total GWh | All | Residential | Commercial | Industrial |
|---|---:|---:|---:|---:|---:|
| APS (803) + SRP (16572) | 8,356.93 | 75.9% | 78.1% | 82.7% | 45.8% |
| Add TEP (24211) | 9,430.40 | 85.7% | 87.6% | 88.6% | 68.3% |
| Add MW&E (12919) | 9,658.82 | 87.8% | 87.7% | 88.6% | 85.5% |

The three largest providers also account for 88.8% of 2018 commercial
sales. MW&E adds 17.2 percentage points to July industrial coverage;
check the [two mining operations](reconstruction/INDUSTRIAL.md) separately.

**Existing routes and useful data.**

- The [Arizona Energy Promise report](https://resilient.az.gov/sites/default/files/2026-04/arizona-energy-promise-taskforce-report.pdf)
  names the Office of Resiliency and all three utilities in the Large
  Load group. See acknowledgments, “Current Large Load Forecasting
  Approaches” and GT4–5. APS treats large high-load-factor customers
  above 5 MW individually; TEP and UniSource use individual mining and
  industrial histories. Ask which team can check the treatment of
  actual versus future load. The GIS recommendation is not evidence
  of an available database. For regional connections, [TEP chaired
  the utility transmission group in July 2026](https://azcc.gov/Rachel-Walden/news/2026/07/20/vice-chair-walden-oversees-fourteenth-biennial-transmission-workshop).
- **SRP pilot.** [January 2025 price-process response, p. 20](https://www.srpnet.com/v3/assets/bltefc1fc708dcc94e7/blt1476fa912d9dfe8b/20250118_PriceProcess_Responses.pdf#page=20):
  SRP aggregated 15-minute residential data by rate, date and solar
  status with deliveries, exports and self-generation separate. Ask
  whether the same query could cover calendar July 2024, aggregated to
  hourly energy by approved service area, and whether analogous
  commercial data exist. No assumption that the original query covers
  this period or geography. Use a separate held-out station P/Q trace
  or utility-side evaluation. Compare only like meter boundaries.
- **Maricopa County Air Quality Department.** [2020 inventory, Electricity
  and Table 5](https://hsd.maricopa.gov/DocumentCenter/View/62545/GHG_Inventory_Report_Draft_v9-PDF#page=13)
  used APS and SRP data. The [2023 inventory](https://storymaps.arcgis.com/stories/e1873668cea742cc967fed4071e8438d)
  (“Electricity” and discussion of Table 14) adds Mesa, notes a
  confidential omission and reports 49.325 TWh in 2020 and 53.185 TWh
  in 2023. Ask the [inventory team](https://mcid.maricopa.gov/5593/Greenhouse-Gas-Emissions-Inventory)
  for the **underlying electricity** by municipality and customer class,
  coverage changes, and any comparable 2018 and 2024 tables. The public
  emissions tables include other terms. Neither the change between
  inventories nor either year's total measures 2018 model error.
  Preserve suppression; don't infer confidential values by subtraction.
- **Large users.** See the [Mesa commissioning example](reconstruction/INDUSTRIAL.md).
  Classify actual consumption separately from announced demand. Do not
  add these customers on top of class totals. Ask whether partners can
  check monthly energy and demand at the system peak for groups of
  facilities, especially if the study will address new large loads.

Five demand tests passed. No outreach, load fitting or numerical solves.
