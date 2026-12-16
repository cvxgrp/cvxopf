# Adaptive sizing for the local AC correction

## 2026-12-11 — adaptive_001, before numerical work

Question: can radius selection rescue the eight failures from
[early_001](../early/LAB_NOTES.md) without losing its 24 successes? Is
adaptation better than simply permitting wider steps? These are the same
eight **synthetic** three-hour cases at 10/20/50/100 proximal calls, not
32 independent systems. This is a follow-up on known failures, not a blind
validation. Use only the archived pre-correction minimum-gap dispatch and
voltage by budget, never a later iterate, corrected answer or IPOPT solution
to select a radius. No new IPOPT, splitting, seed or tuning solves.

### Rules

Historical baseline: fixed 0.001 pu, three updates. Run three new replays
on **every** starting point in rotating order, serially, one numerical
thread. Radii are bounds on each real and imaginary voltage increment
about the current center, not complex magnitude or cumulative displacement.

| Rule | Initial box | After an infeasible local solve |
|---|---|---|
| wide | 0.016 pu | stop |
| expand | 0.001 pu | double, up to 0.016 pu |
| screened | smallest ladder value not ruled out by the initial linearized equations | as for expand |

Ladder: 0.001, 0.002, 0.004, 0.008, 0.016. The ceiling exceeds the
prior analytical indication of a necessary step larger than 0.008 on
Case30 ramp at 10 calls. Still attempt the ceiling if the estimate exceeds
it. Only expand for **both** CVXPY infeasible and native CLARABEL
PrimalInfeasible. Keep the same center on that transition. No expansion
on other statuses or exceptions. Carry the new box forward after a returned
step. A returned point that misses the nonlinear audit becomes the new
linearization center; the objective remains relative to the original
dispatch. This tests adaptive feasibility restoration, not a full nonlinear
optimizer with a predicted/actual economic improvement ratio.

The same correction model and settings as [correction_001](../correction/LAB_NOTES.md)
apply apart from radius. No shedding, same cost-independent proximity
metric, all voltage and device limits, both thermal ends, and terminal
storage equality. Require usable solver status, exact rank-one product
recovery, complete original nonlinear AC audit and service checks. No
clipping and no retrospective change in tolerance. Retain AlmostSolved
separately. Stop at the first pass or after three **returned** updates,
at most seven charged attempts (three updates plus four doublings). Also
report passes within the same three **attempts** as the old budget.
All infeasible calls count. An infeasible linearization is not a verdict
on the original AC problem.

### Screening rule

At the initial voltage form fixed-injection rows A d = b for each hour,
including signed Q, with the reference imaginary increment fixed. Write
H = pinv(A). For any feasible d, |H b| ≤ rownorm₁(H A) ‖d‖∞. Also
support each thermal disk at its initial flow direction. The necessary
half-space c d ≤ rating − |S| gives a bound directly, and another after
substituting d = H b + (I − H A) d. Take the largest nonnegative lower
bound, allowing roundoff at ladder boundaries. This is a one-sided
screen, not sufficient for feasibility, and uses no optimization calls.

### Comparison and handling

Report pass counts, rescues and regressions, attempts, maximum radius,
measured correction wall including the screen, actual economic changes
and paired premium versus the saved local IPOPT reference on passes.
Separate successes by budget; retain failures and clocks even when an
objective comparison is meaningless. Reconstructed end-to-end time =
archived early_001 initial_s (fixture, seed and splitting) plus new
correction wall (fresh build, initial audit, selection and every attempt
through final audit). Never add the prior correction again. These totals
are estimates using two runs, not fresh end-to-end measurements. Setup,
imports, disk publication and report-only checks are excluded. Clock
comparisons are descriptive single observations.

