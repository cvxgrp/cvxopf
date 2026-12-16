# A loss-priced sequential convex correction for AC dispatch

**Exploratory result, December 11, 2026.** The useful change was to
price a known error of the voltage linearization. An elaborate trust
radius controller did not improve on a generous finite box. On these
eight small three-hour problems we can start from an angle estimate and
dispense with both the initial SOCP solve and the splitting iterations.
This is a candidate alternative to IPOPT, not yet a faster one.

![Correction curves and matched call counts](trust.png)

Left: five starts on each of eight examples (SOCP voltage recovery and
four archived splitting budgets). Right: a separate test with 64 new
perturbations of an inexpensive angle estimate on the same eight problems.
All three right-hand variants reached 64/64 first physical passes. Orange
counts are infeasible **tangent** solves, not infeasible AC problems.
The wide-adaptive control reuses identical leading solves and charges
them once per path.

## What changed

At voltage vector $v$, write the next voltage as $v+d$. The power
equations are quadratic. Linearizing the lifted entries of $vv^H$
drops $dd^H$, so the missing complex injection vector in per unit is
$d\odot \overline{Yd}$. Its **total active** component is
$\operatorname{Re}(d^H Y d)$. With passive lines and shunts this is
nonnegative, even though the individual nodal terms need not be.

In each convex step minimize the actual modeled operating cost plus

$$
\Delta t\,S_{base}\sum_t p_t\,
\operatorname{Re}(d_t^H Yd_t).
$$

Here $p_t$ is a representative marginal generation price per MWh,
not a locational dual. The loss in MW is exact for the neglected
aggregate term. Its economic value is approximate. A physical
accounting check **never adds this penalty** to generator, storage
or interruption costs. The network terms in the surrogate are
first-order equations, not a convex relaxation bound on AC cost.

A sparse real factor implements the quadratic as sums of squares of
voltage-step differences across branches, adjusted for transformers,
plus conductance shunts. This avoids the dense spectral square root.
The original model still supplies device constraints, full-service
requirement, thermal limits at both ends, voltage bounds and battery
dynamics including terminal energy. At every returned point reconstruct
actual nonlinear injections, voltage products, line flows and costs.
Only a physical pass is an endpoint.

## What the comparisons say

1. **Step economics.** Under the same 0.064 pu box, unpriced economic
   steps passed 5/40. Equal-trace isotropic and diagonal penalties each
   passed 24/40. Pricing the omitted loss passed 40/40 in 94 calls.
   Doubling the price also passed 40/40, in 146 calls. Half price
   passed only 12/40. The scale and network structure both matter.
   On the same eight SOCP seeds, the median first-order stationarity
   diagnostic fell from 0.408 for a proximity repair to 0.00000264 for
   loss pricing. That diagnostic depends on near-active face selection;
   see [derivatives and caveats](STATIONARITY.md).
2. **Box geometry.** The old Case30 ramp misses required first steps
   above 0.032 pu. A 0.064 box rescued all 32 archived split starts
   even under the original proximity repair. This established
   recoverability, not low cost. A shrunken box can make the tangent
   infeasible while the original AC problem remains feasible.
3. **Numerical effect.** At 16 deliberately stressed Case30 failure
   points, fresh sparse unboxed retries failed 16/16. Dense unboxed
   and sparse boxed retries succeeded 16/16 each. Both 0.256 and 1 pu
   boxes worked although no returned step exceeded 0.075 pu. Adding
   inequalities matters even when the observed solution is interior.
   Reversing sparse rows alone rescued none. No diagnosis of CLARABEL
   internals follows.
4. **Start quality.** For nonzero centers we derived two necessary
   local checks: a per-line lower bound on the larger terminal MVA and
   projected nodal balance ranges after eliminating angle increments.
   On 64 new perturbed starts, they skipped 21 of 36 native infeasible
   attempts with no false rejection observed. Both policies passed 48;
   the 16 numerical breakdowns above occurred later. The checks do not
   establish AC infeasibility. Moving the center halfway toward the cheap
   angle estimate recovered all six earlier bad starts; elastic balance
   recovered only two. [Stress and timing details](STRESS.md).
