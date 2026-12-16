# How early is a hybrid40 iterate repairable?

## 2026-12-11 — early_001 plan, before any solves

Test whether the [one-step result on late candidates](../correction/LAB_NOTES.md)
survives early termination. Same eight synthetic 3-hour problems as
[networks_001](../networks/LAB_NOTES.md), same generators, network limits,
signed loads, battery 20→18 MWh and renewable conditions. No earlier solutions
as initializers. One fresh direct IPOPT reference plus four independent hybrid
trials per case, serially in one interpreter. Rotate order by one arm per case.
Time once per arm: descriptive comparisons, not precise speed estimates.

- Exactly 10, 20, 50 or 100 charged proximal solves after a fresh paid SOCP
  seed. Include rejected proposals and handoff replay. Keep the hybrid40
  switch, projection, safeguards and selective audits. Disable early exit on
  a strict joint pass **only** to obtain the fixed-budget measurement; record
  first pass. Tree9 ramp previously passed at call 55. Use the earliest
  minimum gap within the budget, not a later incumbent or best objective.
  Preserve failures; never repair a shorter failed prefix as a full budget.
- Always apply the same correction_001 code to that candidate. Up to three
  convex steps, 0.001 pu rectangular step box, no shedding in repair,
  stop at first exact-product, nonlinear AC and service pass. Retain status
  including AlmostSolved. No IPOPT polish. A correction failure is not an
  infeasibility certificate for the original problem.
- Reference: fresh matching vectorized AC build and default build.solve()
  (IPOPT), no donor or tuning. Same normalized device limits, exact fixed
  boxes, native load-shedding model and economic objective, with the same
  post-solve AC and no-shedding checks as corrected outputs. Neither local
  optimizer gives a global optimality certificate.
- Measure total wall from constructing each fixture through model construction,
  solving, extraction and final nonlinear audit. Both paths construct a fresh
  SOCP model for the audit; for splitting it also provides the correction
  constraints. Charge initialization, acceleration, failed/rejected proposals
  and all corrections. Exclude interpreter/imports, shared preflight, results
  serialization to disk and independent report replay. No timing shared
  across budgets. Show all-arm wall times (including misses) and matched
  ratios on paired passes. Compare original costs only on paired passes;
  signed gap = corrected minus IPOPT; percentage relative to |IPOPT|.
  Report worst absolute relative departure as well as median. Retain failed
  cases in the denominator and show their residuals separately.
- Check matched seed and prefix identities across budgets. Report any drift
  from archived hybrid40 prefixes through the last previous call. Replay the
  selected start, physical and cost checks from saved values without solving.
  No retrospective tuning or numerical retry.

### Running and inspecting

