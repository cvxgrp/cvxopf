# Local AC feasibility correction

## 2026-12-11 — before correction_001

Question: how many of the five missed hybrid40 points admit a small
physical repair, and does the same operation preserve the other three?
Use all eight saved `best.audit.candidate` records from
[networks_001](../networks/LAB_NOTES.md), even after solver errors or
input guard stops. Do not select a different iterate, run splitting, use
IPOPT, or fit anything to the earlier IPOPT results.

For each saved three-hour complex voltage v, take one convex step even on
the passing controls, then stop on physical success or after three steps.
Around the current point form diagonal and edge entries of
L = vvᴴ + dv vᴴ + v dvᴴ. The omitted term dv dvᴴ is second order.
Replace only the voltage-product edge cones in the existing SOCP build:
imposing them on L would forbid relative voltage changes (each 2-by-2
determinant is −|v_i dv_j − dv_i v_j|²). Keep affine balance, squared
voltage bounds and both branch-end MVA cones on L, and all original
device and horizon constraints. Fix imaginary reference steps to zero
and bound each real and imaginary voltage step by 0.001 pu. Additionally
fix shed fractions to zero; every original ENS is below 3e-12 MWh.
This local restriction prevents buying feasibility with lost service.

Minimize the sum of squared changes **from the original candidate** in
rectangular voltage times base MVA, each controllable P/Q in MW/MVAr,
and the three end-of-hour storage states in MWh. This is a proximity
metric, not an economic objective. On a second or third step only the
linearization center moves. Fresh vectorized prepared CLARABEL problem
per step, no warm start, one thread; original 1e-10 primal/dual-gap,
feasibility and static regularization settings. Solver failure or an
unavailable primal ends that arm; no retries.

Test the exact (v + dv)(v + dv)ᴴ with the returned device dispatch, not
L. Require usable solver status (report inaccurate separately), exact
product recovery and complete AC feasibility under the original CVXOPF
audit, including 1e-4 MW/MVAr balance, 1e-4 MVA branch and 1e-5 MWh
energy tolerances. Also require absolute per-load shedding fractions at
most 1e-7 and absolute ENS at most 1e-5 MWh. Record actual signed ENS,
cost components, dispatch movements and terminal error. No clipping.
This measures a corrected AC point, not convergence of the two original
copies or proof of global optimality. Primary outcomes: rescued failures,
retained controls, steps, residuals, changes and added wall time.

Local serial diagnostic. Requires the original ignored networks_001
records. From repository root:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --extra dev python -m experiments.opf_splitting.correction.run correction_001
uv run --extra dev python -m experiments.opf_splitting.correction.report correction_001
```

Watch stdout and `../results/correction_001/`. Stop with Ctrl-C.
Use `--resume` on the first command to check the setup, reuse published
cases and continue untouched cases. An interrupted in-flight case leaves
a .started file requiring inspection, not automatic replay. Use a fresh
name for any separately authorized repeat. Report only reads and audits.

## 2026-12-11 — correction_001 results

**One step each: 5/5 misses repaired, 3/3 passing controls preserved.**
Eight convex subproblem solves, no further steps, retries, splitting or
IPOPT calls. All eight returned exact rank-one product recovery and passed
the complete nonlinear AC audit with the corrected dispatch. This does
not change the original 3/8 hybrid40 result.

Maximum absolute nodal mismatches across buses and hours. Wall time includes
the per-case build, baseline check, correction and final audit, excluding
imports, common archive verification, publication and the prior splitting run.

| Source / call | P before → after (W) | Q before → after (VAr) | CLARABEL | Wall (ms) |
|---|---:|---:|---|---:|
| Case9 ramp / 105 | 5.85 → 0.0184 | 8.84 → 0.000100 | AlmostSolved | 47.8 |
| Case9 valley / 608 | 185 → 0.0000768 | 234 → 0.000269 | AlmostSolved | 41.2 |
| Tree9 ramp / 55 | 37.9 → 0.000119 | 25.7 → 0.000736 | AlmostSolved | 57.9 |
| Tree9 valley / 164 | 9.03 → 0.0622 | 49.2 → 0.324 | AlmostSolved | 41.4 |
| Case14 ramp / 219 | 11.4 → 0.00000937 | 599 → 0.000659 | Solved | 46.7 |
| Case14 valley / 149 | 302 → 0.000165 | 827 → 0.00130 | Solved | 45.5 |
| Case30 ramp / 1000 | 1,470 → 0.107 | 686 → 0.0473 | AlmostSolved | 55.8 |
| Case30 valley / 493 | 650 → 0.0183 | 871 → 0.000236 | AlmostSolved | 52.6 |

- Case30 valley's branch-end excess fell from 261.3 to **2.53 VA**;
  all others had zero thermal excess. The unchanged allowance is 100 VA.
- Peak absolute changes: 62.8 W generator P, 34.1 W storage P, 22.8 W
  renewable P, 17.7 Wh storage energy, 1.70e-6 pu complex voltage.
  All batteries ended at 18 MWh. Maximum absolute ENS 1.58e-11 MWh;
  numerical signed values are retained, not clipped.
- Largest absolute economic change: +0.00883 on Case14 valley, about
  0.40 parts per million of the starting cost. Before values on misses
  are costs of infeasible points, not feasible benchmarks. Median added
  wall time was 47.3 ms (41.2–57.9 ms); one observation each.
- Native primal residuals on the six AlmostSolved returns were 2.02e-10
  to 2.26e-9 vs the requested 1e-10. The audit supports feasibility at
  the declared engineering tolerances, not exact minimization of distance.

The [compact table](correction_001.csv) includes all eight calls, changes,
costs, timings and before/after residuals in MW/MVAr/MVA/MWh. Raw inputs
and steps remain under the experiment's ignored results directory. Report
replay verified source identities, dispatch, per-interval balances, branch
flows, trust region and distance. A separate read-only reconstruction from
MATPOWER line, tap, charging, shunt and device data confirmed the audit.
Non-solving tests checked the tangent formula, preserved cones, simulated
resume, and rejection of an altered corrected voltage.

These were the best retained points after 55–1,000 proximal calls to the
selected iterate, not a sample of early iterates. The next question is how
early this correction works without sacrificing economics. That needs new
evidence; these eight points do not establish a speedup over direct AC.
