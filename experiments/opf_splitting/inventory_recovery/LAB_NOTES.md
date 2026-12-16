# Recovering inventory prices from the joint graph · 2026-12-14

## Design before recovery

Continue from [block recovery](../block_recovery/REPORT.md), pinned
book `dee903b3f8352caaca4015d1f6a9d354ae99a8915ffe344dbf3741affb281e00`.
Same eight three-hour examples, nodal prices, generator adjustments,
network proofs and upper witnesses. Local az-study at
`597057cf939d7d01817485b625985f92f171f1e6`. Locked CVXPY 1.9.4,
Python 3.11.15; previous book used 1.9.3. Previous 22 tests passed
including portable reconstruction. New experiment and output absent.

Assemble the combined CVXPY support graph with one native three-hour
ideal battery. Keep all four energy states, all dynamics, energy boxes,
absolute throughput cost, real/reactive disks and terminal equality.
Use unadjusted nodal P and Q prices. Give the proposer only the sparse
canonical graph and its direction, never the old inventory price,
endpoint correction, device labels or prior multipliers. Do not infer
new network prices. Repeat after row, column and cone permutation.

Each fixture has 10 MW radius, one-hour periods, initial energy 20 MWh,
final 18 MWh and capacity 40 MWh. The first interior energy is in
[10,30] from the start and the second in [8,28] from the end. A zero
multiplier on each energy bound is justified here; not generally.
Look for a one-dimensional equality-multiplier space from exact
stationarity on private columns. Search this line using the sum of
local canonical dual costs, then check the entire original system.
A search is a proposal, not an optimality proof.

## Acceptance and comparison

Verify signs, cones, exact stationary equations and physical transfer
including joint intercepts and terminal contribution once. Construct
an independent rational feasible trajectory for the priced battery and
measure its objective separation from the checked dual. This brackets
the battery subproblem only. Compare unrounded terms first; allocate
the new boundary contribution to hour zero for matched hourly floors.
Check the rest of the devices against the prior book. Only then
compare recovered and archived prices. Include a negative control
against leaking the comparator and a nontrivial terminal perturbation.
Keep all scientific artifacts in this lab and its ignored results;
serial solver-free postprocessing with per-case restart and direct
portable replay. No new OPF solutions or changes under `src/`.

## Structural smoke check

Case9 ramp: the native battery has 45 rows, 26 columns and six scalar
square cones. After export/cost elimination the 38 by 19 block exceeds
the previous local recovery limits. Eliminate only private columns of
the equality system (four in this case), not all columns outside the
cones: that would include the absolute-value epigraphs. Five equality
multipliers leave one degree of freedom; the residual pieces are three
9 by 5 graphs. Full mixed graph 289 by 195. Recovered equality prices
`(+23.3561087505,+23.3561087505,+23.3561087505,+23.3561087505,−23.3561087505)`.
No transfer charge on this battery. The comparator is 23.3561087652.

Fix the search for both layouts: grow symmetric endpoints from 1 up
to \(2^{16}\) until both costs exceed the zero sample, then use
Fibonacci depth 136 and retain the best checked dual. Same local
square grid \(2^{-72}\); numerical minimization of the upper envelope
need not recover the exact optimum. Use a separate rational trajectory
on a \(2^{-112}\) grid. Compare the old versus new support at the two
prices using independent norm enclosures, to distinguish actual gains
from rerounding. Seeds 20261214 + case index as before.

## Rehearsal

Four preflight tests and Ruff passed. Replacing the old inventory
price with −99999 and removing control and endpoint information
gave the same input graph. Moving only the Case9 terminal target to
22 MWh raised the recovered price and met the changed equality.
The 18 MWh smoke test gave feasible energies 20, 29.999838, 27.993405,
18 MWh (rounded) and a battery bracket below 5.18e−35 objective units.
Tested two interruptions, settings drift, no-op resume and exact
recalculation. Time the original-order recovery only, including the
search and final graph check, not assembly, permutation, physical
comparison or I/O. Proceed serially with batch 001.

## Batch 001 · first read

8/8 original and 8/8 permuted mixed graphs passed. Their mapped
multipliers and recorded results agree exactly. Original layouts
took 5.019 seconds, 1,186 scalar samples. Maximum feasible-minus-dual
battery width 1.349e−32 (Case14 ramp). All eight raw battery lower
bounds improved very slightly; hourly AC lower bounds moved by +1
tick (2), 0 (2) or −1 tick (4) on the 1e−10 grid. Check by exact
direct replay and isolating the floor remainder; do not interpret the
four negative shifts as a loss of unrounded precision.

## Verification

The first portable export stopped before publication: the earlier
physical verifier expected a one-device-hour `Part`, not a multi-hour
`Lift`. Adapted only the nonbattery input in replay, then checked
the original receipts and exported the portable book after repeating
the calculations. No changes to the numerical run or its settings.

Direct replay and an independent read-only audit agree. All 372
nonbattery duals and terms are unchanged per layout. Total battery
improvement before floors over the eight independent examples
\(1.58808\times10^{-12}\) (rounded); all eight also improve on the
old scalar price in a pure price comparison by norm enclosure.
Case30 ramp gains \(1.22542\times10^{-14}\) from the price change
and about \(4.685\times10^{-15}\) from avoiding prior price conversion.
The difference between unrounded and reported gain is exactly the
change in the sum of hourly rounding remainders. Substituting an
unrelated inventory price and endpoint correction leaves all eight
graph hashes unchanged. Archived nodal prices are still inputs; they
were originally fitted in the presence of an inventory price.

- Setup `2628e9a9bc0d21afd47e7ffbeda6abf2f57944e88ab5b759cceefbd48d9d59d2`
- Summary `00eb3fabc3f57db0fc0d464b0f3d7fcf8264300948ff0e51fd199c9e918ed9cb`
- [Witnesses](evidence/witnesses.json) `1fa8c3a387aba8c93b0cbd95f97c696ffcebd90b6f128774e6d61c3b74e8701d`

## Closeout

187 tests passed across the certificate/device labs (12 new); Ruff
lint and formatting clean. Replay forbids recovery and solver calls.
Negative controls include changed price, joint dual, real/reactive
feasibility, states, endpoint, reshuffled hourly terms and false AC
lower bound. Known OpenMP runtime import warning from CVXPY. See
[report](REPORT.md) for results and commands. No production changes.