From the project root with the project dependencies and local experiment
sources, in the environment used for networks_001:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --extra dev python -m experiments.opf_splitting.early.run early_001
uv run --extra dev python -m experiments.opf_splitting.early.report early_001
```

Terminal progress and per-arm files in `../results/early_001/`. Archive
comparison uses the prior local networks_001 if present. Use a fresh ID
for an authorized repeat. Ctrl-C stops the short in-process run. Append
`--resume` to the first command to reuse published cases with the same
inputs, code and settings. An interrupted .started record requires review;
no automatic retry. Report-only replay does not call a solver.

## 2026-12-11 — early_001 results

All 40 trials finished without retries. Direct IPOPT passed 8/8.
Hybrid40 plus correction passed 24/32. IPOPT was faster and had lower
audited cost on every paired success.

| Calls | Passes | Median total ms | Sum s | Median paired time / IPOPT | Median Δcost % | Worst Δcost % |
|---|---:|---:|---:|---:|---:|---:|
| IPOPT | 8/8 | 65.5 | 0.577 | 1 | — | — |
| 10 | 4/8 | 203.7 | 1.825 | 4.16 | +0.000822 | +0.00263 |
| 20 | 6/8 | 329.4 | 2.845 | 5.79 | +0.000184 | +0.0446 |
| 50 | 7/8 | 508.4 | 5.206 | 9.46 | +0.0000482 | +0.2778 |
| 100 | 7/8 | 911.6 | 9.467 | 16.93 | +0.0000350 | +0.0826 |

Total times cover all eight attempts including misses. Paired ratios and
costs are over paired passes only; median of individual ratios, not ratio
of medians. The worst 50-call premium is the newly repaired Case30 valley,
not a deterioration on an easier case. A dash marks a failed correction.

| Three-hour case | IPOPT cost | 10 Δ% | 20 Δ% | 50 Δ% | 100 Δ% |
|---|---:|---:|---:|---:|---:|
| case9 ramp | 14977.47775 | 0.001408 | 0.0002960 | 0.00002972 | 8.810e-7 |
| case9 valley | 14989.03768 | 0.002632 | 0.00007214 | 0.00004818 | 0.00003499 |
| tree9 ramp | 15206.33190 | 0.0002351 | 0.00004364 | 0.000001576 | 6.993e-7 |
| tree9 valley | 15212.27961 | 0.0001532 | 0.00002830 | 0.000006682 | 4.658e-7 |
| case14 ramp | 21937.02508 | — | 0.03380 | 0.002473 | 0.0001043 |
| case14 valley | 22005.06403 | — | 0.04459 | 0.001323 | 0.0002039 |
| case30 ramp | 1520.73481 | — | — | — | — |
| case30 valley | 1509.78940 | — | — | 0.2778 | 0.08256 |

See [all 40 rows](early_001.csv) for absolute costs and differences by
component, clocks, residuals and ENS. Raw records remain under the ignored
`../results/early_001/` directory.

### Actual paths and verification

All overlapping prefixes matched each other and the earlier archive in
seed, target hashes, accelerators, gaps, costs and solver statuses. No
handoff occurred by 100 calls: this measures **Anderson followed by local
repair**, not Broyden acceleration. Tree9 ramp first met the original
strict gate at 55 and selected 64 in its 100-call trial. Case30 ramp
selected 19/20 and 99/100; Case9 valley selected 97/100. All other trials
selected the final call. The 32 trials paid for 1,440 proximal calls,
32 seeds and 38 correction solves.

Only 3/32 selected candidates passed the physical AC audit before repair,
all at budget 100. Both meshed Case9 profiles needed two steps at 10;
both Case14 profiles needed three at 20. Every other success used one
step. CLARABEL returned 15 Solved, 15 AlmostSolved and 8 PrimalInfeasible
across all correction steps. Each failure was on step one. The physical
and service audit, not native optimality alone, determines a pass.
The inputs, decisions, objective components, terminal conditions, trust
boxes and clocks were checked from disk. A separate read-only reconstruction
from MATPOWER data and device dispatch agreed.

### Why early correction sometimes failed (post hoc, no new solves)

For fixed-injection buses, write linearized balance as A d = b. For any
row h, the largest rectangular voltage change must be at least
|h b| / ‖h A‖₁. Testing rows of the pseudoinverse gives a necessary lower
bound, ignoring other constraints. Five missed cases already exceed the
0.001 pu step box: Case14 ramp/valley at 10 (0.00166/0.00174), Case30
ramp at 10/20 (0.00345/0.00221), Case30 valley at 10 (0.00307).

There is also a thermal obstruction on those three Case30 trials. Project
the linearized complex terminal flow onto the original flow direction u.
For every allowed step its magnitude is at least
|S₀| − 0.001 ‖Re(conj(u) J)‖₁. At 20 calls on Case30 ramp, hour three,
the 6→8 sending end is at 42.493 MVA. Even the most favorable directional
change within the box leaves ≥35.403 MVA against a 32 MVA rating.
Neither bound settles the other three misses (Case30 ramp at 50/100,
valley at 20). No radius adjustment was tested.

The 50-call budget was the least expensive tested way to reach 7/8.
Doubling it improved every paired objective but added no feasible case.
These small, easy-for-IPOPT fixtures support early local repair; they do
not establish a speed advantage, global optimality or transfer to larger
networks. A wider or adaptive step box would be a separate experiment.
