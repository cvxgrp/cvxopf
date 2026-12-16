# Arizona: proving an hourly feasible cost

[upper.py](upper.py) checks existence of a feasible AC point **near** a
retained dispatch. The archived floating-point solution itself need not
satisfy the equations exactly. A failed check is inconclusive. This is an
upper bound on minimum cost, not a lower bound, a stationarity test, or a
proof of uniqueness.

## Scope and inputs

Call `hour(data, t, battery_pg)` with admitted [inputs](inputs.py), a zero-based
hour, and exact `Fraction` net battery injections in per unit, in
`data.bat` order. Use an empty list in the generator case. All demand is
served, all generators stay online, and the power-flow equations include
the reconstructed shunts. Treat the binary64 entries of Ybus, terminal
admittances, limits, costs and physical inputs as exact. This does not
enclose error in upstream data conversion or physical model uncertainty.

The receipt's `upper` is a string representing a rational number of dollars.
It includes every ordinary generator, including battery-labelled generators
in the generator arm. For energy-constrained arms it excludes the 12
battery costs. To obtain a horizon witness, fix the **same** exact schedule
in every corresponding hourly check and independently verify energy,
endpoints and battery cost once over that entire schedule. This composition
relies on the absence of other intertemporal couplings. Use [support.py](support.py)
for that part. Never add the hour's original battery bill on top.

## Local construction

Keep one interior ordinary active power free. Hold all other real dispatches
fixed, including the prescribed battery injections, and use rectangular
voltage coordinates. The physical system includes all P/Q balances and a
zero imaginary reference with positive real part. Some nearly binding voltage
limits are on buses without a generator. Select one reactive control per
such voltage target, using pivoted QR of the squared-magnitude sensitivities
to Q settings at least 1e-4 pu from their limits. Set the targeted magnitudes
1e-9 pu inside the voltage box. The other Q settings stay fixed. This
square slice is a means of finding one witness; imposing these extra rows
cannot establish a global lower bound.

Start from the saved voltages and box-clipped controls. Newton steps use
sparse floating linear solves, rounded onto the 2^-96 grid. Nodal power
and derivative evaluation use integer numerators on this grid; physical
load divided by base MVA and the battery schedule may have non-dyadic
denominators and use rational arithmetic. The check never relies on
accuracy of Newton's method, control selection or SuperLU.

## Existence and bounds

Write F for the equality residual, x for the refined center and J for its
Jacobian. Round an approximate inverse B onto a 2^-31 grid. Check the
following with exact integers and rational upper bounds:

    β = ‖B‖∞,   δ ≥ ‖I − JB‖∞,   r = max(2‖F(x)‖∞, 2^-96)
    q = δ + 4 max(1, M) β²r,    ‖F(x)‖∞ + qr < r

Here M bounds the maximum row sum of absolute admittances using the sum
of absolute real and imaginary parts. On the infinity ball of radius r,
the derivative norm of u ↦ u − F(x + Bu) is bounded by q. Each quadratic
injection z times conjugate(Yz) contributes two bilinear derivative terms,
each with two √2 factors from rectangular coordinates. Squared voltage rows
use M = 1. The self-map is a contraction, so a root exists within βr of x
in each coordinate.

For δ, truncate each Jacobian contribution downward to a multiple of 2^-27.
If the maximum number of contributions per row is k, including duplicates,
add kβ / 2^27 to the defect norm. Compute the integer sparse-dense product
minus 2^58 I by Horner evaluation with three 15-bit limbs and signed leading
limb. Reject unless every partial product and incoming shifted value is
separately below 2^62 in magnitude. The first diagonal correction is only
2^28. Thus signed int64 suffices. Before row sums, truncate absolute
residuals by 12 bits and add one unit per entry after reduction. With
at most 2,048 columns even worst-case sums fit. Verify β separately using
the explicit numerator and dimension bounds. The inverse is transient;
replay by recomputing the witness, not by trusting stored scalar summaries.

Round βr upward to e on the coordinate grid. Complex voltage displacement
is at most 2e. Verify the squared magnitude limits with that inset and
require positive real voltage everywhere. For each directed branch:

- Bound changes to the product zᵢ conjugate(zⱼ) by 4e Vmax. Require positive
  real product throughout. This and the right-half-plane bus voltages
  exclude wrapping of the raw angle difference. With t bounding the
  absolute imaginary part divided by the real part, use the rational
  inequality atan(t) ≤ t − t³/[3(1+t²)] (integrate 1/(1+x²) on [0,t]).
  Check against the tighter absolute angle limit.
- Bound the change in each terminal complex power by 4e Vmax times the
  corresponding absolute admittance row sum. Check squared magnitudes
  against reduced individual ratings. `thermal_squared_ratio` is the
  center's worst squared ratio to those **reduced** ratings, not a measured
  load flow. Check the signed sum of from-end active powers on the
  interface, enlarging by the sum of their error bounds.

Check every generator box including battery P and Q. Bound each convex
cost by its larger endpoint value over the certified real-power interval.
Floating summaries are for interpretation only. The three change fields
compare to the original archived coordinates, whereas `coordinate_radius`
measures only the enclosure about the refined center.

## Development checks (2026-12-12)

Day-only kernel probes on hours 0, 9, 16 and 19 in all three arms passed
with q below 0.010 and coordinate radius below 1.1e-21 pu. Most calls took
0.22–0.30 s on one numerical thread, excluding admission. These probes
used individually rounded saved battery powers, not a certified common
schedule. They are not horizon results. The retained-data regression uses
the exact common schedule at short hour 0. Additional controls compare the
integer inverse check with dense fractions, check the rectangular Jacobian,
and reject separate to-end, angle, voltage, interface and battery violations.

```sh
uv run --offline --no-sync --extra dev --cache-dir experiments/opf_splitting/results/uv-cache \
  env OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  python -B -m pytest -q -p no:cacheprovider experiments/opf_splitting/az_certificate/test_upper.py
```
