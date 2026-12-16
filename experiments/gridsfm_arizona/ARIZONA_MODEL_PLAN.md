# Building an independent Arizona power system model

2026-12-14 · Demand design revised 2026-12-15 · Plan only

We want to study how Arizona's transmission network connects its loads,
power plants and storage, and how those connections affect operation over
time. Use GridSFM for the **geographic and electrical network**. Build the
demand, supply, economics and external exchanges from their own sources.
The original [snapshot replay](README.md) and [weekly studies](WEEK_RESULTS.md)
remain separate experiments. Matching their dispatch, costs or load totals
is not an objective.

Start with the geographic state of Arizona in **July 2024**, then extract
July 15–21 for a first weekly study. The first deliverable is a documented
network and an accounting of what connects to it. No fitting, calibration
solve, power flow, OPF or change to CVXOPF is authorized by this plan.

## 1. Extract the network without the operating case

Start from the [pinned 16:00 file](inputs.py). Preserve external bus and
circuit IDs, coordinates, nominal voltages, connectivity, parallel lines
and transformer orientation. The starting inventory is 730 buses and
1,356 branches on a 100 MVA base. Produce a map of substations, voltage
levels, major corridors, disconnected components and possible border
connections **before** placing demand or generation.

- Audit impedance and charging units, taps, phase shifts, circuit status,
  voltage ranges, thermal ratings at both ends and angle limits. Distinguish
  documented equipment from inferred parameters and adjustments made to
  obtain a feasible synthetic case. Record the basis for each retained
  limit. Compare the [04:00 and 16:00 snapshots](snapshots.py) to detect
  operating-point-dependent settings; agreement alone is not validation.
- Separate fixed shunt equipment from operating settings and line charging.
  In the [raw snapshots](morning/LAB_NOTES.md), all 667 shunt susceptances
  change between 04:00 and 16:00, by 1,527 MVAr in absolute changes at
  1 p.u. The prepared morning comparison held afternoon settings fixed.
  At the network review, require independent evidence for each shunt
  treated as fixed. Where evidence is missing, document the assumed
  compensation or alternative settings for review rather than copying
  or deleting the whole table. Keep the six [inferred reactors](shunts.py)
  in the replay only. Reassess voltage control and reference buses for
  the new fleet. A reference angle supplies no energy.
- The eight-branch AZPS–PACW interface is internal. Review whether its
  ±2,100 MW restriction applies to this model. It cannot stand in for
  interstate exchange. Compare neighboring and multistate GridSFM
  extracts for omitted lines, duplicate corridors and altered ratings
  before proposing any network extensions.

Build from an explicit list of network fields. The existing [adapter](adapter.py)
also imports loads, generator limits and bids. Do not use it unchanged.
Exclude the original device tables, inferred service shares, bus demand
weights, power factors, commitment, dispatch and warm starts. Rebuild
without those fields **and** without the selection tables, crosswalks or
cached assignments derived from them. Verify that removing or scrambling
either source of old device information leaves the new inventory,
locations and model input hashes unchanged. Compare with the old case
only after the independent assignments are complete.

## 2. Establish the boundary and the common clock

Locate equipment by its physical connection and load by the customer
served. Record ownership, balancing authority, contracts and metering
separately. A utility service-area study can later use the same physical
assets with a different accounting boundary.

Use 744 one-hour intervals starting July 1 at 00:00 Arizona standard
time (fixed UTC−7). Store both UTC endpoints. The first observation is
weather beginning 07Z and EIA-930 ending 08Z. Confirm source-specific
time conventions, including any local daylight saving observations.
Extract 168 hours starting July 15 at 07Z only after reconciling July.
Retain monthly, annual and hourly observations at their native resolution.

For every source record, retain the version, units, effective dates,
stable identifier, conversion and evidence for the chosen location.
Distinguish observations, estimates and scenario assumptions. Record
unresolved assignments with their MW, MWh or MVAr exposure; missing
values are not zeros. Prepare an early utility data request: station
and circuit crosswalks, hourly substation P/Q, service areas, plant
connection limits, boundary meters, outages and operating conventions.
Identify which records may be shared and which must stay private.

## 3. Build demand independently, from customers to substations

