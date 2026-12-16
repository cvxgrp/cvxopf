# Trust-region follow-up — 2026-12-11

## 22:49 PST — scope and first comparison, before new solves

One hour, in this checkout, local exploratory work only. Use the same
eight 3-hour synthetic fixtures, original physical acceptance, IPOPT
references, and 10/20/50/100 archived minimum-gap starts in
[early_001](../early/LAB_NOTES.md). No new splitting or IPOPT. No
production code, AC tolerance or device/economic model changes. The aim
is a usable feasible, economical point, not a global optimum certificate.
A new algorithm or post-hoc finding is labeled separately, not mixed into
the [earlier experiment](../adaptive/LAB_NOTES.md). Use predeclared
controls, not best-of-many reporting. Serial CLARABEL only, one numerical
thread. No long-lived service, jobs in small batches in the foreground.

1. **trust_001**: fixed 0.032 pu, exactly the earlier proximity model,
   all 32 starts, first nonlinear AC/service pass or three returned
   updates; stop on subproblem rejection. Is this enough to rescue the
   three Case30 ramp points without losing prior successes? Compare
   against archived fixed 0.016, and reconstruct an expansion policy
   starting at 0.016 then retrying a failed first linearization once at
   0.032 with unchanged origin. No new replays of identical updates.
   Count each failed call. The earlier lower bounds are necessary, not
   estimates of the smallest feasible radii.
2. Diagnose any remaining misses from the actual constraints. If the
   initial tangent still fails or is limiting, distinguish minimum box
   size from poor subsequent convergence. Limit testing of very wide
   steps to diagnostics. If restoration succeeds, check economically
   meaningful errors, not only residuals.
3. Assess whether an adaptive rule earns its overhead in **total**
   charged calls and wall time. Include a simpler fixed-radius control,
   and test earlier handoff if the archived inputs support it. Freeze
   each follow-up before seeing its results. Stop with the strongest
   verified evidence, not a production recommendation from eight cases.

Each numerical batch has an immutable setup, one file per evaluation,
and an exclusive in-flight marker. Existing complete trials survive
restart. Stop with Ctrl-C; inspect interrupted markers, do not retry
them blindly. Resume only intact sets with matching config and source.
Per-run commands and qualifications below. Raw evidence belongs in
`../results/`. New correction wall includes fresh model, initial check,
all builds, solves, steps and final audit; historical prefix wall is
added exactly once to estimate total wall. Excludes import/disk/report
overhead. Each non-solving replay reconstructs physical acceptance and
costs. Use the existing `uv run --extra dev` project environment and set
OPENBLAS_NUM_THREADS, VECLIB_MAXIMUM_THREADS, OMP_NUM_THREADS and
RAYON_NUM_THREADS all to 1 before invoking Python.

### 22:51 — launch gate

Baseline non-solving replay: 40 passed, one historical solve deselected.
Rehearsal: two tests passed, including rejection of source/config drift,
no re-execution after publication, interruption marker, and three-update
cap. The original AC and solver conditions are unchanged. Run from repo
root as `uv run --extra dev python -m experiments.opf_splitting.trust.fixed trust_001`
(after setting the four thread counts above). Append `--resume` only
with no partial marker. The available 0.064 code path is reserved, not
part of this comparison.

## 22:51 — trust_001 observations; minimum-radius question

Starting at 0.032 pu returned exactly **29/32** physical passes, still
missing Case30 ramp at 10/20/50 calls. 42 local solves, native 26 Solved,
13 AlmostSolved, 3 PrimalInfeasible. Total new correction wall 1.950 s.
A 0.016→0.032 continuation would charge three more solves beyond wide16
and rescue none. No claims of AC infeasibility.

**radius_001**: before increasing the ceiling again, replace only the
four rectangular box faces by ±r and minimize r on each first tangent
problem. Run on all 32 starts to check how specific the obstruction is
to Case30 and whether the cheap lower bound tracks actual step size.
Each is one fresh SOCP, no proximity term, all three hours including
no shedding, reference, thermal, device and terminal constraints.
Do not advance any of these dispatches. Rebuild the affine product and
audit it independently. A returned tangent point gives an estimated
upper bound subject to numerical error. Keep the native residuals/gaps
and the earlier analytical lower bounds; don't treat solver status or a
bare dual objective as proof of exclusion. The only intended policy
change in this diagnostic is measuring a geometric quantity, not solving
a different AC system. No correction or pressure to pass the AC audit.

### 22:54 — dual check and execution

For the radius-only objective the unscaled canonical program is linear:
minimize cᵀx with Ax+s=b, s in zero/nonnegative/SOC blocks. The archived
coordinates and row scalings restore z, and the checker puts each
non-equality multiplier in its dual cone (scalar or Lorentz).
Use −bᵀz − 1000‖c + Aᵀz‖₁ − 1e−9 as a numerical lower bound clipped to
[0,1]. This follows by weak duality for the subset r≤1: all voltage
increments are then bounded by 1, the starts have |V|<2, products and
squared voltages are affine in those increments, and device coordinates
are bounded by their ratings (generation maxima ≤332.4 in engineering
units, smaller per-unit; storage capacity 40). No auxiliary variables:
185, 179, 332 and 635 canonical columns including r on the four networks,
equal to counts in the source model. A larger minimum already exceeds the
clipped bound. This is a floating-point check, not interval arithmetic.
Verify first-step balance and device constraints numerically from the
affine products, omitting only the rank cone deliberately replaced by
tangency. Run `uv run --extra dev python -m experiments.opf_splitting.trust.radius radius_001`.

### 22:55 — first geometry result, before testing the next ceiling

The 32 radius trials returned tangent-checkable points. Case30 ramp
10/20/50/100 returned radii 0.041792/0.040941/0.033247/0.011571, all
AlmostSolved. Charging every stationarity error at 1000 was unnecessarily
weak: in the 10-call case 3.579697e−5 of the total 3.579707e−5 1-norm
was on r alone. Normalize the **saved dual** by a positive scalar that
cancels its radius stationarity error, then reapply the same cone and
error checks. No re-solve. The resulting lower bounds of 0.041743,
0.040937, 0.033243 exclude 0.032 in all three cases. This report-only
improvement is a posteriori, not the original bound saved in radius_001.

