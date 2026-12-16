# Three-hour AC dispatch by rank-one splitting

## 2026-12-11 — design before comparison

Question: for the same dispatch and voltage projection, do three different
updates reduce the number of conic solves to an AC-feasible consensus? This is
a small exploratory screen, not a production solver, an optimality test, or a
scaling study. No edits to CVXOPF. Checkout: az-study, 597057cf939d7d01817485b625985f92f171f1e6.
The experiment is new, uncommitted code; record its source hashes in each run.

Use the two three-hour Case9 problems from energy-research-overview,
experiments/opf_splitting/horizon/smoke.py (SHA-256
79a07f150739ba5b992c2f96ba46265b6d8f8d583ae0c9d124aa79eae98b0455).
No external source required to rerun. Reuse this checkout's numerical_preparation
fixture with normalized device limits and exact fixed boxes. Base demand
multipliers 1, 1.1, 0.9; stress 0.3, 1.3, 0.9 with 40 MW renewable availability
in hour one. Battery at bus 9: 10 MVA, 40 MWh, energy 20 to 18 MWh. Load
shedding at 10,000 per MWh. Match the original frame arithmetic exactly.
Historical IPOPT costs are context, not initializers or lower bounds:

| Case | Historical cost | Source SHA-256 (horizon/*.json) |
|---|---:|---|
| base | 25024.81418198702 | aeba37b19e7c376306ee6191137f9e7382e56fc0985b76a4df555e97e533ec11 |
| stress | 460478.60095541336 | 2c6a45d99639e57244ec87332cac23d79b7ec8c2311eba239aab09957f840c00 |

One fresh SOCP voltage-recovery seed per arm, then **at most 1,000** joint
proximal solves, counting rejected proposals. Sequential execution, one thread.
Compare relaxed Douglas–Rachford (DR, 1.6), the horizon demo's safeguarded
Anderson DR (depth 40), and the three methods in the subdirectory notebooks.
No tuning per case. The shared proximal objective is economic cost divided by
(10,000 × rho) plus half the squared Frobenius distance to the target.
Only diagonal and edge coordinates enter the DPP subproblem; off-diagonals
count twice; all other entries copy the target. Use CLARABEL with 1e-10
feasibility, gap and static regularization settings. Count optimal_inaccurate;
a missing or unsuccessful solve stops that arm. Each projection keeps the
positive part of the largest algebraic eigenvalue independently per hour.

Stop on the first evaluated pair with full-horizon Frobenius gap < 1e-7 AND
a complete passing CVXOPF AC audit at the projected products with unchanged
device decisions. Audit all new best gaps and every below-threshold pair.
Record best gap, terminal gap, unpenalized economic cost, ENS, P/Q balance
and full audit evidence. Do not infer that an unaudited iterate failed physics.
An arm that only meets the physical test is not a consensus pass. Nor does a
small gap prove economic stationarity, especially under very large penalties.
Record elapsed time including initialization separately from native solver
effort; timings are descriptive single runs, not a comparison to IPOPT.

Keep all raw traces, failed attempts and candidate snapshots under local
ignored results/. Use a new run ID for repeated tests; no resume needed for
these short individual probes. Summarize all arms here and in the three local
LAB_NOTES.md files.

## 2026-12-11 — screen_001

The ten runs used 7,750 proximal calls plus ten initial SOCP solves. Neither
SOCP seed itself passed the AC check. Anderson reproduced both gap minima
and call numbers from the earlier horizon example. The table shows calls
charged (including rejected trials), smallest observed copy gap and whether
the **selected pair** passed the AC audit. A joint pass also requires exact
recovery of the projected products and gap below 1e-7. All ten projected
products passed recovery. A budget stop is not evidence of infeasibility.

| Method | Base calls | Gap | AC | Stress calls | Gap | AC |
|---|---:|---:|:---:|---:|---:|:---:|
| Relaxed DR | 1,000 | 3.98e-7 | yes | 1,000 | 2.03e-7 | yes |
| Anderson DR | 142 | 9.73e-8 | yes | 1,000 | 1.46e-7 | yes |
| [Broyden DR](broyden/LAB_NOTES.md) | 528 | 6.02e-8 | yes | 589 | 7.88e-8 | yes |
| [Proximal distance](proximal_distance/LAB_NOTES.md) | 1,000 | 8.52e-7 | no | 1,000 | 6.40e-6 | no |
| [Projected ALM](projected_alm/LAB_NOTES.md) | 491 | 9.11e-8 | yes | 1,000 | 5.76e-4 | no |

**Interpretation.** Broyden was the only method to meet both criteria on
both cases, including 53 rejected trials on base and 101 on stress.
Anderson was substantially quicker on base (0.81 vs 2.22 s). On stress
Anderson first *recorded* a physical pass at call 312, Broyden at 376;
the strict copy test changed the ranking. Anderson's best gap was at call
405; by call 1,000 it was 5.64e-6. These are first crossings and best
observations, not proof of stable convergence. Broyden's stress cost was
0.00061 above the historical IPOPT value and ENS was 44.22253 MWh. We
did not time IPOPT or check stationarity.

Post hoc, compare the two selected stress candidates in the raw records
(`best.audit.candidate`, maximum absolute coordinate differences).
Battery power and SoC agree within 1e-8 MW and 1e-8 MWh, respectively.
In hour one, Anderson dispatched 13.683 and 1.457 MW of renewables versus
11.589 and 3.605 MW for Broyden. The largest renewable reactive-power
difference was 13.97 MVAr. Total curtailment was 24.861 vs 24.807 MWh.
Neither reactive dispatch nor curtailment is priced directly. Similar costs
do not imply a unique physical trajectory.

Keep both accelerated DR methods as candidates. The next useful comparison
would measure time to the same physical and economic standard, with the
copy residual also retained and no retrospective threshold change. Apply it
to additional cases before inferring robustness. The two other update rules
missed AC balance under stress; the individual notes discuss what could
be learned from their step sizes and numerical resolution.

## Reproduction

From the repository root in the project environment (Python 3.11.15,
NumPy 2.4.6, CVXPY 1.9.3, CLARABEL 0.11.1, arm64):

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --extra dev python -m pytest -q experiments/opf_splitting
uv run --extra dev python -m experiments.opf_splitting.compare screen_002
uv run --extra dev python -m experiments.opf_splitting.summarize screen_002
```

The [compact results](screen_001.csv) include initialization and total
wall seconds, native proximal time, inaccurate counts, active and reactive
imbalances and final as well as selected gaps. Wall time includes variable
numbers of audits, but excludes imports and writing results. Local raw
records are in `results/screen_001/`; use `summarize screen_001` to verify
them without new solves. The replay checked method and harness hashes,
matched input and start identities per case, rebuilt each selected rank-one
product and gap, reran the physical audit with unchanged dispatch, and
recomputed ENS and cost using the fixture's polynomials, cycling and
shedding charges. All ten records matched, including the three failing
physical audits. No new CVXOPF solver or default is implied.

## 2026-12-11 — [hybrid follow-up](hybrid/LAB_NOTES.md)

The one-time Anderson → Broyden switch after 40 calls without a new minimum
passed both cases (142 base, 679 stress). Broyden alone was faster on stress
(589), but spent 528 calls on base. With one of each, the hybrid used 821
instead of 1,117 calls. Restarting Anderson after the same stall and switching
to Broyden at patience 80 both missed the stress consensus target. All five
stress arms recorded an AC pass at some point; minimizing the copy gap did
not always preserve that pass. No acceptance thresholds changed.

## 2026-12-11 — [network and profile comparison](networks/LAB_NOTES.md)

Two equal-energy profiles on meshed and radial Case9, Case14 and Case30.
Hybrid40 passed 3/8 vs standalone Broyden 2/8. Each found an audited
AC-feasible point on the same three examples. Both shared successes
finished in Anderson; only the radial valley reached consensus after a
switch. Neither method passed on Case14 or Case30. All failed arms are
retained in the [summary](networks/networks_001.csv). A separate direct
AC check with default IPOPT settings passed all eight, so the misses
cannot be attributed to infeasible test problems.

## 2026-12-11 — [local AC correction](correction/LAB_NOTES.md)

One convex voltage-product linearization step repaired the five missed
hybrid40 candidates and preserved the three passing ones. All eight
passed the original nonlinear AC audit; CLARABEL returned Solved twice
and AlmostSolved six times. The largest active generator change was
62.8 W, the largest absolute cost change 0.00883. Median additional
wall time was 47.3 ms. No splitting or IPOPT reruns. This demonstrates
local repair of the saved candidates, not earlier stopping or improved
convergence of the original splitting algorithm.

## 2026-12-11 — [early termination vs direct IPOPT](early/LAB_NOTES.md)

Ten, 20, 50 and 100 proximal calls plus the unchanged correction yielded
4/8, 6/8, 7/8 and 7/8 physical passes. No trial reached the Broyden switch.
All eight misses were first-step local infeasibility reports; the 0.001 pu
voltage step box was provably too small for at least five. IPOPT passed all
eight and was faster and slightly cheaper on every paired success. At 50
calls the median paired cost premium was 0.0000482%, the worst 0.278%,
and the median paired wall-time ratio 9.46. At 100 the worst premium fell
to 0.0826%, with Case30 ramp still missing. See the
[per-trial table](early/early_001.csv).

## 2026-12-11 — [adaptive correction boxes](adaptive/LAB_NOTES.md)

Replaying the same 32 selected candidates, widening the rectangular step
cap from 0.001 to 0.016 pu improved AC passes from 24 to 29. Starting
wide used 42 correction solves, versus 64 for screened expansion and
74 for doubling from 0.001, all with the same 29 successes. With three
charged attempts the adaptive rules passed only 24. At budgets 10/20/50/100
the wide rule passed 7/7/7/8 out of eight respectively. The three remaining
Case30 ramp first-step boxes were too small by a post-hoc combined
constraint bound. Direct IPOPT remained faster and cheaper on every
paired pass. No splitting or IPOPT reruns.

## 2026-12-11 — [loss-priced tangent corrections and trust boxes](trust/REPORT.md)

One-hour follow-up. Increasing the old proximity box to 0.064 pu
recovered all 32 split candidates, but the economic comparison changed
when we priced the exact omitted total active-loss term in each tangent.
Across the same candidates plus 8 SOCP starts: 40/40 physical passes
vs 5/40 for unpriced economic steps. No prior OPF was required for
the final angle-start control: all 8 passed in 3–4 corrections (27
calls), maximum cost difference to the archived IPOPT solutions below
0.000002%, median 2.85× historical wall. Six final native Solved, two
AlmostSolved. The external AC and service gate is unchanged.

Matched 64 new starting perturbations: 275 calls with a wide 0.256 pu
box vs 303 with narrower adaptive initialization. From the same wide
first radius, resizing tied fixed on every path. Finite bounds also
changed numerical reliability at 16 otherwise rejected points even
when nonbinding. See [investigation log](trust/LAB_NOTES.md) and
[stationarity assessment](trust/STATIONARITY.md). The 730-bus Arizona
network was inspected only for static algebra and scale. No new IPOPT,
splitting or Arizona solve, and no production change.

## 2026-12-12 — [AC objective certificates](certificate/REPORT.md)

Eight of eight three-hour fixtures have two-sided global objective bounds.
Worst relative feasible-cost bound below 0.272 ppm. Better multiplier
signs improved first-order residuals, but the big Case14 improvement
came from enforcing zero current at 7 and bounding voltage drop to
generator 8, then refining the prices. Ramp/valley below 0.131/0.106 ppm.
This verifies existence near refined points, not exact feasibility of
the archived iterates or uniqueness. See [local log](certificate/LAB_NOTES.md)
for unsuccessful searches and [portable replay](certificate/evidence.py).
Arizona: 168 sparse voltage blocks checked, illustrative prices only;
no Arizona OPF or objective certificate.

## 2026-12-12 — [Arizona objective certificates](az_certificate/REPORT.md)

Follow-up on actual saved Arizona trajectories, no new optimization of
the network. All three 24-hour cases and all seven 168-hour cases have
two-sided global bounds for their respective models; a nearby feasible
realization costs within five cents of the global minimum in each.
The bound on the cost of fixing the lossy fleet at 50% instead of a
free cyclic endpoint is $2,730.366025–2,730.369240 for this week.
See [lab log](az_certificate/LAB_NOTES.md) for first-pass bounds, the
separate hour-160 price check, evidence and limitations.

## 2026-12-12 — [Automatic device dual bounds](device_dual/REPORT.md)

CVXPY's support-function transform plus a shared rational repair/check
produced verified lower bounds for 10/10 synthetic priced device graphs
using the native generator and ideal/lossy battery adapters. Largest
shortfall 0.000023322 or less. [Solver-free replay](device_dual/evidence/replay.py)
checks the emitted cone programs; the general transfer to the physical
model remains open. No new network solve or AC certificate.

## 2026-12-12 — [Sparse physical device bounds](device_transfer/REPORT.md)

Verified physical lift rules and two box-support corrections passed
16/16 fixed-price probes. Against 14 small dense controls the largest
bound difference was below 1.05e-7. A 168-hour lossy unit gave a
0.00024641 shortfall or less with no dense repair. See the
[local log](device_transfer/LAB_NOTES.md) and
[direct replay](device_transfer/evidence/replay.py). Scope: the tested
generator and battery models, not arbitrary DCP graphs or a new AC solve.

## 2026-12-13 — [Substituting generated device bounds](device_substitution/REPORT.md)

All 396 device-hour duals checked at the archived network prices.
The eight global AC brackets widened to 0.374–1.243 ppm, with six
below 1 ppm. Generator cones account for most of the widening.
The original analytical proofs remain tighter. See [notes](device_substitution/LAB_NOTES.md)
and [solver-free replay](device_substitution/evidence/replay.py).
No new AC solve, Arizona case or production change.

## 2026-12-13 — [Generator cone margins](cone_margins/REPORT.md)

306 generator dual proposals, 24 new AC brackets checked. A smaller
uniform margin improved all eight certificates (worst width 0.443 ppm).
The scale-aware rule widened Tree9 ramp because of stationarity
charges on the generator squares. [Lab notes](cone_margins/LAB_NOTES.md)
and [portable replay](cone_margins/evidence/replay.py). No new AC solve.

## 2026-12-14 — [Generator square stationarity](square_stationarity/REPORT.md)

Solver-free dual recovery tightened all 408 generator bounds and all 32
paired AC brackets with the boundary rule. Scaled Tree9 ramp fell from
1.548 to 0.0302 ppm; worst small-uniform width remains about 0.442 ppm.
See [lab notes](square_stationarity/LAB_NOTES.md) and
[portable replay](square_stationarity/evidence/replay.py).

## 2026-12-14 — [Renewable disk stationarity](renewable_stationarity/REPORT.md)

Joint recovery of the P/Q square lifts tightened all 48 renewable
supports and all 32 paired AC brackets. At the old disk multiplier the
boundary rule removed 45.4% of the renewable shortfall; balancing the
shared multiplier removed 97.2%. Worst small-uniform width fell from
0.442 to 0.307 ppm. No new solves. [Lab notes](renewable_stationarity/LAB_NOTES.md)
and [direct replay](renewable_stationarity/evidence/replay.py).

## 2026-12-14 — [Ideal storage dual recovery](storage_stationarity/REPORT.md)

Joint disk, inventory and cycling-cost recovery tightened all 32
paired AC brackets. The 24 ideal battery supports have summed error
below 4.69e−15 objective units. Worst small-uniform width decreased
from 0.307 to 0.281 ppm. No new solves. [Lab notes](storage_stationarity/LAB_NOTES.md)
and [direct replay](storage_stationarity/evidence/replay.py).

## 2026-12-14 — [Automatic canonical duals](canonical_recovery/REPORT.md)

One graph-only proposal routine recovered all 396 stationary device
duals and repeated them after row/column permutation. After physical
verification the eight AC lower endpoints agreed with analytical
controls to within 2e−10 objective units. No new solver calls.
Scope: small square-cone lifts; physical verification still requires
the model mapping. [Notes](canonical_recovery/LAB_NOTES.md) and
[replay](canonical_recovery/evidence/replay.py).

## 2026-12-14 — [Automatic block decomposition](block_recovery/REPORT.md)

Across eight joint CVXPY support graphs, two exact stationarity passes
fixed 1,808 multipliers and revealed 498 blocks, at most 13 rows by
7 variables. All 396 local dual vectors and physical contributions
matched isolated recovery exactly, including after permutation. No
new solves. Intertemporal coupling remains priced, not enforced in
the joint support graph. [Notes](block_recovery/LAB_NOTES.md) and
[direct replay](block_recovery/evidence/replay.py).

## 2026-12-14 — [Three-hour inventory price recovery](inventory_recovery/REPORT.md)

Joint graphs with the actual battery dynamics and terminal equality
recovered the inventory price in all eight examples without supplying
it. Worst priced battery gap below 1.35e−32 objective units; reported AC
lower bounds moved by at most one 1e−10 tick. Intermediate energy bounds
cannot bind in these fixtures. [Notes](inventory_recovery/LAB_NOTES.md)
and [portable replay](inventory_recovery/evidence/replay.py).

## 2026-12-14 — [Inventory prices at active bounds](inventory_changes/REPORT.md)

The graph-only search recovered 28 necessary price jumps across
18 priced ideal-battery examples. A common price was provably weaker
in 16 cases; an exact weak-contact control filled the battery without
requiring a jump. Both graph layouts agreed. Device-only evidence,
not new AC certificates. [Notes](inventory_changes/LAB_NOTES.md) and
[portable replay](inventory_changes/evidence/replay.py).

## 2026-12-14 — [Adaptive inventory breakpoints](breakpoint_recovery/REPORT.md)

Starting with one common price and repricing one boundary at a time
recovered all 28 necessary jumps. Across the 18 short battery problems,
including the weak contact, final witnesses matched exhaustive search
exactly. Local recovery calls fell from 42,233 to 17,171 including
104 probes. No longer horizons tested. [Notes](breakpoint_recovery/LAB_NOTES.md)
and [portable replay](breakpoint_recovery/evidence/replay.py).

## 2026-12-14 — [Longer chains and breakpoint release](long_breakpoints/REPORT.md)

17/17 verified. All 403 ordinary insertions through 168 hours
selected strict same-side maximal energy violations and survived.
A constructed four-hour case, its reflection and a padded day
required release of the first split under the finite-step rule.
The exact largest-violation rule has a persistence argument for
these ideal chains. [Notes](long_breakpoints/LAB_NOTES.md) and
[portable replay](long_breakpoints/evidence/replay.py).

## 2026-12-14 — [Arizona Week003 automatic inventory duals](az_recovery/REPORT.md)

All 168 original AC existence proofs reproduced. At the frozen refined
nodal prices, exact recovery from 12 canonical battery graphs closed
every priced active-device gap. The archived, fresh analytical LP and
automatic AC bounds all give width <= $0.044633. Two exact sets of
inventory prices differ in 1,571 of 2,016 entries despite unique priced
active schedules. Rectangular P/Q limits and ideal fixed endpoints only.
No new AC optimization. [Notes](az_recovery/LAB_NOTES.md) and
[portable device replay](az_recovery/evidence/replay.py).

## 2026-12-14 — [Arizona lossy inventory duals](az_lossy_recovery/REPORT.md)

Week004 (fixed) and Week005 (free cyclic): 336 hourly AC proofs reproduced,
24/24 exact active battery supports from canonical graphs. Remaining AC
widths at most $0.001769 and $0.001444; free endpoints reduce modeled
cost by $2,730.366026–$2,730.369239. All priced active schedules are
unique at these inputs, yet the price response can differ by 220.8 MW
from the AC upper at one device. Priced fleet regret below $0.000133
per week. No new AC solve. [Notes](az_lossy_recovery/LAB_NOTES.md) and
[portable replay](az_lossy_recovery/evidence/replay.py).

## 2026-12-15 — [Price sensitivity and decentralized dispatch](az_lossy_recovery/LAB_NOTES.md#2026-12-15-price-sensitivity-and-decentralized-dispatch)

At hour 57, lowering one nodal price by $10⁻¹¹/MWh switches battery #65's
independent optimum from idle to 260 MW charging in both lossy studies.
At an intervening tie, 220.8 MW (the AC action) is optimal alongside a
continuum of alternatives. A tight system cost certificate does not
ensure that independent price responses select a balanced dispatch.