The [county investigation](data_sources/LAB_NOTES.md#2026-12-14--reconstructing-demand-for-an-arizona-boundary)
found that two shapes with the same weekly energy differ by 3.5 GW at
peak. Neither shape is a measured statewide time series. We want to know
how much of the hourly and geographic pattern comes from observations
and how much we inherit from the simulation. Start with monthly energy.
Add July peak power and then hourly observations where available, keeping
the underlying customer profiles the same across comparisons.

### 3.1 Construct the July profiles

Give each distributed **county × sector** and each **explicit industrial
delivery** a separate column in the 744-hour gross demand matrix $X$ (MW).
Retain stable IDs and a crosswalk to reporting classes. For sectors that
depend on weather, use the Eudoxys county inputs and TSGAM with the 2024
weather and calendar for all 15 counties. Document growth since 2018 separately
from weather. The saved week contains only total load. Rebuild sector
profiles for July rather than splitting that total after the fact.

Correct the [2018 source accounting](reconstruction/SECTOR_CHECKS.md)
before training. Count agriculture once. Trace the commercial gap
(17.0 TWh modeled versus 29.7 TWh sold) through building coverage,
customer classes and metering before attributing it to any end use.
Industrial and agricultural inputs were flat; any assumed operating
schedule needs its own basis.

Follow the [industrial inventory](reconstruction/INDUSTRIAL.md) to replace
the statewide copper/nickel proxy (NAICS 212234) with named sites and a
remainder for unidentified operations. Remove overlapping consumption
from the background **before** adding each site. Retain discrepancies
when the old proxy is smaller than documented consumption. For example,
Morenci and Safford/Lone Star are separate loads in Greenlee and Graham,
but Morenci Water & Electric reports **one** July industrial total
(224.153 GWh). Use it once for the pair if the accounts match. Compare
plausible splits at fixed combined energy; annual shares are a starting
assumption, not a measured July split. Vary hourly schedules separately.
For sites with only annual data, seek July production or metering records
before assigning monthly energy.

### 3.2 Adapt REGROW to the observations

Use the centered affine model in REGROW's *Reconciling simulated loads
with hourly balancing authority power and monthly state energy* (§§1.1–1.5,
December 2026 draft). For hour $t$ and column $j$, with July mean
$\bar x_j$ and fixed behind-the-meter generation $D_{tj}$ in MW,

$$
L_{tj}=v_j+s_j(X_{tj}-\bar x_j), \qquad N_{tj}=L_{tj}-D_{tj}.
$$

The adjusted mean $v_j$ sets monthly gross energy; $s_j$ scales hourly
deviations. Require $L_{tj}\geq 0$ and $s_j\geq 0$; fix $s_j=1$ for flat
inputs. Allow net exports. Penalize changes to the original profiles and
regularize changes in means and scales separately. Document any fixed
deliveries, bounds on adjustments and observation weights before fitting.

**Check all-zero profiles before fitting.** Fix confirmed zero consumption
at zero and exclude those columns from the adjustable loads. Retain any
associated generation in the net balance. The relative mean penalty
divides by $\bar x_j$, so it requires a positive input mean. A zero in
the archive need not mean zero demand: [transportation](reconstruction/DEMAND.md)
has a flat zero profile in 2018 but positive July 2024 sales. For missing
or new loads, obtain an independently supported profile or seek approval
for an explicit shape assumption and alternative regularization. Until
then, report the unresolved energy rather than fitting a constant offset.

**Match each meter first.** Use separate, fixed mappings from the columns
to utility-sector sales, coincident peak territories and hourly reporters.
Derive fractions from service and customer records, separately from the
physical bus allocation. Check coverage, clocks, losses and gross versus
net definitions for each observation. Model distributed PV from local
irradiance and capacity with pvlib. Subtract it once. Keep net-only
measurements out of the gross input matrix unless gross use can be
reconstructed; compare them directly with predicted net demand.
Apply customer grouping, export credits and billing intervals before
pooling. One customer's exports may not offset another's purchases.

**Monthly energy (first comparison).** Use eligible July 2024 EIA-861M
utility-by-sector MWh as soft targets. For full-month signed net energy
with the same fixed membership $B_{jg}$ for load and generation, predict

$$
e_g=\Delta\sum_j B_{jg}\left(Tv_j-\sum_t D_{tj}\right),
\qquad T=744,\quad \Delta=1\ \mathrm{h}.
$$

This is the existing REGROW `hourly_reconciliation/reconcile.py`
calculation with utility-sector groups in place of states. For the
energy-only fit, mark all hourly observations `NaN`. Use normalized
squared energy errors for nonzero targets; review zeros separately.
Exclude unresolved statistical adjustments and avoid fitting overlapping
totals twice. Use annual EIA-861 for cross-checks.

The [sales records](reconstruction/DEMAND.md#what-the-meter-sees) are
not automatically net energy. Admit an alternative billing model to the
initial fit only after showing that it reproduces the meter's accounting
and that the full fitting objective and constraints remain convex. For
example, summing positive net withdrawals gives a convex import estimate,
but its squared error against positive sales is generally nonconvex.
Allowing estimated purchases to exceed actual imports just to match the
bill would change the physical accounting. Keep unsupported records as
diagnostics pending separate review of the prediction and normalization.

These net energy totals constrain combinations of means. They cannot
identify hourly scales or distinguish sites with identical memberships.
Report which allocations depend on the starting profiles, penalties or
bounds. A unique fit does not mean the observations determined each
customer's load.

**Monthly peak (where available).** Seek the maximum hourly average MW
of a defined group in July and its timestamp. Form the coincident group
profile $p_g$ by summing at each hour **before** taking the maximum.
Do not add individual maxima or substitute annual or seasonal peaks.

- With a verified peak $P_g$ at hour $t^\star$, require
  $p_g(t^\star)=P_g$ and $p_g(t)\leq P_g$ throughout July. Allow documented
  measurement uncertainty through tolerances or penalized deviations.
- With magnitude alone, use the ceiling and optionally reward power in
  hours of high **original** group demand using fixed weights, as in
  REGROW's WECC study (`experiments/august_2020_multigroup`). Report the
  attained maximum, hour and shortfall. The ceiling need not bind;
  requiring exact equality at an unknown hour is generally nonconvex.

Both aggregate peak treatments extend the hourly implementation. Its
`peak` option caps each column's amplification, not the group's peak.
Skip this step for groups without a comparable, independently sourced
July peak. Monthly energy alone is sufficient to start.

**Hourly power (where available).** Add the normalized hourly error term
for independently metered groups with compatible coverage. Average the
relative squared errors across reporters, using observed hours only.
Keep the [three-area EIA-930 series](reconstruction/EXCHANGE.md) as a
diagnostic, not an Arizona demand target. Do not count a peak extracted
from the same readings as independent evidence.

### 3.3 Allocate to substations and validate

Start with utility feeder or substation service maps. Where unavailable,
associate census blocks, buildings and large customers with plausible
distribution-serving substations using service territory, voltage,
transformers and geography. Weight by sector (e.g., residential units,
commercial floor area, industrial facilities). A nearby transmission bus
need not serve local load. Review La Paz and Santa Cruz first: the
existing county map has one and two buses respectively. Permit service
across county lines. Include losses only up to the modeled substation;
the AC network accounts for transmission losses.

Form substation withdrawals separately for active and reactive power.
Start with gross customer P and Q, subtract embedded generation P and Q
and customer compensation injections, then add distribution losses.
Keep customer compensation separate from transmission shunts. Apply
sector power factors to **gross consumption**. For example, a 1 MW load
at 0.95 lagging power factor with 1 MW of unity-power-factor PV still
draws 0.329 MVAr at the meter. Where only net active power is observed,
use measured Q or an independently justified reactive demand estimate.

Deliver hourly MW and MVAr by county, sector and explicit site, with
source-to-bus weights and bus withdrawals. Roll sites into county totals
once. Check that weights sum to one per allocated source and that mapped
plus unresolved amounts conserve both P and Q each hour. Compare plausible
alternate assignments for the largest uncertain loads.

**Before requesting fit approval**, record the role of each observation:
input, fitting target, diagnostic or holdout. Freeze the mappings,
preprocessing, weights, bounds, exclusions and evaluation criteria.
Use calibration data alone to train TSGAM and select adjustments.
Follow the [validation design](reconstruction/DEMAND.md#validation-design-for-review-before-a-fit):

- Reserve **all July 2024 utility substation P/Q readings** and anything
  derived from them, including peaks, for validation. Select stations,
  feeder mappings, metering ends, signs and loss conventions from
  independent records before inspecting the readings. Q also tests the
  power-factor and compensation assumptions outside the active-power fit.
- If separate hourly group data are available, withhold contiguous blocks
  across reporters. Mask them before fitting and exclude peaks or other
  features derived from the withheld readings.
- Check what **all** calibration observations reveal about each holdout,
  even when the sources are independent. A published peak and timestamp
  for the same group can supply a withheld hour's value; a peak ceiling
  alone bounds every hour. Report accuracy conditional on overlapping
  totals, peaks and other constraints. Exclude values used directly as
  targets or determined algebraically by calibration data from independent
  error metrics across all comparisons. Report them separately.
- Compare the original simulation and each supported fit on the same
  holdouts. Report coverage, signed bias and mean absolute error by
  station (MW and MVAr), overnight error (00–05 MST starts), one-hour
  ramps, energy, peak magnitude and timing. Use unflagged measurements,
  consecutive pairs for ramps and complete periods for peaks and energy.
  Report fitting residuals, changes to each profile and active bounds
  separately. If station data are unavailable, report spatial validation
  as pending; agreement with aggregate targets cannot establish placement.

## 4. Build a dated inventory of devices

Enumerate the complete July population from [EIA-860](https://www.eia.gov/electricity/data/eia860/)
plant, generator, ownership and storage records before selecting sites
or forming blocks. Join by plant code and generator ID. Check operating,
retirement and outage dates against monthly records and project evidence.
Flag within-month ambiguity. Give every component exactly one documented
disposition: modeled individually, included in a named aggregate, excluded
with a reason, or unresolved. Reconcile counts and MW to the source. Use
[EIA-923](https://www.eia.gov/electricity/data/eia923/) for energy, fuels
and costs; generator and plant totals overlap. Preserve the original
equipment IDs underneath every aggregate.

Prefer documented points of interconnection, then supported station or
collector paths, then voltage-compatible spatial candidates. Keep
alternatives, distances, confidence and evidence. Review high-impact
proxies on a map. After assignment, compare with the [old solar crosswalk](generator_sources/SOLAR_PLANTS_2024.csv),
especially the 14 July sites (848 MW) previously placed using existing
generator rows. A missing connection requires evidence for an equivalent
or an explicit unresolved entry.

- **Thermal and nuclear.** Reconstruct every operating block at every
  site from component records. Use the [old eleven blocks](generator_sources/BLOCKS.json)
  only as a cross-check: their [selection](generator_sources/extract_blocks.py)
  began with GridSFM generators. At Red Hawk (55455), verify that both
  CC1 and CC2 (437 MW summer each) are accounted for; the old table
  contains only CC1. Estimate seasonal net MW,
  availability, minimum output when online, ramps, reactive capability
  and fuel plus variable operating costs from equipment and operating
  records. Distinguish average heat rate from a marginal cost curve.
  Specify what is fixed online, scheduled externally or continuously
  dispatchable. Avoid imposing every peaker's online minimum all week.
- **Hydro.** Establish the physical shares of border plants. Use water
  releases, authorized energy budgets or supported schedules. Treat
  pumped hydro separately, including pumping energy and reservoir limits.
- **Utility solar and wind.** Reconcile EIA with USPVDB and USWTDB.
  Use site-specific 2024 weather, pvlib for PV and PySAM Windpower for
  wind. Retain weather sources, missing hours, equipment assumptions,
  DC and AC ratings, inverter clipping and losses. Aggregate only after
  plant modeling. Distinguish available power from dispatched energy.
  Model Solana's solar thermal storage separately. Check host sites
  against the demand accounting.
- **Batteries.** Start from the storage inventory, not the twelve older
  case rows. Establish charge/discharge MW, usable MWh, inverter MVA,
  efficiency in each direction, standing losses and operational dates.
  Where evidence is incomplete, state a technology-based assumption
  and its sensitivity. For a representative week propose lossy storage,
  symmetric $0.01/MWh throughput pricing and a free cyclic endpoint per
  battery. Label these study assumptions. A historical replay would need
  measured or otherwise justified initial and final energies.
- **Shared connections.** Group co-located assets by actual shared
  equipment, not just address. Apply common export, import and apparent
  power limits, charging-source restrictions and supported reactive
  behavior, including at night. Do not grant each asset the full plant
  interconnection independently.

Report reconciled counts and capacities by technology, county, plant
and connection. Compare monthly production and implied utilization
against the [generation audit](generator_sources/LAB_NOTES.md#2026-12-14--conventional-generation-for-a-state-boundary).
Observed generation is not an availability ceiling.

## 5. Represent physical imports, exports and transit

In parallel with the inventory, build a list of border circuits, voltage
levels, metering ends, signs, neighbor connections and limits. Check
for crossings with Mexico. Seek hourly utility tie readings, outage
histories and information on pseudo-ties and dynamic schedules. Use
the [EIA-930 comparison](data_sources/LAB_NOTES.md#which-interchange-is-external)
to investigate discrepancies, not as a state tie schedule. For example:

- Harquahala delivering to SRP is internal to Arizona even though it
  appears as an import to SRP. A delivery from Four Corners in New Mexico
  crosses the state boundary even when it stays within AZPS.
- Include Arizona generation serving California at its physical bus
  and the corresponding export at the boundary. Annual purchase data
  support the customer relationship, not an hourly schedule. Never
  subtract an export from Arizona demand or count it twice in a tie total.

Prefer a neighboring network representation when studying corridor
loading. Where justified, use measured terminal withdrawals/injections
or an external equivalent with explicit P, Q and voltage assumptions.
Keep simultaneous imports and exports at different locations. If only
aggregate data exist, propose distinct exchange scenarios for review
and identify which conclusions depend on them. Do not make an unlimited
slack generator or a residual labeled “imports” balance the case.

For each hour, check the in-state accounting at consistent metering ends:

    net plant output + storage discharge + imports
      = substation withdrawals + storage charge + exports
        + transmission losses + unexplained residual.

Here plant output excludes separately counted storage and embedded
resources. Track direct use and station service exactly once. Label any
estimated losses and report the unexplained difference in the source
records, identifying missing inputs. This difference is not slack in
the AC model. A future AC solve must use modeled transmission losses
and independently meet numerical nodal P and Q balance tolerances.
Reconcile the annual totals
separately against Arizona's [EIA Table 10](https://www.eia.gov/electricity/state/arizona/).
Monthly energy and annual net trade do not determine hourly tie flows.

## 6. Review the assembled model before a numerical study

Keep this work experiment-local, separate from the replay. Use CVXOPF's
device interfaces with stable IDs and engineering units. Check that
case fallbacks contribute no duplicate loads or generators. Test the
network equations at assigned states, including both branch terminals,
shunts, transformers and any approved angle or interface constraints.
Record missing library capabilities in [LAB_NOTES.md](LAB_NOTES.md)
for separate decisions rather than modifying production code here.

| Checkpoint | What to review before continuing |
|---|---|
| **First: network and geography** | Independent network extract, station and border map, field provenance, fixed versus assumed compensation, old-device removal test and utility data request. |
| **Demand, fleet and ties** | Complete component accounting independent of old selection tables, July clock, metering and P/Q allocation, commercial discrepancy, common connections and external-flow evidence. Freeze the validation design before approving a fit. |
| **Integrated data** | Rebuild from named sources without old dispatch files. Check keys, dimensions, conservation, time shifts, duplication, hourly power and weekly energy bounds, reactive capability and major transfer bottlenecks. Quantify unresolved items; explain or bound them before adopting a scenario. |
| **Later, separately authorized** | Agree on the question, validation data, acceptance criteria and budget. Start with selected high-demand, high-solar and overnight snapshots before a 24-hour and then 168-hour study. |

Keep the evidence needed for reproduction beside this plan: source list
and acquisition instructions, hashes, assumptions, overrides, maps,
coverage tables and rebuild checks. Keep raw and restricted data in
ignored storage and honor distribution terms. Separate inputs for a
fresh reconstruction from saved results. Record decisions as they are
made, including rejected assignments and their consequences.

The first milestone is a **defensible geographic research model**.
Reserve claims about historical dispatch, utility operations or specific
congestion for comparisons supported by independent observations.
