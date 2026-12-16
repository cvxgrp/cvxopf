# AC device substitution · 2026-12-13

## Frozen comparison, before solving

Base az-study 597057cf9 plus local lab. 33 baseline tests passed.
Question: what happens to the certified AC objective interval if only
the analytical device supports are replaced by CVXPY-generated conic
duals checked with the previous sparse residual rule?

- All eight synthetic three-hour native fixtures. Pin the previous
  certificate/witnesses.json and bounds.csv by SHA. Reverify physical
  identity, upper proof and original lower endpoint. Use original
  per-hour network matrices, all prices (including storage gamma),
  Gram corrections, thermal terms, Case14 elimination, and selected
  leaf prices (5,4,0)/(2,5,2). No new fits, network solves, upper
  refinement, changes to original costs, or Arizona data.
- Split by device and hour, 396 supports. Use the native AC device
  algebra, not the numerical preparation of the original solver.
  Add local physical transfer checks for renewable disks/availability
  and proportional load relief. Keep shedding available. Price the
  battery equality as before with the endpoint constant once.
  On the Case14 leaf, absorb the priced P square into the quadratic
  rate and take the chord of the concave Q term. This preserves the
  box infimum, including the chord intercept. Pay for rounded
  adjusted coordinates. Check against the legacy formulas, never
  insert those formulas in place of a failed device.
- One serial CLARABEL margin proposal per device-hour, same margin
  1e-7 and other settings as device_transfer (one thread, 200 iterations,
  1e-10 feasibility and both gaps), no retuning or candidate selection.
  Retain solver failures as inconclusive. Require checked multipliers
  on every device, exact rational physical support corrections, and a
  complete 0 < L <= U. Check against the old outward analytic supports.
  Floor the full lower value to 1e-10 per hour as before. Report
  absolute and relative widths and contribution by device family;
  count widths below 1 ppm descriptively. No post-hoc acceptance gate.
- Immutable batch setup, individual proposals, per-case checked results,
  final summary. Resume rechecks completed work and reuses published
  proposals, never retries a recorded refusal. Reproduce without solving.
  This is local experiment work only. No edits to src, M27, or prior
  experiments' executable files or evidence.

## Preflight

- Recovered the old exact endpoints in eight cases (including all
  Case14 leaf prices), and mapped all 102 generator, 24 storage,
  48 renewable and 222 load lifts without optimization. Native
  renewable Q remains available with zero real-power availability.
- Nine tests passed. Initial mock rehearsal raised a third injected
  interruption where the test expected two. Covered all three in
  the test: restart reuses all published failures, rejects option
  drift, finishes without assigning a lower bound, and can replay.
  Rehearsal used one process, no scientific solves. No child processes,
  resource supervisors, or adaptive decisions are involved. The first
  unpublished unit is recomputed on explicit resume; interrupted work
  before atomic publication is not measured. A refusal with a published
  record is final. Preflight produced only the usual CVXPY OpenMP
  import warning. Single thread, CLARABEL only.
- Run batch 001 below (serial, one proposal per unit).

## Batch 001

All 396 proposals returned, all 396 exact bounds checked, all 8 AC
brackets reconstructed with no missing terms. Six brackets <1 ppm;
Case30 ramp and valley 1.243 and 1.138 ppm. 125 of the 396 proposals
were labeled optimal_inaccurate. No multiplier needed cone repair.
No refitting, retries, OPF solves, or change of solver settings. Raw
replay matched. Setup 83de81fd…; summary fb9dddae….

Follow-up analysis on saved multipliers only: check the entire physical
affine upper bound directly on representative boxes. Generators account
for 95.6% of the pooled absolute widening. Evaluate complementarity and
the residual charge on their known priced minima to explain the loss,
without proposing or selecting any different bound.

## Closeout

Direct replay verified all 396 unchanged multiplier vectors and all
eight new bounds without a solve, projection or runner bound calculation.
Generator interior cone slack explains 81.63% of the generator shortfall;
the remainder is predominantly stationarity conservatism. The archived
analytical proofs remain tighter. No margin changes tested. See
[report and reproduction instructions](REPORT.md), [portable
witnesses](evidence/witnesses.json) and [decomposition](evidence/diagnose.py).

All 127 recorded execution-source hashes match. 57 tests passed across
this experiment and the prior device and original certificate checks.
Ruff lint/format and whitespace checks passed. Batch 001 raw replay
matched. Summary SHA-256
`fb9dddaec516623202a32152aae48a9c52e6af1ec736f26b160a736e28802957`.
