# One Arizona day: what changes when batteries have to recharge?

2026-12-11 · scientific pilot, July 15, 2024 · [snapshot evidence](LAB_NOTES.md)

The 12 battery-labelled generators in GridSFM produced their full 936 MW in
both independent AC snapshots. They face power limits but neither a charging
decision nor an energy budget. How much does this treatment affect scheduled
generation, operating cost and network loading over one day? Is the answer
sensitive to the unknown duration of three anonymous units?

Compare three **joint 24-hour full AC** problems on the same 730-bus network.
The generator case is separable by hour but uses the same multistep builder.
This is a controlled scenario on a public reconstruction, not a forecast,
utility validation, measure of actual battery revenue or test of global
optimality. The two historical snapshots remain separate checks. No annual
run, rolling controller, unit commitment, alternate solver or parameter sweep.

## Clock and exogenous inputs

Use 24 one-hour intervals [00,01), …, [23,24) in America/Phoenix (UTC−7).
The first starts 2024-07-15 07 UTC, the last ends 2024-07-16 07 UTC.
Preserve the start **and** end of each interval. Pair by physical time.

- Verify the [16h model](inputs.py) and [04h model](snapshots.py) hashes.
  Join by external IDs. Use the published 16h fleet (including #85), 667
  shunts plus the same six [reconstructed reactors](shunts.py) and all 1,356
  branches. Retain both-end MVA limits, raw angle rows, reference, taps,
  bus and generator voltage/Q policies and the ±2,100 MW signed sum of
  eight **from** powers in every hour. No voltage setpoint enforcement.
  Keep all nonbattery generator costs, commitment and P/Q boxes except
  for the hourly solar P ceilings. No ramps, demand shedding or slack.
- Follow the [two inferred load groups](data_sources/LAB_NOTES.md).
  Require 668 and 62 source loads matching the two P and Q ratios; verify
  04h/16h group totals and unchanged identities. Use [EIA-930 demand](https://www.eia.gov/electricity/930-content/about.html)
  (D, hourly, AZPS and PACE) at each **UTC hour ending**, 08 through
  next-day 07. Group MW = AZPS and 0.1111 × PACE, respectively. Multiply
  each load's 16h P and Q by group MW / that group's 16h source MW.
  Verify both source snapshots separately using their respective local
  clocks (AZPS HE11/23, PACE HE10/22 UTC). For the synchronized day require
  158,042.7986 MWh; HE04 and HE16 in Arizona give 5,135.0449 and
  7,830.0141 MW. Do not subtract distributed PV from these net loads.
- Use [NASA POWER](https://power.larc.nasa.gov/docs/faqs/other/) Phoenix
  (33.4484, −112.0740), community RE, hourly ALLSKY_SFC_SW_DWN, UTC
  **hour beginning** 07 through next-day 06. For this first comparison
  keep GridSFM's common-fleet simplification. Multiply each of the 28 solar
  nameplates by min(1, hourly horizontal irradiation / 1,000 Wh/m²).
  This is a weather-driven availability proxy, not a PV conversion model.
  It applies even to Solana (no thermal storage dispatch). Verify 7,854.64
  Wh/m², 2,221.1 MW nameplate, zero night caps, ~17,445.94 MWh available.
  Do not fit the two snapshot caps. Keep the original Q boxes at zero P.
- Retain the public queries, source metadata, raw response hashes, compact
  24-row series with units, per-device IDs and hashes of derived arrays.
  Verify timestamps, no gaps/duplicates/fills, nonnegative finite inputs,
  and anchor totals (absolute 0.01 in stated units). Stop on disagreement;
  no substitution or interpolation. Use the same frozen inputs in all arms.

## Battery treatment

Use external generator IDs, even for two units at bus 566. Preserve all
12 source MW ratings, buses and independent Q boxes in every arm. Charging
has symmetric MW capability in the energy arms. This is a modeling choice,
not verification of the physical inverter or interconnection.
[Evidence and original spreadsheet rows](battery_sources/LAB_NOTES.md):

| Source IDs | MW | MWh in energy arms | Basis |
|---|---:|---:|---|
| 37, 40, 63, 65, 71, 84 | 506 | 164, 105, 50, 1040, 400, 20 | Unique EIA-860 2024 unit IDs and matching MW; total 1,779 MWh |
| 73 Storey | 100 | 300 | Matched EIA unit is 88 MW / 264 MWh; preserve its **3 h duration** at case MW, not a claim of 300 installed MWh |
| 74 Superstition | 90 | 360 | Plant-level 4 h proxy; July commissioning day uncertain |
| 57 Chirreon | 15 | 30 | Project name and power match, 2 h proxy |
| 51, 60, 75 | 100, 25, 100 | 100, 25, 100 **or** 400, 100, 400 | Unidentified. Apply 1 h or 4 h to all three; extremes seen among the six matched units, not confidence bounds |

1. **generator**: all original nonnegative battery generator rows and
   costs, independent by hour; maximum possible 22,464 MWh/day.
2. **short**: all 12 represented as ideal batteries, 2,694 MWh total.
3. **long**: identical except the last three capacities, 3,369 MWh total.

For the two storage arms keep one signed injection p per existing row
(positive MW = discharge). Replace its real box by [−Pmax,Pmax]. Give
each device 25 energy boundaries, 0 ≤ E ≤ capacity, E[t+1] = E[t] − p[t]
for one hour, and E[0] = E[24] = half capacity, individually. Ideal
efficiency, full nameplate usable, no standing losses or extra wear charge.
There is no separate injection, simultaneous charge/discharge or free net
daily energy. The different capacities also scale initial energy and
headroom. Use of charging and a cyclic budget together defines the contrast.

Retain the published polynomial on **discharge**; never give a negative
generation cost for charging. In the storage arms zero the original battery
cost rows and add the same polynomials exactly once on d ≥ p, d ≥ 0.
All 12 costs are strictly increasing for d ≥ 0, so d = max(p,0) at an
optimum. Pay for charging through the nodal balance. Use per-unit powers
with the original polynomial coefficients, and MWh for reported states.
This experiment-local formulation preserves the source's rectangular Q
capability rather than substituting a circular inverter constraint. It makes
no assumption that the synthetic generator bids are actual cycling costs.

## Admission, measurement and limits

No optimization until scientific plan review is clean. Then implement only
inside this experiment, using CVXOPF's vectorized `build_opf_multistep`,
ordinary initialization and `build.solve`. Use the same hourly objective
assembly without optional numerical preparation in all arms (component-first
does not accept a replaced objective). The true solar interval limits replace
the snapshot caps; use equality at zero without a coincident active lower
bound. Test the 24-hour graph solver-free first: check input mapping, power
signs, price units, source and synthetic metadata, balance with charging,
cyclic energy and endpoint indexing, both-end ratings, interface orientation
and angle rows. Use perturbed negative controls, a synthetic worker rehearsal
and an independent source-equation check. Preserve the existing point replay.

- In order, one fresh single-threaded worker per arm, three AC solves maximum,
  no retries. Same locked Python dependencies as the snapshot pair, IPOPT
  exact Hessian, adaptive barrier, tol 1e−7, bound relaxation zero, max 3,000
  iterations, 480 s native / 600 s worker and 16 GiB sampled worker RSS.
  Verify monitoring first. Preserve start, effective settings, input/source
  hashes, versions, logs, timings, full primal and audit by arm under ignored
  results. Use unique attempts, immutable evidence, recorded clean exits
  and offline reanalysis. Stop on failure, interruption or lost required
  monitoring; reap the worker, retain evidence, never infer infeasibility.
  Resume only unstarted arms after verifying prior acceptance and unchanged
  inputs, code and settings. An interrupted launch consumes its slot.
- Require native status 0, CVXPY optimal, finite coordinates, all original
  graph rows/leaf bounds within 1e−6 in their coordinates, plus independent
  source-order AC checks each hour. Recompute branch flows and nodal balances
  from voltages including all shunts, both-end ratings, P/Q boxes, hourly
  availability, raw angles, voltage/reference and interface. Use 1e−4 in
  MW/MVAr/MVA, 1e−6 p.u. voltage or rad angle, 1e−4 MW epigraph error,
  1e−4 MWh energy recurrence, cumulative trajectory, box and endpoint errors.
  Reprice each generator from the original polynomials and physical dispatch;
  require aggregate agreement within max($0.01, 1e−7 × absolute cost).
  Any failed check is reported, not silently waived.
- Report **daily cost and difference versus generator** in dollars and %,
  battery charge/discharge and net energy, fleet and individual energy ranges,
  solar dispatched/curtailed, fuel dispatch and losses, realized Q dispatch,
  voltage range, peak line loading and signed interface extrema with times.
  Demand is fixed. Do not equate the eight-line interface to net interchange.
  Charging capability and net energy supply both change between generator and
  storage, so that comparison has no guaranteed cost ordering. Q trajectories
  are realized choices, not necessarily unique.
- **Short-to-long check, without optimizing:** once short is accepted,
  rebuild long. Hold all power, voltage, flow and cost coordinates fixed
  and add half the capacity increment at every energy boundary (including
  both endpoints): +150, +37.5 and +150 MWh for #51, #60 and #75,
  respectively. Independently re-audit this mapped point against the long
  graph and physical limits, requiring unchanged cost within the accounting
  tolerance above. Stop on mismatch. This is not a warm start.
  Thus every feasible short dispatch is feasible at equal cost in long.
  A higher returned long cost beyond twice that tolerance means a worse
  local result than this known feasible point, not an economic penalty
  for extra capacity. Report both returned costs and the mapped comparator.
  Show short–long differences separately. Only the anonymous durations
  change; other proxies remain shared. Investigate them further if
  conclusions depend materially on the unknown durations.
  Report local outcomes, limitations, rejected/partial results and resource use
  in the lab notes. No further sensitivity runs or changes to solver settings
  without a new decision.
