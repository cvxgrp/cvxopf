# Exact generator-square stationarity · 2026-12-14

## Before calculation

Question: can we tighten the existing global AC certificates by
recovering exact stationarity in the lifted generator cost coordinate
alone? No fit, optimization call, change of prices, or AC solve.

Inputs on az-study 597057cf9 plus local lab: all eight three-hour
fixtures, original feasible upper witnesses, network terms, and the
original 294 nongenerator device-hour witnesses. The paired sources
are the checked (after any cone projection) generator multipliers from:

- [Device substitution](../device_substitution/evidence/witnesses.json),
  `e011c94dc448e3fcc66ed26c13984ae9180b7b8344e6ead7c818efe59b3a9a89`.
- [Margin comparison](../cone_margins/evidence/witnesses.json),
  `48e92d1389f3e8876da3d1e016c1f4aa65ff672196e49ba32a387446bd95dba5`.

Both hashes checked; 12 baseline margin tests passed. Prior uniform
small is the primary comparison. Retain original 1e-7, scaled and
zero as sensitivity checks. In particular, report Tree9 ramp, scaled,
third hour, buses 2 and 3. 102 generator-hours per source. No selection.

For one priced generator let \(z\) lift \(P^2\). Its physical cone is
\((z+1,z-1,2P)\), with dual \((a,b,d)\); \(\lambda\) prices the cost
epigraph and \(c_2\) is the positive quadratic coefficient of the
priced graph. On Case14 use the previous adjusted coefficient and
retain its full price conversion charge and chord offset. Write
\(u=a+b,\ v=a-b\); cone membership means \(u,v\geq0,\ uv\geq d^2\).
The residual on \(z\) is \(u-\lambda c_2\). Fix all multipliers except
\(a,b\). In exact rational arithmetic set \(u=\lambda c_2>0\).

1. Primary: set \(v=d^2/u\), the smallest feasible value. This
   maximizes the lower bound for that fixed \(u,d\) and other duals.
2. Control: set \(v=\max(v_{\rm old},d^2/u)\). This leaves the nominal
   constant alone whenever possible, separating compulsory change
   from optional removal of interior slack.

The sign of the total improvement is not assumed. Compare each arm
to its own unchanged archive. Check exact membership, zero residual in
both emitted and physical price-adjusted lifts, unchanged residuals
elsewhere, and the original coefficient and stationarity charges.
Report matched per-device gains, absolute and relative global widths
with the old hourly flooring, and remaining shortfalls vs analytical
controls. No replacing adverse results with better inputs.

The calculation is deterministic postprocessing of portable files.
Store immutable results per case under the ignored results directory;
resume checks saved cases, no raw solves to repeat. Export changed
coordinates and endpoints for direct physical replay independent of
the recovery code. An unsupported price or layout or failed audit
stops the calculation; no fabricated certificate.

## Preflight

Nine new solver-free tests passed: positive and negative residual
directions, zero/positive/negative last cone coordinate, invalid cone
or denominator, Case14 price and coefficient drift. An interrupted
two-case synthetic run rejected a configuration change, resumed
from the missing case, and replayed. All work is single-process
postprocessing; no solver workers or telemetry. The fresh result
directory was absent. Run batch 001.

## Batch 001 · first read

All eight cases completed. All 408 paired generator inputs passed
both corrections. The boundary choice improved 408/408 vs the original
certificates. Small uniform: total generator shortfall 0.00114558 to
0.00012407, while worst global width moved only from 0.442044 to
0.441723 ppm. Scaled Tree9 ramp: 1.547648 to 0.030200 ppm (rounded).
Next verify stored multipliers directly against physical lifts and
separate the original analytical width, generator and unchanged
nongenerator losses on Case30. No further interventions.

## Closeout

All 816 corrected generator supports and 64 AC lower bounds passed
direct solver-free replay and a separate read-only scientific check.
Minimal recovery improved 269 inputs and tied 139. Moving to the boundary
improved every input. Uniform median width 0.079528 → 0.068784 ppm;
scaled Tree9 ramp 1.547648 → 0.030200 ppm. For Case30 ramp, the
analytical bracket accounts for 61.4%, renewables 31.5%, dispatchable
generators only 0.38%. The [report](REPORT.md) gives paired results,
limitations and commands. No new prices, AC solves or production edits.

83 tests passed, including corruption checks and a replay forbidding
solver calls, recovery and the old bound evaluator. Ruff lint/format
and whitespace checks clean. Existing CVXPY OpenMP import warning
during CLI replay. Batch 001 SHA-256:

- Setup `1108074e3d3699066b012340804950f39765860eba825bcc22c947e327662bfa`
- Summary `8f3c4af8d112efae5688cec4f5aed42fd3282c4c6086362cd2cdfb791e513018`
- Portable witnesses `7efa644a35abde8cdadd5b65f6a164a706b200b68bb6fb3e63e67973389794b4`