**trust_002**: use fixed 0.064 on all 32 starts since that's the next
doubling that gives room for each first step. Keep three updates and
the identical gate. Predeclare analysis of the 0.016→0.032→0.064
ladder on the same inputs with each failed call charged. No larger box
until the observed obstruction is understood.
`uv run --extra dev python -m experiments.opf_splitting.trust.fixed trust_002`.

### 22:55 — 0.064 changed the result

All 32 trial endpoints passed the original nonlinear audit in at most
three updates (48 calls: 36 Solved, 12 AlmostSolved; total correction
2.191 s). All four Case30 ramp trials took three. Their cost premiums vs
the saved direct IPOPT solutions are +1.09750%, +0.77773%, +0.58217%,
+0.68473% in increasing budget order, NOT monotone. The median across
all eight is +0.05708%, +0.01705%, +0.000686%, +0.0000695%.
At 10 calls the common support changed: three previously missed profiles
and Case30 ramp now contribute to that median, so don't compare earlier
published medians as eight-way results. Case30 ramp reactive residual
at 10: 0.896 → 0.01427 → 0.0000323 MVAr. The new working ceiling can
move generator power 17.35 MW in that trial and 19.12 MW at 20. A local
movement correction is not automatically economical.

## 22:56 — zero-proximal-call control (seed_001)

The original archives only saved a full dispatch at the selected proximal
call, not at the SOCP relaxation. Reconstruct the latter once per fixture:
identical fixture, construction, default prepared CLARABEL solve and
forest recovery as NetworkOracle, no splitting. Match all four recorded
seed voltage-product hashes, input hash, status and objective
(abs difference ≤1e−7) before treating it as the same initializer.
The old device hash is unavailable, so this is a fresh dispatch and
not byte-level reproduction of missing data. Preserve relaxed products
and the recovered point separately, including any non-exact products;
check AC physics on the **actual voltage**. Pay for the fresh SOCP
including extraction and voltage recovery. Apply unchanged wide64
proximity (up to three calls) and compare with 10/20/50/100.
No status substitutions, tuning, new scenarios, proximal or IPOPT calls.
If recovery or binding fails, record it and stop matched downstream use.
`uv run --extra dev python -m experiments.opf_splitting.trust.seed seed_001`.

### 22:57 — all eight seed identities matched

All eight relaxation checks passed. No forest-recovered dispatch was
AC-feasible, and no original product recovery was exact. The maximum
nodal P mismatches range from 0.228 MW (tree9 ramp) to 110.43 MW
(Case14 valley). Seed times span 36–55 ms from fixture creation through
forest recovery, excluding the later independent replay. Proceed with
`uv run --extra dev python -m experiments.opf_splitting.trust.seed trust_003`
for the predeclared 0-call proximity control, radius 0.064 pu.

### 22:58 — zero-call result and extension

7/8 within 3 calls (22 solves total); the lone miss is **0.000109788**
MVAr at the Case30 ramp against the unchanged 0.000100 threshold, not a
subproblem failure. P and Q maxima fell from 1.358/3.223 to 0.030/0.214
to within tolerance except Q. On seven accepted cases the median
premium is 0.21905%, worst 0.710815%. Report one separately charged
fourth step on that miss only (**trust_004**), never rewrite trust_003.
Keep the 0.064 radius and initial objective anchor from the SOCP seed.
Include one new setup and the audit, report cumulative elapsed cost.
The premium matters even when feasible; next isolate the effect of
following original generation/storage economics.

### 22:58 — fourth call

The additional step passed (Q residual 1.84e−7 MVAr, 93.4 ms including
the fresh setup). Cost 1530.07446, +0.61415% over IPOPT, reconstructed
wall 2.45× direct including the retry. This gives a 0/10/20/50/100
proximity control at **four charged updates**, without rewriting any
earlier budget. The zero-splitting path required 23 calls for all eight.
`uv run --extra dev python -m experiments.opf_splitting.trust.fourth trust_004`.

## 22:59 — econ_001, objective and trust metric (before execution)

All eight can be repaired with or without splitting. Does the **step
criterion** explain the remaining economic gap? Same 40 starts (0 +
four old budgets), two policies, rotate order within each pair. No use
of the IPOPT reference to tune, stop or select anything. Keep the same
hard 0.064 pu rectangular box, reference, terminal, device, thermal,
no-shed and exact nonlinear audits. Do not claim an improved optimizer
just because the tangent objective is low.

- **economic**: minimize the original convex operating cost subject
  to first-order voltage-product physics. This can underestimate the
  cost of a step. In particular, the tangency equations omit
  Re(dᴴ Y d) × baseMVA MW of total active injection in each hour.
- **loss**: use the same economic model plus a trust penalty for
  precisely this omitted total loss, priced at the median marginal
  generator cost at the current center in that hour (using the six
  or fewer native quadratic curves). Keep the time factor. The
  Hermitian part of Y is PSD up to roundoff on these cases; reject
  material negative eigenvalues. This penalty is only in subproblem
  choice. It is a proxy for the next correction cost, not an exact
  system price or a change to final objective accounting. It vanishes
  to first order at zero step. It need not control reactive power,
  voltage or individual congestion in weak directions.

Use three updates for direct pairing, inspect ≤4 and ≤8 for convergence
and plateau behavior. Stop at the **first** nonlinear audit pass or a
solver/usable-primal failure, maximum eight; recenter at every returned
miss. Each call charged, unchanged CLARABEL settings. Retain native
diagnostics, original costs, model values, actual displacement, omitted
loss and AC residuals by step. Compare all failures, not just common
successes. A future acceptance or shrink rule belongs in its own run.
This is sequential convex approximation; neither surrogate alone is
an AC solution. Timings are descriptive single observations.
`uv run --extra dev python -m experiments.opf_splitting.trust.economics econ_001`.

### 23:01 — econ_001 outcome

