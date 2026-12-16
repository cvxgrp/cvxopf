# Dual recovery from canonical coefficients · 2026-12-14

## Preflight and question

Can the proposal stage use just the sparse conic representation of
CVXPY's support set and a direction, with no device labels, row indices
specific to a family, reference duals, prices outside the graph, or
analytical support formulas? Test all 396 device-hours of the eight
three-hour synthetic AC examples. This is a small, exact-arithmetic
experiment on the support lifts, not a change to OPF or its solvers.

Branch az-study `597057cf939d7d01817485b625985f92f171f1e6` plus local
lab. Python 3.11, CVXPY 1.9.3 from the current project environment.
Previous 32 storage tests passed. New code and result directories
absent. Pin the [storage book](../storage_stationarity/evidence/witnesses.json)
`cb2c6be3d52fee27bc1168420d4d0d9c62edb609473f3241c970d30cfa2ebe26`
and its chain of pinned device, generator, renewable and AC evidence.
Compare to the previous boundary / balanced / joint sequence under
all four generator sources. Primary: small uniform. One new proposal
per graph, no selection among prior arms.

## Design before computation

For \(Ax+b\in K\) and support direction \(w\), generate \(y\in K^*\)
with \(A^Ty=-w\), minimizing \(b^Ty\) for tightness. Recognize square
cones from their affine rows; eliminate the unpriced difference
coordinates using cone membership. Enumerate zero faces of the small
nonnegative block. On each affine slice solve the remaining quadratic
or common-denominator perspective by exact linear algebra and rational
rounding of the scalar square root. Check all returned duals with exact
arithmetic. Reject unsupported layouts, infeasible candidates and
missing graph witnesses. No fallback to analytical or archived values.
This is a candidate generator, not a claim of a general conic solver.

Shuffle rows and columns, including the cone ordering, and recheck
stationarity, membership and cost on the original graph after mapping
back. Compare objectives, not multiplier identity on tied faces.
Test zero prices and cone apexes separately. No device-specific hints
to the proposal. Downstream, retain device-aware physical mapping,
support charges, Case14 adjustments, conversion costs, single storage
endpoint, network proof and upper witnesses. A stationary emitted dual
alone cannot establish the physical lower bound.

Store immutable receipts per case under `../results/` and a portable
witness book. Serial postprocessing with resume; no new solver calls.
Stop on missing inputs or failed checks. Replay physical inequalities
directly without the proposer or original two-charge evaluator. Report
coverage, differences versus handwritten recovery and analytical
controls, and limits on scaling. Keep prior evidence unchanged.

## Smoke check

One graph of each family from Case9 ramp produced an exactly stationary
dual with zero stationarity charge. Active-set counts were 26, 57,
15 and 4 for generator, battery, renewable and load respectively.
The bound is a proposal until replayed in original units. Set row
and column shuffle seeds to 20261214 + 1000 × case index + block index.
Time only the original-order graph recovery; exclude rebuilding,
permutation, proof transfer and persistence. No speed comparison.

## Batch 001

Thirteen preflight checks passed: interval supports including tiny
negative prices, fixed square price, norm with two squares (including
apex and irrational optimum), shuffled cones and coordinates, invalid
or unsupported graphs, interrupted two-case resume twice, configuration
drift and deterministic replay excluding timing. Ruff passed. Proceed
serially with both layouts of each graph.

## Batch 001 · first read

The 396 original graphs and 396 permutations all returned stationary
duals. The full rational witnesses coincided after reversing the
permutation (not a requirement for tied faces). 5,628 faces in the
original layouts, 588 feasible candidates counting repeat faces.
Recovery alone took 0.703 s in aggregate. Of 396 graphs, 128 had
nonzero physical transfer charges. Largest charge \(2.84\times10^{-11}\);
keep them all. Aggregate differences from the analytical endpoints
after hourly flooring: four exact matches, three one-tick and one
two-tick difference on the \(10^{-10}\) grid. Next check exact
unfloored physical discrepancies and audit the portable multipliers
independently. No additional optimization.

## Direct replay

All 792 saved duals passed. Both layouts returned identical multipliers
after inversion. Across distinct graphs, the sum of individual physical
error upper bounds is below \(5.059\times10^{-10}\) before flooring;
the load contribution is \(5.058\times10^{-10}\) rounded. Independent
read-only recomputation confirmed the comparison, including the
coefficient, offset and endpoint accounting. Each prior source had
385 device improvements and 11 ties; all 32 AC comparisons tightened.
The hardest example (Case30 ramp) still has the original analytical
0.271151 ppm width. This does not close the network/price gap.

## Closeout

153 tests across the certificate/device labs passed (20 new).
Negative controls cover swapped graph identity, changed equality or cone
multipliers, the Case14 offset and conversion charge, and overclaiming
a lower endpoint. Replay disallows proposal, optimization and the
two-charge bound routine. Ruff and whitespace checks clean. Existing
CVXPY OpenMP runtime import warning on this platform. No new solver
calls, source changes under `src/`, or changes to prior evidence.

Batch 001 SHA-256:

- Setup `10108827fe263ec51d76b849bfd1e2e1feea9cc343519d5459f0de30f32c8d1e`
- Summary `15d86bd8bebc46a5d8d4dc8a3074832254e1563f1d613f04e007aa74ad9f2d41`
- [Portable book](evidence/witnesses.json) `95a2db117bcf093d2aa5554d322cfc06dda56ade009e65e614b7dfec2c14aecc`

[Report](REPORT.md) includes limits, algebra and replay commands.
The next scaling issue is decomposing larger lifts, not polishing
the objective of these small device graphs.
