# Generator cone margins · 2026-12-13

## Protocol before solving

Does a scale-aware safety margin tighten the generated AC certificates?
The [baseline](../device_substitution/REPORT.md) attributed 81.6% of
generator shortfall to interior slack. The representative primal head
for \(P\) in MW is \(1+P^2\); a dual inward shift \(\mu\) contributes
\(\mu(1+P^2)\) at that point. Set \(H=1+\max(P_{\min}^2,P_{\max}^2)\).
Compare one uniform rule and three generator-only changes:

- Reference: archived \(10^{-7}\) on all generator SOCs.
- Scaled (primary): \(10^{-7}/H\). Limit the cost of the *requested*
  shift regardless of nameplate. This does not bound the actual error.
- Matched uniform control: arithmetic mean of all 102 scaled requests,
  about 1.8935e-11, separating overall reduction from allocation.
- Zero control: zero extra inward shift, retaining the extra cone row.

Run all three alternatives in listed order within each generator-hour,
one fresh small CVXPY dual for each (306 serial solves). Hold the
orthant margin at 1e-7. No fitting, cross-arm choices, retries or tuning.
The solver settings (CLARABEL 0.11.1, one thread, max 200 iterations,
feasibility and gaps 1e-10), coefficient and stationarity charges, hourly
floor and independent replay are unchanged. Some shifts are below
solver tolerance. Record exact raw margin satisfaction, cone membership,
projection, residual charges and final physical bounds separately.
Project infeasible proposals with the existing outward rule before
checking. A missing/failed device leaves that case-arm inconclusive.

Use [these multipliers](../device_substitution/evidence/witnesses.json)
as a frozen input. Replay all 396 first; reuse the 294 nongenerator
dual witnesses and every physical problem, voltage proof, price and
upper witness. Compare all eight exact global brackets, paired ppm
changes, and generator shortfalls by component. Count sub-ppm results
descriptively. The estimand is the guaranteed width, not dispatch cost.
Local experiment only; no AC solve, Arizona run or production change.

Preflight: az-study 597057cf9 plus local lab; 11 previous tests passed.
Archived source, setup and software match except start time. Baseline
book SHA-256 `e011c94dc448e3fcc66ed26c13984ae9180b7b8344e6ead7c818efe59b3a9a89`.

## Readiness, before batch 001

The previous 396 witnesses replayed. The uniform request is
1.8934954766273708e-11. Ten solver-free tests passed. Compared
CLARABEL data against the original generator transform for all
102 hours: unchanged A, c, dimensions, and all but the extra cone
head in b for both scaled and zero. Checked exact margin arithmetic
and rehearsed two interruptions and a failed proposal on archived
multipliers. Resume rejected altered settings, reused prior proposals
and left the arm with one failure explicitly inconclusive. Ruff passed.
No external workers or resource supervisor for this seconds-long job.

## Batch 001 (first read)

All 306 returned with checked supports. Scaled improves seven widths;
Tree9 ramp widens to 1.548 ppm. The uniform and zero controls improve
all eight. Scaled needs 46 head repairs, uniform 39, zero 59. The two
large scaled shortfalls are in Tree9 ramp step 2 (zero based), generator
buses 2 and 3, neither repaired. Check the physical inequality directly
with final multipliers and decompose the losses on the retained results.
No changes or new proposals.

## Closeout

The [replay](evidence/replay.py) reproduced the 24 new global brackets
using final multipliers, exact physical lifts and the original archive,
without calls to the numerical solver, projection, or the runner's
bound method. The uniform control improved 102/102 generator bounds;
the scaled rule improved 99/102. Median ppm: 0.4643 baseline, 0.1311
scaled, 0.0795 matched uniform, 0.0991 zero. The Tree9 outliers
are dominated by stationarity on the lifted square. See the
[report](REPORT.md) for all cases and tradeoffs. 69 tests passed, Ruff
and whitespace clean. The individual CLI replay emitted the existing
CVXPY OpenMP import warning. No AC work or changes to production.

SHA-256, batch 001:

- Setup `1e32eea62cab373db478fe5b3453fe846e501acf978ae01ee0ca893e8e9497f0`
- Summary `6715ec7a59d0160ab6a508d5ebe6918a8eae499980b04ab44ee6d3ba0b87d445`
- Portable book `48e92d1389f3e8876da3d1e016c1f4aa65ff672196e49ba32a387446bd95dba5`