The two policies separated sharply. Economic cost alone passed 5/40
(only tree9 ramp at each start), 33 misses at eight, two solver errors
(InsufficientProgress and NumericalError); 278 calls. Pricing the omitted
loss passed **40/40** in 94 calls (84 Solved, 10 AlmostSolved). At zero
proximal calls the updates were 2/2/2/2/3/3/5/3 by Case9/tree9/Case14/
Case30 ramp/valley respectively. All eight total objectives differed
from IPOPT by less than 0.0000021 percent. These tiny negative differences
are within numerical noise, not better optima. Median paired end-to-end
time 2.92× IPOPT, including the SOCP seed. This warrants verification
of the actual schedules and a control on the role of splitting and
the specific trust metric, not yet a performance claim.

## 23:02 — isolate the mechanism (metric_001, before new trials)

Test trace-matched generic quadratic penalties vs the loss metric.
The real 2n×2n rectangular matrix G is the Hermitian conductance form
so dᵀGd measures exactly the active loss omitted from the tangent. Fix
the same per-hour price and base as econ_001. Compare:

- isotropic: tr(G)/(2n) I;
- diagonal: diag(diag(G)), retaining bus weights but no cross terms;
- half and double the full G. These test curvature sensitivity without
  searching for the best scalar. Compare against the archived 0 and 1.

Same 40 starts, 4 treatments in rotating order, 8-update cap, 0.064 pu
box, first original audit pass, retain failures. Pooled counts and the
zero-proximal arm will be reported separately. No additional seeds,
no IPOPT, no cherry-picking by topology. The question is how much
structure contributes beyond generic quadratic damping.
`uv run --extra dev python -m experiments.opf_splitting.trust.metric metric_001`.

### 23:04 — metric_001 observations

| Trust penalty | Pass ≤3 | ≤4 | ≤8 | 0-call passes at 8 | Charged steps |
|---|---:|---:|---:|---:|---:|
| none | 5 | 5 | 5 | 1/8 | 278 |
| isotropic | 23 | 23 | 24 | 4/8 | 168 |
| diagonal | 21 | 22 | 24 | 4/8 | 184 |
| half loss | 12 | 12 | 12 | 4/8 | 242 |
| loss | 35 | 39 | 40 | 8/8 | 94 |
| double loss | 21 | 23 | 40 | 8/8 | 146 |

Ablation supports retaining network cross terms with appropriately sized
curvature on these examples. Not an optimal price calibration. The simpler
two generic choices both missed every Case30 start. A 0.064 box binds in
just 5 of 94 loss steps; for unpriced economics it binds far more often.

## 23:04 — feedback_001: separate resizing from rejection

Same 40 starts, same 0.064 maximum, first exact pass, at most 8
charged attempts including rejections. Pair economic and loss models
with two causal rules, 160 trials in rotating order. Compare fixed
controls from econ_001. Stop on any unusable tangent solve; only
corroborated primal infeasibility after a shrink permits expansion.

Let V be max physical residual divided by its original tolerance,
including no-shedding and absolute ENS. For a miss form
ρ=(V(center)−V(actual))/(V(center)−V(tangent)), where the denominator
uses the same dispatch, the affine products and no edge rank cone.
This is a *feasibility* ratio, not a reduction ratio on economic cost.
If predicted reduction is nonpositive, classify as poor. Always
perform at least one step (like fixed), including from already accepted
starts; a trial pass takes precedence. No first-step fallback to the
original center, even if it was already feasible. Score original starts
separately. Poor means ρ<0.25. Good means ρ>0.75 and step at least
80% of current radius; grow good steps by ×2 up to 0.064.

- **resize**: accept every returned step as next center. On poor
  agreement use half the smaller of current radius and actual step
  norm, floor 1e−6.
- **reject**: same scaling but retain center for a poor miss. Never
  immediately return to the rejected radius. Track rejected upper and
  infeasible lower radii at this center; if a shrink is infeasible, try
  their midpoint. Before any rejection at this center, double an
  infeasible reduced radius up to the cap. Stop if no open interval.

Charge all steps. Distinguish a tiny inexact tangent from a returned
infeasible AC point. Record full executed radii, ratio, center and
decisions. No acceptance on residual improvement alone. Compare
per-cost differences and check oscillation via cosines of successive
voltage changes. Only what was available to each step can drive policy.
`uv run --extra dev python -m experiments.opf_splitting.trust.feedback feedback_001`.

### 23:06 — feedback outcome

| Policy | ≤3 | ≤4 | ≤8 | Calls |
|---|---:|---:|---:|---:|
| fixed economic | 5 | 5 | 5 | 278 |
| resize economic | 5 | 5 | 5 | 281 |
| reject economic | 5 | 5 | 6 | 276 |
| fixed loss | 35 | 39 | 40 | 94 |
| resize loss | 35 | 39 | 40 | 94 |
| reject loss | 30 | 34 | 37 | 121 |

Resize alone neither fixed the economic-only iterations nor helped
the loss-priced updates. The latter shrank only five times. Rejection
lost three Case14 successes, including ramp at 100: the overshoot to
1,113 tolerance units would have been followed by a step to 0.29; the
rejecting policy stayed at the old center, spent three attempts reducing
the box and never reached acceptance in eight. This is a specific
feasibility-ratio filter on infeasible centers, not an indictment of
all trust-region methods. Retain the fixed maximum and current-price
loss metric as the control.

### 23:07 — retrospective check of a simple convergence model

The last two available moves on the half-price and double-price arms
look like a two-cycle and linear contraction respectively. In a free,
constant-price direction where active loss supplies all reduced
curvature, write true quadratic as a + bᵀv + λ vᵀGv. Its tangent with
an α λ dᵀGd penalty gives d = −(v−v*)/α on a positive-curvature mode.
Thus Δv_next ≈ (1 − 1/α) Δv, predicting −1, 0 and +0.5 for α=½,1,2.
This is NOT a convergence theorem for constrained AC. Compare signed
projection gain Re⟨previous,current⟩/‖previous‖², cosine and norm ratio.
Use the last two available moves for records with ≥3 returned steps;
also report a common population at steps 2→3. No unobserved steps
imputed after acceptance; acknowledge selection and different centers.
This interpretation was suggested by the observed dynamics.

