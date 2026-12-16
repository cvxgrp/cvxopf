# Ideal storage dual recovery · 2026-12-14

## Question and preflight

Can the saved storage duals recover the accuracy of the analytical
benchmark, and which part matters: disk, affine stationarity, inventory
prices, or cycling cost? Local solver-free postprocessing at az-study
`597057cf939d7d01817485b625985f92f171f1e6` plus the untracked lab.
The 18 renewable tests passed. No earlier storage batch or code at
these paths. Pin the previous [renewable book](../renewable_stationarity/evidence/witnesses.json)
at `cff82e9c5d1dad5cef2fe7383e6efc782c77df5fbd3b5c71112e99c6f069e75f`,
plus its pinned generator, margin, device and analytical inputs.

Use all eight three-hour cases, 24 distinct ideal battery-hours. Keep
the original network proof, nodal and terminal prices, physical upper
witness, load terms, generator boundary and balanced renewable witnesses.
Small uniform is primary. Keep original, scaled and zero generator
margins for sensitivity; no selection or counting the same battery
four times. No new dispatch or solver calls.

## Design before recovery

Discharge positive. The exact hourly price is \(p-\gamma\), the
emitted price is \(a=\mathrm{fl}(p-\gamma)\); retain
\(S|a-(p-\gamma)|\) and add \(\gamma(E_T-E_0)\) once. The archived
lower bound relaxes the inter-hour coupling at this price. The local
one-hour graph starts at 20 MWh, can move by at most 10 MWh and has
bounds [0,40] MWh. Its local inventory multipliers are **not**
the common intertemporal price. Do not change the physical battery
or its terminal requirement. Preserve reactive injection.

Four paired rules against the same archive, in this order:

1. `disk`: balance the shared disk price and restore exact square
   stationarity with archived tails, leaving all affine multipliers.
2. `stationary`: retain the lower/upper one-hour energy box prices
   \(l,u\); set both local energy equality prices to \(l-u\).
   Preserve the signed aging split \(s\) clipped to \([-w,w]\);
   normalize the aging pair to sum to \(w\), the cost price to one,
   exports to \(a,q\), and recompute both tails for zero residuals.
3. `inventory`: set redundant local inventory prices to zero, still
   keeping the clipped aging split. Recompute the stationary tails.
4. `joint` (primary): also set \(s=\mathrm{clip}(a,-w,w)\).
   This minimizes the remaining disk term at zero local inventory
   prices. Construct the 16-entry dual explicitly, do not substitute
   the analytical benchmark.

From rule 2 onward the tails are \((-(a-l+u-s)/2,-q/2)\).
Each rule uses the least upper 72-fractional-bit dyadic multiplier
for the norm of its tail vector divided by \(S\), with exact rational
boundary pairs (both zero if the norm vanishes). No assumption of
monotonic gain. Audit cone signs, both graphs, all residuals, price
conversion, nominal and charge gains and hourly flooring. The previous
analytical control uses a separate upward norm enclosure; check the
physical support inequality exactly by squaring instead of demanding
ordering between different roundings. Examine Case14 ramp hour 2:
\(a-w\) is only \(9.47\times10^{-12}\), \(q=6.02\times10^{-11}\).

Single-process replay, immutable per-case records, explicit resume,
portable direct verification. Stop on unsupported layout or failed
audit. Report paired counts and widths, aggregate shortfalls and what
remains. No conclusions for lossy or inventory-limited devices.

## Preflight and batch 001

24 solver-free checks passed before processing, including positive,
negative and zero real/reactive prices, both cycling thresholds,
zero tails, drift in energy sign or price, two synthetic interruptions,
changed configuration rejection and fresh completion/replay. Ruff clean.
Run batch 001 with the four fixed rules. No workers, retries or solver
time limits are needed for this short serial reconstruction.

## Batch 001 · first read

All eight cases finished; 24 distinct battery graphs and 96 changed
duals. At every hour each successive step improved the lower bound.
Total storage discrepancy versus the old analytical controls fell
from 0.00032729129 through 0.00013181725 (disk), 0.00013180133
(stationary), 0.00003625719 (inventory) to about \(4.7\times10^{-15}\)
(joint). This last figure is a signed comparison, **not** a negative
or zero error proof. For 23 hours the new rational lower bound is higher
than the separately rounded control by at most \(2.12\times10^{-21}\);
Case30 ramp hour 3 retained a nonzero price conversion charge.
The small uniform worst width changed from 0.306679 to 0.280592 ppm.
Next: independently replay cone feasibility and physical box support,
verify exact support enclosures and endpoint accounting, and test
corruption of energy, price and aging terms.

## Closeout

Independent exact replay matched all 32 previous endpoints and 128
updated endpoints. Squaring the true physical support and enclosing
each nonnegative error directly, joint error summed over the 24
battery-hours is below \(4.69\times10^{-15}\). No reliance on
cancellation between independently rounded bounds. The small uniform
median / worst dropped from 0.057267 / 0.306679 to 0.045175 / 0.280592
ppm. See [report](REPORT.md) for attribution and limits.

133 tests across the certificate and device labs passed, including
32 here. Independent replay forbids recovery, solver calls and the
two-charge bound evaluator. One ambiguous variable name in replay
was fixed and the 32 focused tests rerun. Existing CVXPY OpenMP
import warning on the CLI, no new numerical solves. Batch 001 SHA-256:

- Setup `aa10f101fc6bd2440e2ce402486ac1a12c0aa4360ee27307aa8deba58355048b`
- Summary `f2c5d9f4cc36276e3befd7c9942e897c77d82b093e533ad9d84749093e17db2a`
- [Portable book](evidence/witnesses.json) `cb2c6be3d52fee27bc1168420d4d0d9c62edb609473f3241c970d30cfa2ebe26`