5. **Feedback.** On another 64 perturbations, a 0.128→0.256 adaptive
   policy cost 303 calls vs 275 fixed at 0.256 (13.40 vs 12.27 s).
   Of 28 extra calls, 27 were infeasible first tangents at the narrower
   initial width. Starting both policies at 0.256 tied on every path.
   No low agreement event occurred here, so the experiment cannot
   establish how feedback behaves when a model genuinely stops predicting
   progress.

## Candidate for the next test

Use a merit-order price and a linear angle estimate from the real-power
Jacobian at flat voltage; after the first point use the median marginal
generator cost at the preceding dispatch. Use the sparse loss factor and
a fixed ±0.256 pu box on each real and imaginary voltage increment, step
to the returned voltage, then recheck the full physics. Eight total
convex attempts maximum. At questionable initial guesses, screen and
halve the deviation from the angle anchor on a flag or a confirmed
initial tangent infeasibility, at most four times. Do not silently accept
or retry unrelated solver errors. The numbers are lab settings, not
recommended defaults for all networks.

| Ordinary angle start | Calls | Correction wall (ms) | Archived IPOPT (ms) |
|---|---:|---:|---:|
| Case9 ramp / valley | 3 / 3 | 133 / 118 | 72 / 40 |
| Tree9 ramp / valley | 3 / 3 | 115 / 112 | 39 / 36 |
| Case14 ramp / valley | 4 / 4 | 206 / 178 | 67 / 64 |
| Case30 ramp / valley | 4 / 3 | 244 / 169 | 135 / 125 |

All eight passed with no prior OPF solve. Six final subproblems returned
Solved; Case14 and Case30 valley returned AlmostSolved. Maximum absolute
cost difference vs IPOPT: 0.00000174%. Maximum deviations: 0.00253 MW
generator P, 0.000118 MW battery P, 0.000118 MWh SoC. The tiny negative
cost differences are consistent with residual slack. No claim of better
optima. Largest separation from the numerical relaxation objective:
0.844%. This is not a checked primal-dual certificate.

Median paired wall ratio 2.85× IPOPT, including initialization and
auditing. In a separate 0.064 pu comparison, CVXPY parameter reuse
reduced median per-case time from 181 to 77 ms with preparation off,
but all those subproblems had degraded solver status. The IPOPT
reference consists of historical single trials, not simultaneous
benchmarks. No new IPOPT or splitting run.

## Arizona changes the scale

[The GridSFM week](../../gridsfm_arizona/WEEK_RESULTS.md) solved a
730-bus, 12-battery, 168-hour AC problem in 388.85 s. On that static
network the sparse loss Gram matched the conductance operator within
2.28e−13. The factor has 5,424 nonzeros per hour, or 911,232 if repeated
168 times, versus a dense upper bound of 358 million entries. This is
not an RSS or runtime projection. Dense QR screening should not be
copied over blindly either.

The current price rule is fixture-specific. The 28 zero-cost generators
and 12 separately priced batteries would wipe out a naïve all-row
median. Define a price from conventional units, retain separate
battery costs, hourly solar limits, raw branch angles and the signed
interface, and verify the original Arizona audit. First try a separately
authorized, matched **one-day** comparison including per-phase times,
memory, and cost error. A $333 difference in a $22M week makes cost
accuracy consequential. No Arizona optimization was run here.

## Evidence

[Lab notebook](LAB_NOTES.md) records the order, hypotheses, units,
negative results and changes of plan. [Main table](guard.csv) uses
batch=guard, mode=fixed, draw=−1 for the eight rows above.
[Matched resizing replay](wide.csv) counts shared calls. From the
repository root, with the raw ignored results present and the four
single-thread settings in the notebook, run
`uv run --extra dev python -m experiments.opf_splitting.trust.check_tables`
to regenerate and compare nine tables without optimization.
[Figure code](plot.py) reads only the compact tables.