### 23:08 — checked interaction

See [sensitivity.csv](sensitivity.csv), regenerated by
`python -m experiments.opf_splitting.trust.sensitivity`. After verifying
the 400 recorded paths including 160 feedback trials, last-pair median
projected gains are −1.0011 (half, n=28), −0.0107 (full, n=14), +0.4853
(double, n=24); plain economic −1.0000 (n=34), isotropic +0.9097
(n=19), diagonal +0.8331 (n=24). This late-pair comparison is selected.
On 14 shared starts at steps 2→3, medians are −0.556, −0.0107 and
+0.154. Direction and strong full-price contraction persist, but the
numerical coincidence is weaker during the transient.

## 23:09 — cold_001: remove the relaxed solve (predeclared)

Can we start directly from fixture data? Pair 3 voltage starts and
2 radius rules on all eight examples. The economic loss correction still
uses the full device, branch, terminal and service equations. Only
initialization differs. No fabricated device schedule as a solved point.

1. Flat 1 pu, zero phase.
2. Unit voltage with angles from the flat-voltage P-vs-angle Jacobian
   (one reduced linear system per hour, zero reference increment).
3. Archived seed_001 forest voltage with SOCP wall charged; on this arm
   use the **same price estimator** as the other two to isolate voltage.

Initial price via common-price quadratic merit order, clipping generator
limits to serve load minus full available ND and mean storage power
required by the hard endpoints. This ignores losses, congestion,
reactive and instantaneous battery feasibility and is only an initializer.
Charge all work, even if the relaxation is not used. Subsequent steps
use the earlier price rule. Economic correction only, ≤8 calls.
A. Fixed 0.064; B. start at 0.064, double on first-tangent native and
CVXPY infeasibility up to 0.256, retain the wider box until a primal,
then return to 0.064. Permit the same backoff on later infeasibilities.
No expansion for inaccurate solver failure. Retain every rejection.
Avoid duplicate identical numerics: follow B and report A separately at
the first failed attempt from the shared path (before B diverges).
Report physical passes at ≤3/4/8 calls, objective and one-shot wall.
Compare to the separately archived SOCP/own-price control; do not
conflate price sourcing or include analysis in timing.
`uv run --extra dev python -m experiments.opf_splitting.trust.cold cold_001`.

### 23:11 — angle works without SOCP

8/8 predictor tests against independent centered differences of AC
injection. Flat reached 6/8 (39 calls); Case9 and tree9 needed
first-step expansion, both Case30 hit InsufficientProgress so no
expansion was allowed. The angle estimate passed 8/8 in 31 calls with
no retries (all in ≤4); forest at the common price passed 8/8 in 22
(≤5). Worst absolute cost delta for the angle start 1.17e−6 **percent**.
Paired wall ratios to the direct IPOPT control: median 2.80× (angle)
and 2.88× (forest, seed charged). The angle predictor therefore
provides an all-eight trial path with no relaxed optimization, no
splitting, and no nonlinear solver. It still uses **conic** tangent
subproblems. No implication that SOCP initialization is generally
unnecessary.

## 23:12 — reuse_001: where does the time go?

Constrain the timing work to this angle-start, fixed 0.064, current-price
loss algorithm. No change to objective or acceptance. The original
prepared path explicitly uses fresh canonicalization without DPP; it
uses normalized device cones and exact fixed-coordinate handling, no
joint5 for these fixtures. Introduce a *different, declared* numerical
control: CVXOPF default disabled preparation, **same physical inputs**.
Do not present this as a speedup from caching alone.

Three one-shot trials per fixture in rotating order. Each constructs its
own fresh fixture and OPF model; no bundled cost sharing. Represent the
voltage-product tangent using parameters for x,y, |V|², edge products
and sqrt(price × base × Δt); set products in NumPy, preserving the
tangent exactly. Construct one conductance factorization per trial.
Use public `build.solve()` on each new OPFBuild with unchanged tight
CLARABEL options, no warm start. Compare:

1. prepared, refreshing the canonicalization automatically;
2. default numerical path, forcing fresh canonicalization (ignore DPP);
3. default, enforce DPP and reuse the parameterized graph across steps.

Count all attempts, cap eight, stop on first physical pass, no retries.
Charge one-time build, angle estimate, construction/compilation, updates,
all solver calls and exact physical/cost checks, extraction and final
return. Keep native diagnostics if exposed; no invented stats. Measure
build/bind/solve/audit separately. Compare physical service, setpoints,
economic cost and same-budget acceptance before interpreting timings.
No claim of backend performance from one shot. A failed unprepared
comparison is a result, not grounds for a looser tolerance.
`uv run --extra dev python -m experiments.opf_splitting.trust.reuse reuse_001`.

### 23:17 — reuse_001, a real tradeoff

24/24 physical passes, 31/33/32 correction calls for prepared / fresh /
reuse. Medians 167.2 / 173.9 / 80.3 ms with fixture and graph included;
median paired ratios to recorded IPOPT 2.95 / 2.66 / 1.27. Subsequent
compiles cost 31.2 vs **0.354 ms** (fresh/reuse); first compile 33 vs 40
ms. The fresh/reuse comparison is not an identical floating-point path:
tree9 valley took 6 vs 4 and Case30 ramp took 4 vs 5. All 65 unprepared
solves reported optimal_inaccurate, vs 2/31 prepared; maximum absolute
cost difference to IPOPT 0.0000365% vs 0.00000117% prepared. These are
AC passes, not claims that CLARABEL reached its requested tolerances.
Graph-only regression checks passed (4; after correcting test import).
The local lab does not alter the project's prepared solve path.

Cross-check on the previous trajectory analysis: only accepted motion
enters the feedback estimate. All five nominal grow requests for resize-loss
were already at cap; five shrinks. In resize-economic, Case30 ramp at 100
proximal calls, attempt 6, also failed the tangent check (predicted 38.94
normalized tolerance units vs 10727.77 actual); not a physical pass.
The previous replay's failure vocabulary was specific to that batch.

## 23:18 — numerical representation control before speed repeats

