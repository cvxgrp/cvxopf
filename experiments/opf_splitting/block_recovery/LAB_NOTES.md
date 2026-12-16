# Automatically separating a combined support graph · 2026-12-14

## Preflight and design

Same eight three-hour cases, fixed prices, network proof and upper
witnesses as [canonical recovery](../canonical_recovery/REPORT.md).
Pin its portable book at
`95a2db117bcf093d2aa5554d322cfc06dda56ade009e65e614b7dfec2c14aecc`.
Branch az-study `597057cf939d7d01817485b625985f92f171f1e6` plus local
lab. Current Python 3.11 / CVXPY 1.9.3. Prior 20 tests pass.

Question: can the proposer find its own small subproblems, given a
single CVXPY canonicalization for all device-hours of one case? Pool
P and Q exports separately by hour, bus and **exact effective price**,
and put one epigraph on total cost. Do not mix the battery's adjusted
real price or Case14's adjusted reactive price with ordinary nodal
prices. No newly imposed time coupling: use the existing Lagrangian
relaxation of inventory with a single endpoint term.

Compare raw incidence components with those after exact elimination
of forced scalar multipliers in stationarity. Keep each SOC indivisible,
including constant rows. No device label, prices external to the graph,
witness or manual cut list enters the proposer. Check the whole dual in
original coordinates, including intercepts; independently check the
mapping to individual lifts and replay physical charges before reporting
AC brackets. Repeat after random row, column and cone permutation;
compare lower endpoints, not uniqueness of the multipliers. Include
negative controls for genuine coupling and invalid proposals.

Serial solver-free postprocessing, immutable per-case receipts and
portable evidence; stop on unsupported graphs or failed verification.

## First smoke check (Case9 ramp)

Joint graph: 295 rows, 202 variables, 27 device-hours. The verifier
matched the CVXPY rows and the complete multiset of sparse columns to
the isolated lifts plus priced interfaces. Ten raw components; the
largest has 259 rows. Successive sweeps fixed 40 then 81 multipliers.
This left 36 blocks, largest 13 by 7, with identical pulled-back duals
to the previous case. Not one component per device: generator P and Q
are separable. For the batch use seeds 20261214 + zero-based case
index, retain both physical endpoints and exact joint duals in original
order. Time the original call including separation, subproblems,
reassembly and canonical checks; exclude compilation, physical transfer,
permutation and file I/O. No speed claim.

## Rehearsal

Eleven tests and Ruff passed. Adding a real shared cap on two devices
kept them together and changed the analytical test support from 14 to
8. A chained price reached an indivisible square cone; inconsistency,
bad signs and an oversized orthant were rejected. Simulated two
interruptions; resume preserved completed work, rejected configuration
drift and passed replay. Proceed with serial batch 001.

## Batch 001 · first read

All eight joint graphs and all eight permutations returned duals;
the complete witnesses including work counts matched after inversion.
The first pass alone reduces the largest connected component from
259/493/700 rows to 16, then the second to 13 in all four networks.
All eight AC endpoints match isolated recovery. Across original
layouts: 498 blocks, 2,508 faces, 0.417 s including the canonical
checks. Next verify stored multipliers directly without recovery,
including every physical affine charge and the exact hour sums.

## Direct verification

Recomputed the batch, then checked the portable book without decomposing
the graph or recovering any dual. All 396 local duals and physical
amounts in each arm are identical to the isolated book before flooring.
128 positive transfer charges per arm. Sum of support error upper
bounds \(5.058834\times10^{-10}\) per arm (rounded). Median and largest
AC widths 0.0385234 / 0.271151 ppm. Independent read-only audit using
SciPy connected components reproduced the partition, canonical tests,
physical transfers and lower endpoints with solving disabled.

Batch 001 SHA-256:

- Setup `83fd5af2d9dc73a6510c06f657ed4418b591f1d16a34ff09184382de09fd0867`
- Summary `fd196bfdbac74a68ab50d3eb2ad9b4043db557884c2126925d70bb9eb12160da`
- [Witness book](evidence/witnesses.json) `dee903b3f8352caaca4015d1f6a9d354ae99a8915ffe344dbf3741affb281e00`

The first cross-lab pytest collection found a reused test module name;
renamed the new test to `test_block_replay.py`. No change to the batch
or scientific sources.

## Closeout

175 tests passed across the local certificate and device labs, including
22 new tests. Replay tests forbid optimization, decomposition, dual
recovery and the original bound evaluator. Negative controls cover
prices, grouping, coefficients, cone and interface multipliers,
the Case14 offset, missing identity and an overstated lower endpoint.
Ruff lint and format checks passed. Existing CVXPY OpenMP import warning;
no new numerical optimizer calls.

An explicit row-to-device check after decomposition confirmed all 498
blocks stay inside one local lift; the 102 extra components are exactly
the reactive boxes of 102 generators. See [report](REPORT.md) for the
limits of this conclusion and reproduction commands.
No change to previous books, OPF models or solver settings.