Use the local project environment, checkout and original ignored
`experiments/opf_splitting/results/early_001/` records. From repo root:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --extra dev python -m experiments.opf_splitting.adaptive.run adaptive_001
uv run --extra dev python -m experiments.opf_splitting.adaptive.report adaptive_001
```

Inspect stdout and `../results/adaptive_001/` for completed arms. Ctrl-C
stops the process. No solver retries beyond the declared radius ladder.
Use --resume on the run command for unstarted arms after verifying setup
and completed records. An in-flight .started marker blocks automatic
continuation pending inspection. Re-report without solving. Leave all
historical sources and results intact. One-hour investigation ceiling;
no larger system, new policy calibration or production changes.

## adaptive_001 — completed 2026-12-11

**Allowing room for a larger step helped. Starting small and expanding
did not beat starting wide.** The three new rules rescued the same five
cases and preserved all 24 prior passes. The fixed-wide control did so
within three attempts in every successful trial. The adaptive variants
needed four to seven attempts on every rescue. At three **charged calls**
they recovered none of the eight misses.

| Box policy | Passes ≤3 attempts | Passes at full budget | Returned / infeasible | Calls | Correction wall, sum / median |
|---|---:|---:|---:|---:|---:|
| Prior fixed 0.001 | 24/32 | 24/32 | 30 / 8 | 38 | 1.824 s / 48.4 ms |
| Fixed 0.016 | 29/32 | 29/32 | 39 / 3 | 42 | 1.990 s / 48.6 ms |
| Double on infeasibility | 24/32 | 29/32 | 45 / 29 | 74 | 3.486 s / 49.8 ms |
| Screen, then double | 24/32 | 29/32 | 45 / 19 | 64 | 3.035 s / 54.1 ms |

Times include all calls in the 32 trials per policy, even terminal failures.
Wide saved 26
infeasible calls and six returned updates vs doubling. Screening cost
36.6 ms in total and removed ten infeasible calls; it yielded identical
accepted costs to doubling. The width is an **allowance**. Minimizing
movement still kept 20/29 wide successes at or below 0.001 pu on every
coordinate. Just one used the full 0.016. On 29 common successes the
largest absolute cost difference between wide and either adaptive rule
was 0.000435 in original objective units.

| Rescued trial | Wide calls | Doubling calls | Screened calls | Radius at first return, doubling (pu) | Wide vs IPOPT |
|---|---:|---:|---:|---:|---:|
| Case14 ramp, 10 | 2 | 6 | 5 | 0.008 | +0.1250% |
| Case14 valley, 10 | 2 | 6 | 5 | 0.008 | +0.1115% |
| Case30 valley, 10 | 2 | 6 | 4 | 0.008 | +1.0350% |
| Case30 valley, 20 | 2 | 4 | 4 | 0.002 | +0.7440% |
| Case30 ramp, 100 | 3 | 7 | 7 | 0.016 | +0.6847% |

### Cost and time for the fixed-wide control

| Paid proximal calls | Prior → wide passes | Median premium | Worst premium | Median total, all eight | Median paired time / IPOPT |
|---|---:|---:|---:|---:|---:|
| 10 | 4 → 7 | +0.002632% | +1.0350% | 233 ms | 3.90× |
| 20 | 6 → 7 | +0.000296% | +0.7440% | 294 ms | 5.53× |
| 50 | 7 → 7 | +0.000048% | +0.2778% | 507 ms | 9.51× |
| 100 | 7 → 8 | +0.000070% | +0.6847% | 911 ms | 17.02× |

Premium = 100 × (accepted cost − IPOPT cost) / |IPOPT cost|. Both
premiums and paired ratios use only passes. Total wall for each new
arm is **reconstructed** as defined above. Direct IPOPT passed all
eight (median 65.5 ms). It was individually faster and slightly cheaper
on every matched success. None of these costs certifies global optimality.
At 10 calls the median hides Case30 valley's 1% premium. The first
seven cases stay the same across budgets; for those seven the worst
premium at 100 falls further to 0.0826%. The eighth adds a new, costly
case rather than eroding that improvement.

Case30 ramp selected call 99/100. Wide needed all three relinearizations,
with maximum reactive imbalance falling from 0.561 to 0.0829, 0.000546,
then below 0.000001 MVAr. Final cost was 1531.14747 vs 1520.73481; the
repair itself raised the starting (AC-infeasible) cost by 6.57995.
Evaluating the MATPOWER generator quadratics by hour gives differences
−0.04782, +0.34373 and +10.11748. The final hour (1.25× demand, zero
renewable real availability) accounts for 97% of the total +10.41266
premium. Both final schedules are at the same four thermal limits below.
This suggests a remaining dispatch-quality issue: the correction minimizes
distance, not cost. The first box binds, but the cumulative maximum
rectangular displacement reaches 0.01729 pu after recentering.

### Why the three remaining trials failed (post hoc, no new solves)

All three policies ended with CLARABEL PrimalInfeasible at the initial
center for Case30 ramp at 10, 20 and 50 calls. We can rule out the first
tangent step within the box **independently of that status**.

| Proximal budget | Call selected | Online lower bound | Combined lower bound (pu) | First wide step |
|---|---:|---:|---:|---|
| 10 | 10 | 0.008462 | 0.025458 | infeasible |
| 20 | 19 | 0.002208 | 0.019652 | infeasible |
| 50 | 50 | 0.000534 | 0.019708 | infeasible |
| 100 | 99 | 0.000308 | 0.008700 | returned, 0.016 |

[Witness calculation](witness.py), [numerical weights](adaptive_001_witness.json).
For hour 3 use the 44 fixed real/reactive injection equations A d = b
in 59 rectangular step coordinates (omit imaginary reference). Add
eight necessary halfspaces G d ≥ h: voltage ceilings at 13 and 25,
inverter Q at 21, battery apparent power at 8, and terminal disks at
6→8 (from), 21→22, 15→23 and 25→27 (to). Disk normals are taken from
the successful 100-budget repair, **only retrospectively**. A disk is
inside every supporting halfspace; no assertion that the earlier point
must attain the later dispatch or bind these limits is needed.

For arbitrary y and nonnegative z, the combined row gives

    ‖d‖∞ ≥ (yᵀ b + zᵀ h) / ‖yᵀ A + zᵀ G‖₁.

Two weighted pseudoinverses suggest multipliers. The sign and final dot
products alone validate the bounds; they need not be sharp. Independent
direct terminal-current arithmetic including charging and shunts confirmed
the bounds within 4e−15 pu. The 100-budget first step also satisfies all
these rows. For each miss, **the 0.016 box was necessarily too small**.
This does not show any larger radius suffices, identify a unique binding
cause or imply nonlinear AC infeasibility. A sensible next comparison
would be one more doubling vs starting wide at the new ceiling, using
the same three-update audit. This was not run.

### Retained evidence

The [128-row table](adaptive_001.csv) includes the historical controls.
Raw records and setup remain in the ignored `../results/adaptive_001/`.
Checkout 597057cf939d7d01817485b625985f92f171f1e6 plus locally hashed
experiment sources. Setup SHA-256:
`d35362e2628b2ea19e1bcc5528c597a22b6b6abe208c65d3f37e74dc7373afe3`.
The report replay reproduced the CSV bytes. Recompute the post-hoc
witnesses with `uv run --extra dev python -m experiments.opf_splitting.adaptive.witness`.

Of 180 new calls, native Solved / AlmostSolved / PrimalInfeasible counts
were 25/14/3 (wide), 27/18/29 (expand), 27/18/19 (screened).
Among 29 final wide passes, 13 were AlmostSolved. CVXPY warned of
inaccurate solutions; all accepted records passed the unmodified
physical gates. Over all new passes maximum absolute balance residuals
were 4.13e−5 MW and 6.41e−5 MVAr, thermal excess ≤1.25e−7 MVA,
terminal deviation ≤7.11e−15 MWh and absolute ENS ≤6.10e−11 MWh.
Replay checks original voltages and branch-end currents, all audits,
costs, box moves, centers, statuses and clocks. The local adaptive,
early, correction and networks suites passed 40 tests with the historical
seed/proximal solve deselected; the existing macOS OpenMP import warning
remains. No numerical trials beyond the three planned correction arms.