Unprepared reuse is faster but 32/32 subproblems had degraded status.
Our AC correction requires exactly zero shed, even in the original setup.
Does the gratuitous 10,000 per MWh cost of an identically zero variable
or the redundant load box affect this? **service_001**, 8 angle starts ×
2 new representations, compared with the existing reuse_001 reuse path:
(i) drop only the zero cost in the *tangent* objective; keep its equality
and box. (ii) Substitute zero by building nonsheddable loads, retaining
exact demands. No new solver settings. Bind original full economics and
audit at every update; in (ii) recover the eliminated fraction as exact
zeros and **charge** the extra reference build for original-model audit.
The loss surrogate must equal physical cost minus any tiny numerical
shedding charge plus priced omitted MW. Count even marginal statuses.
Use the unchanged 0.064 trust box, 8-call cap and stopping rules from
reuse_001. No rerunning past seeds. Command suffix: service service_001.

### 23:19 — service_001 observations

Each substitution passed all 8 AC gates in 31 steps, but **0/62**
subproblems returned plain optimal. Worst absolute difference to IPOPT
in percentage cost and Pg: 0.00000233% and 0.000627 MW without the
zero cost; 0.0000254% and 0.000773 MW without the variables. Compare
reuse: 0.00000728% and 0.000582 MW. Keeping the unmodified economics
and prepared path is still the cleaner choice for the next solver
experiments. No support for dropping the load terms as a solver cure.

## 23:20 — how much safeguard do we need? Before box_001

Angle initialization hit a 0.064 face on every first update and on one
second update (tree9 ramp). Run matched *prepared* economic steps with
radii **0.032, 0.128 and no rectangular step bound** on all eight
angle starts. Reference cold_001/angle = .064 (no expansions used on
these eight). Keep the actual node voltage, both terminal, device, SoC,
service, and reference constraints. Omit only the 4 update bounds for
unboxed. Keep eight calls maximum and stop at first exact AC pass or
solver failure. No rescue on this grid: compare calls, misses, objective,
clipping, max step, voltage error/thermal burden and total time. An
unboxed win in a small local basin says nothing yet about global safety.
Run: box box_001.

### 23:21 — box_001

| Angle step bound, pu | AC passes | Calls (failed calls included) |
|---|---:|---:|
| 0.032 | 6/8 | 31 |
| 0.064 (cold_001) | 8/8 | 31 |
| 0.128 | 8/8 | 27 |
| None | 8/8 | 27 |

Case30 ramp and tree9 ramp first tangents reported PrimalInfeasible at
0.032; both have accepted physical solutions. Maximum observed unboxed
coordinate step 0.1377852 pu. All eight unboxed *final* steps returned
native Solved. On this local basin, pricing the missing second-order term
works without a box. This does not establish that changing the trust box
is unnecessary when the initializer is less accurate.

### 23:22 — non-solving replay

`uv run --extra dev python -m experiments.opf_splitting.trust.replay_cold`
reconstructed all 88 paths (cold/reuse/service/box), including 4 rejected
cases. Verified manifests, clocks, call order, first prices, angle/flat/
recovery seeds, limits, and each returned physical audit; cross-checked
P/Q, both branch ends, costs, ENS and loss terms directly from MATPOWER
case tables. [cold.csv](cold.csv) reports physical objective and paired
differences only on passes. setup + step clock excludes reporting. The two
prepared angle .064 implementations reproduce the same economics.

## 23:23 — start sensitivity, before stress_001

Is the trust *box* useful beyond the local basin? Hold every device,
profile, objective, acceptance test and solver setting fixed; perturb
initial voltage only. Matched flat and two deterministic random starts,
same sign pattern at two scales for each topology; do not treat these
as independent operating scenarios. Add centered uniform magnitude and
angle errors of up to 0.04 pu/0.08 rad or 0.10 pu/0.20 rad to the angle
estimate, keeping reference angle fixed. The initial guesses need not
satisfy the voltage bounds. Same merit-order first price. For each,
try (a) no box and (b) 0.128 pu, double to 0.256 then 0.512 only after
native infeasibility, recenter at 0.128. Eight *total* attempts, first
pass ends, no restart or selection across variants. Count non-infeasibility
solver rejections separately. 8 × 3 × 2 new paths maximum. Purpose:
diagnose mechanisms, not propose randomized starting points. Commands
below use the same module prefix and thread settings: stress stress_001.

### 23:24 — stress_001

| Initial | No box pass / calls | Expand pass / calls |
|---|---:|---:|
| Flat | 8/8, 32 | 7/8, 33 |
| Mild | 6/8, 26 | 6/8, 30 |
| Strong | 4/8, 20 | 4/8, 34 |

Case30 both and Case14 strong give PrimalInfeasible at the first
tangent **even with no trust box**. Doubling cannot fix this. Case30
valley flat at 0.128 produced InsufficientProgress; no retry. The open
policy recovered all flat starts. This isolates center quality from
trust radius. These are starting point stress tests, not 24 new cases.

A parallel independent [stationarity check](STATIONARITY.md) (no solves)
tested the exact AC derivatives against centered differences and checked
139 accepted endpoints. Median sign-correct normalized residual from
matched SOCP starts: 2.64e−6 for priced correction vs 0.408 for proximity
including the fourth step. Sensitivity to active-face threshold is real,
especially without numerical preparation. Do not infer solver ranking,
global optimality, or a new acceptance condition.

## 23:24 — timing_001 preregistration

Repeat reuse_001 in one serial process. All 6 permutations of the three
compilation treatments *per case*, 8 cases, 144 fresh trials. Rotate case
order between sweeps. Retain the first trial and all outliers. No warmed
parameters or prior dispatch carried between trials. Report median per-case
times and ratio of those medians; show cross-case median, first/late
compilation, incidence of changed stops, and all physical outcomes. The
IPOPT results are still historical single trials, not a paired speed trial.
No new IPOPT or proximal solves. Command: timing timing_001.

### 23:25 — timing_001

All 144 passed; counts 186 prepared / 198 fresh / 192 reuse. Across
eight per-case medians: 172.9 / 180.9 / 77.2 ms; median fresh/reuse
ratio **2.22** (range 1.45–3.59). Reuse median ratio to earlier
single IPOPT records 1.345× (0.94–1.80); only one below 1. Accuracy
and call counts must travel with these timing numbers.

## 23:25 — restore_001 before running, only the six open misses

Require the immutable open stress_001 result to show first unboxed
PrimalInfeasible. Retain and charge that call. Compare two independent
responses, seven further calls maximum (eight total). Once recovered,
continue the same unboxed loss-priced correction with original AC gate.

* **Blend**: halve the rectangular error toward the cheap merit-angle
  initializer each time the first tangent remains infeasible. No use of
  any solution to construct this initializer. No other intervention.
* **Elastic**: after each infeasible tangent, try one minimization of
  squared nodal P/Q *tangent* violations (per unit) plus the squared
  rectangular voltage movement. Keep all other original hard constraints,
  including both thermal ends, voltage-product tangent, terminal charge
  and full service. This is a restoration step, never a returned AC
  dispatch; record even if it accidentally passes. Retry the original
  unboxed tangent at that voltage with merit price. No step chosen by
  looking at the IPOPT or other control solution. Hard solver failure
  other than native primal infeasibility ends the trial.
* As a simpler reference, combine the observed failed first-call time
  with the existing box_001 open trajectory from the angle initializer.
  Label this as a **reconstructed reset**, charging both setups; no
  redundant solve. Arbitrary voltage perturbations are not data.

Command: restore restore_001. Compare attempts, costs, status, and
time including failures; isolate thermal vs nodal issues if needed.

### 23:27 — restoration and a scale check

First non-solving test corrected a CVXPY equality type check before
launch. Blend rescued 6/6 in 31 total calls including the 6 previously
charged failures (5,5,5,6,4,6). Elastic rescued both Case14 starts,
but all four Case30 elastic problems again reported PrimalInfeasible,
even though nodal equalities had been removed. No successful fallback
was appended to these records. No new dispatch is accepted on relaxed
physics. Investigate which hard constraint prevents recovery.

Owner pointed to cvxopf-discuss and
[Arizona weekly record](../../gridsfm_arizona/WEEK_RESULTS.md): 730 buses,
1,356 branches, 12 batteries, 168 hours, 2,251,884 variables, 3,194,148
constraints in the reported AC graph. Baseline 58 IPOPT iterations,
388.85 s worker wall, 7.44 GiB sampled peak. Keep that study strictly
read-only. No new Arizona optimization or week assembly. Compare static
network algebra only. Dense rectangular factor can imply up to
1,460² × 168 = 358,108,800 coefficients for a block lift. This is a
structural upper bound, **not measured RSS** or actual nonzeros.

## 23:27 — sparse loss metric (before execution)

Use exact physical branch incidence with complex from-tap: sum over
branches of g |dV_from / tap - dV_to|² plus real bus shunt terms in
p.u. Cross-check the sparse factor's full Gram against the Hermitian
part of Y, including phase shifters, parallel branches, openings and
nonzero shunts in tests. On the existing Arizona static inputs, check
the Gram, nonzero counts, and independent losses for a small number of
deterministic probes only. Do not touch any live run. Validate numerical
substitution only on the same eight synthetic 3-hour examples.
Prepared 0.064, .128 and unboxed angle starts; compare against cold_001
and box_001 prepared controls. Hold audits and tolerances fixed. No
interpretation of small CPU differences as a large-system speedup.
Command: sparse_loss sparse_001.

### 23:29 — Arizona static algebra (read only)

`python -m experiments.opf_splitting.trust.arizona_scale` on the verified
16h Arizona input SHA-256
`708b754fe4e52ff50cf7dd7dae1d8274740cf816eeedb43abb20988f817d6965`
plus reconstructed reactors. Full complex Gram max absolute difference
2.27e−13. Three 0.01-scale probe directions vs direct terminal/shunt
sums: max absolute difference 3.64e−12 MW. Sparse real factor shape
2712×1460, 5424 nonzeros per interval, 911,232 for 168 independent
copies. Dense upper bound 358,108,800. These are coefficient counts, not
canonicalized KKT sizes, run-time or memory estimates. Nine algebra tests
also passed (including off-nominal taps and shifts, parallel branches,
shunts, outages, lossless edges and rejecting nonpassive data).

Transplant warning: 28/78 zero solar polynomials and 12 separately priced
batteries would zero out a naïve all-row median. Our quadratic-only
fixture estimator explicitly rejects this schema. The battery model uses
generator P/Q, not this lab's b/b_q; keep per-unit discharge costs, hourly
solar caps, signed interface, raw angle limits, both terminal limits and
the Arizona terminal/energy audit. The economic signal in the old week
was only ~$333 in $22M: subproblem status alone is not an accuracy gate.

### 23:30 — sparse_001

All **24/24** passed. Every path reproduced the corresponding dense
control's solve count (31/27/27). Of the 85 native solves, 77 Solved,
8 AlmostSolved. Maximum absolute differences to the dense implementation:
objective 1.141e−5 cost units, Pg 1.29e−5 MW, Qg 7.18e−5 MVAr, battery
2.06e−6 MW and voltage magnitude 1.34e−7 pu. These are paired physical
differences; loss price is never added to the reported economic cost.
Use sparse incidence going forward.

## 23:31 — a necessary local-model condition

Why did Case30 at the four perturbed starts fail even after removing
all nodal balances? Inspection of those cases led to this *post hoc*
edge bound. For a line with series admittance y, total charging B, tap
τ, let a = V_i/τ and b = V_j be the center. Write u,w,W for the
tangents of |a|², |b|² and a conj(b), r=|b|/|a|, φ=arg(a conj(b)).
The affine tangent lies exactly in
2 Re(exp(−jφ) W) = r u + w/r. Set m=min(u,w) and take the terminal
with this smaller squared magnitude. Then

    |m − W| ≥ (r + 1/r − 2 cos φ) m/2 = m |a−b|²/(2|a||b|).

Indeed, project W−m on exp(jφ) and use u,w≥m. The magnitude is the
same for the conjugate at the opposite terminal. At either terminal
|S| ≥ |y| |m−W| − |B|m/2 in pu, since charging is a shunt. Thus a
necessary lower bound on the larger terminal MVA is

    baseMVA × min(vmin_i²/|τ|², vmin_j²)
            × max(0, |y| |a−b|²/(2|a||b|) − |B|/2).

This is about the *first-order tangent*, NOT the original AC or SOCP
network. It does not imply AC infeasibility. Values below a rating
give no guarantee. Applicable to this MATPOWER split-charging model
and nonzero centers. Test against archived stress starts, attempts
after blending, and prior feasible tangents. Flag strictly >1+1e−6
of rating, report hindsight savings as a replay, no rerun. Avoid
charging solver time that is never saved: exclude diagnostic overhead
from hypothetical solve-count savings, not from an actual timed run.

Sharper version before coding: independent derivation gives the
convex combination λ=r²/(1+r²), h=λu+(1−λ)w. Projection of W−h
equals h |a−b|²/(2|a||b|) exactly. Triangle inequality on the
weighted terminal distances gives the same bound with
λu_min+(1−λ)w_min replacing min(u_min,w_min). Use this stronger
version (identical for 21–22); both are valid. No case labels used
to set a learned threshold.

### 23:32 — branch test and second separator (before Q test)

Three synthetic direction/terminal tests passed, including shifts, taps
and charging. On 24 stress_001/open first tangents, the four flagged
cases all failed (Case30, interval index 2). Terminal 21–22, 32 MVA:
min/rating = 1.0738/1.0908 for mild ramp/valley and 7.0181/7.0611
for strong. Neither Case14 failure was flagged. Do *not* extrapolate
from the sample selected to explain these cases.

Case14 elastic restoration had large signed reactive discrepancies.
Test an independent local separator, no new optimization: write
dV = V ⊙ (a + jθ). Tangent voltage limits bound a coordinatewise;
any weighted sum of active/reactive nodal injections annihilating
the angle Jacobian is bounded on that box. Project unit reactive
weights away from angle columns (also test active weights and a
centered signed P weighting canceling the Q sum). Compare the resulting
network interval with the support interval of the loads, generator
boxes and conservative outer boxes for inverter/battery capabilities.
Drop temporal coupling only to make the latter *larger*. Check rank,
annihilation error and strict interval separation. For diagnostics on
two failed starts also project the prior elastic discrepancy as a
weight — label this a posteriori. No new AC, DC or conic solve.

### 23:34 — interpretation and prospective stress replay

Projecting the all-Q direction off the angle Jacobian alone yielded
strict separation on both strong Case14 initial tangents: 94.33 and
107.15 in weighted injection units after normalizing the largest
weight to one. Not physical MVAr. Total active alone did not. The
posterior elastic directions also separated, but are not used below.
Case30 strong has both edge and injection obstructions. Screening
explains all six original failures only retrospectively.

**screen_001**, before new optimization. New random offsets only,
not new networks. Four replicates × two scales × four topologies ×
two profiles. Default_rng seed 14700 + 10 × replicate (0–3) + topology
index (case9, tree9, case14, case30); matched directions across profiles
and scales. Same 0.04/0.08 or 0.10/0.20 pu/rad perturbations of angle
start. Two treatments in alternating order:

- blind: solve the open tangent; halve error toward the merit-angle
  center only if the first linearization returns PrimalInfeasible;
- screen: before each such initial attempt, skip any center with
  terminal bound >1+1e−6 of rating or projected P, Q or centered Q
  interval gap >0.01 (weighted MW/MVAr units), then apply that same
  halving. Screening uses no solver information. Skip cap: after four
  halvings stop retrying if still infeasible. After first returned
  point use ordinary hard corrections only.

Use the sparse physical factor; same eight-solve cap/first pass and
prepared settings. Full timing for both arms including precheck. Retain
and cross-check paired attempted/skipped centers. Record false flags,
missed failures, solver class, calls, and final AC/economic quality.
No tuning on the held-out random draws. No Arizona solves; dense QR
for the local P/Q screen is not a proposed large-scale implementation.
This is a robustness probe, not a proposal to perturb cold starts.
Command: screen screen_001.

### 23:35 — preflight

8/8 Jacobian, device enclosure and reference checks passed. The first
launch stopped with FileExistsError before any trial because screen_001
belongs to an older experiment. No contents were changed. Use
**tangent_screen_001** for all references to the new screen above:
`python -m experiments.opf_splitting.trust.screen tangent_screen_001`.
Only the output-name guard changed before the first trial.

## 23:36 — tangent_screen_001 result; follow-up frozen before reruns

Both policies 48/64 physical passes. Blind: 276 solver calls, 36
PrimalInfeasible, 11.687 s. Screen: 255 calls, 15 PrimalInfeasible,
21 skips, 10.913 s (0.089 s screening). In each, all 16 Case30 starts
failed later with NumericalError (14) or InsufficientProgress (2).
Do not take a solver failure as evidence of a physical obstruction or
count it as an accepted path.

**retry_001**, a new diagnostic, no overwrite/relabel of screen results.
Matched restarts only at the 16 failed screen centers, preserving all
earlier costs and calls. Same prepared settings and objective. Factorial
comparison: sparse physical vs dense eigen, open vs ±.064 box for the
remaining corrections. Sparse/open serves as a fresh-build reproducibility
control. Stop at the first physical pass, solver failure, or eight
combined calls (including the already failed attempt). Do not use any
IPOPT solution to select a step. If factorization alone changes outcomes,
confirm exact equivalence of objectives separately before interpreting.
Command: retry retry_001.

### 23:37 — retry_001

All 16 sparse/open fresh builds reproduced numerical rejection. From
these exact centers, dense/open, sparse/0.064 and dense/0.064 each
passed 16/16, in 34 additional calls per arm; 50 prior paid calls.
Only two of the sixteen dense/open paths took a step >0.064 pu and
the maximum was 0.0748981. This cannot be interpreted as the box only
improving the *physical* step. Solver representation also matters.

## 23:37 — representation controls before running loose_001

Hold the same 16 failure-state inputs, budget, and sparse factor.
Rows fixed after rank-one linearization. Compare both a **0.256 pu**
and **1 pu** trust box, which should be irrelevant to the dense/open
optima above. Third control: open model with sparse loss-factor rows
permuted in reverse order. This only permutes the summed squares,
intentionally changing linear algebra. Keep all outcomes including
rejections. Does a nonbinding box change **numerical** reliability?
Command loose loose_001. The purpose is not to recommend a 1 pu step.

### 23:38 — loose_001 and a prospective adaptive comparison

Quarter (0.256) and unit (1.0) boxes: **16/16** each, 34 new calls
each. Largest step in each 0.0748981, far from a bound. Reversing
sparse rows alone: **0/16**. The additional inequalities affect this
solver even when nonbinding at the returned solution. Linear-system
conditioning is a hypothesis, not a demonstrated cause.

**guard_001**, before optimization. One practical follow-up on **new**
paired directions, not pooled with the previous 64. Eight ordinary merit
angle starts + replicates 4–7 of the previous generator at both scales
(64 additional guesses on the same eight problems). No historical primal
passed to the algorithm. Paired order alternates by case and trial. Same
sparse loss metric, prepared solves, guards and audits; first pass or
8 paid calls. Compare:

* **Fixed** step radius 0.256.
* **Adaptive** 0.128 initially. When radius is exhausted (≥80%) double
  up to 0.256; if step <25%, halve down to 0.016. After the second
  returned point and later, poor actual-to-predicted feasibility reduction
  (<0.25, or no predicted improvement) takes precedence and halves it;
  only grow on ≥0.75 or the first return. No returned step discarded.
  Retry an infeasible tangent at radius 0.256 once if narrower.

In both paths, screen first centers, blend on a flag or on first
PrimalInfeasible at full width, up to 4 halvings. No other fallback.
Only compare delivered economics on passes. No new network data,
no adaptation using reference answers. This is a heuristic, not a
convergence proof. Command: guard guard_001.

### 23:40 — guard_001 terminal

Both methods passed all 8 ordinary angle starts in 27 calls and all 64
fresh perturbations. Fixed vs adaptive on perturbations: **275 vs 303
calls**, **12.267 vs 13.403 seconds** total including preparation,
screening, missing steps and audit. Each skipped 14 bad centers. Native
231/29/15 vs 229/32/42 Solved/AlmostSolved/PrimalInfeasible on perturbations.
27 of 28 additional calls were first-order infeasibility. Prefer wide,
bounded motion over a finely resized box on these cases. This supports
the algorithm on starting points, not reliability on 72 networks.

Independent check of 734 calls (sparse, screen and retry): every 21
screened skip corresponded to a blind primal infeasibility; 10 edge
only, 3 injection only, 8 both. Minimum flagged edge ratio 1.114,
minimum positive projection gap 54.24, maximum annihilation error
2.12e−11. These are numerical witnesses, not exact interval proofs
in floating point (angle increments unconstrained). In nominal graph
tests, max Gram difference dense vs sparse 1.87e−14. All 16 sparse
retries matched native failure evidence aside from time.

### 23:42 — attribution check

Replay confirmed 144 paths, 632 paid calls. For the perturbed starts
both treatments used zero / one / two halvings on 43 / 13 / 8 cases.
All 27 extra native failures were at **initial** 0.128; at 0.256 on
the same center 12 then returned a point and 15 remained infeasible.
Those extra calls paid ~1.079 s out of ~1.137 s penalty. All previous
agreement ratios >0.25; the disagreement is primarily initial width,
not bad shrink feedback. Worst absolute cost difference over all
guard_001 passes vs historical IPOPT was 5.07e−6 percent.

**Last control: wide_001**. Keep each accepted guard_001/fixed *first
tangent* (not final dispatch) and all paid attempts leading to it. Start
feedback at that identical voltage and with the 0.256 first width.
Apply the exact same measured-agreement rule thereafter and first-pass
gate as adaptive, keeping the combined 8-call cap. To avoid redundant
solves replay identical 0.256 steps directly and only solve from first
changed radius, issuing no solve when no difference. Report counts,
not a new timing race. This isolates resizing from initial width on
these same data. No change to guard_001 artifacts. Command: wide wide_001.

### 23:43 — wide_001

Wide initial radius + adaptive resizing tied fixed **on every path**:
8/8 nominal, 27 calls; 64/64 perturbed, 275 calls. 104 new solves
(11+93), 198 paid prefix calls reused, 14 rejected prechecks retained.
Maximum absolute final cost difference vs fixed 2.84e−5 cost units.
Thus the initial radius explained the original call penalty, and later
resizing did not improve solve counts in this matched control. No
reconstructed wall comparison: wide_001 wall measures replay work only.

## 23:48 PST — close-out, no jobs left in this lab

[Results and proposed next test](REPORT.md) · [figure](trust.png) ·
[stationarity](STATIONARITY.md) · [timing and restoration](STRESS.md).

Replayed nine CSVs byte for byte using `check_tables`: geometry 32,
economic 120, sensitivity 400, cold 88, stationarity 177, timing 24,
stress 66, guard 408 and wide 72 rows. In guard replay, a skipped
precheck has **no** solver record and consumes no solve; its time
remains in wall time. Periods in these tables overlap; do not add
counts across experiments as if independent. All 53 Python files passed
Ruff lint and format checks. Test command after setting the four thread
limits, from project root:
`uv run --extra dev python -B -m pytest -p no:cacheprovider -q experiments/opf_splitting/{adaptive,early,correction,networks,trust} -k 'not historical_seed_and_prox'`
→ 112 passed, 1 historical numerical test deliberately deselected, known
macOS mixed OpenMP import warning. No optimizer invoked by the compact
table checks. Checked whitespace. Raw batch directories are ignored.
Local scope only at 597057cf939d7d01817485b625985f92f171f1e6; no
production edits, staging or commits. Reproduce the figure with the
`plot` module; the Arizona static scale probe requires the locally
cached, hashed snapshot. No live Arizona worker or result was modified.
