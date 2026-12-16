# Device-level dual bounds from native CVXPY models

**12 December 2026 · small feasibility study, batch 001.** The same code
generated and verified a lower bound for all ten fixed-price problems,
including the combined generator, ideal battery and lossy battery. The
largest shortfall relative to an analytical answer was 0.000023322 in
objective units. No device-specific conjugate was used to produce the
bounds. The independent references do contain device-specific mathematics.

This tests the convex side of a mixed convex/nonconvex certificate. It
does not solve power flow, search for network prices, or certify a new AC
optimum. The one-bus fixtures are synthetic, not archived Arizona solutions.

## Construction

At given real and reactive prices $p,q$, the device contribution is

$$
g(p,q)=\inf_{x\in\mathcal X}
    \left(C(x)-\delta(p^T P(x)+q^T Q(x))\right).
$$

Exports are positive (MW, MVAr); $C$ already integrates the stage cost.
Keep the native components' operating and horizon constraints in
$\mathcal X$, including energy dynamics. Form the set of attainable
exports with an upper bound on cost,

$$
\mathcal D=\{(P(x),Q(x),c)\mid x\in\mathcal X,\ C(x)\le c\}.
$$

Then $g=-\sigma_{\mathcal D}(w)$, where $w=(\delta p,\delta q,-1)$.
[The implementation](cones.py) uses the vectorized CVXOPF AC device
adapters, freezes bound parameters at their build values with `EvalParams`,
and applies `cp.suppfunc` to this single set. The same construction works
when the exports are the sum of several devices' injections. The model
has no network equations or voltage control; the example uses a 64 MVA
base with an exactly representable reciprocal.

There were three solves per probe:

1. Directly minimize priced cost in the native device graph.
2. Minimize $t$ subject to $y=w$ and $\sigma_{\mathcal D}(y)\le t$,
   then negate the result. A variable direction forces canonicalization.
   Reading the atom's `.value` instead would evaluate a primal support
   problem at rounded prices in this CVXPY version.
3. Expose the dual vector through CVXPY's `suppfunc_canon` and private
   `_eta`. Ask for a margin of $10^{-7}$ on nonnegative entries and
   Lorentz cone heads. Use this solve only to propose multipliers.

For the generated lift $A[z;u]+b\in K$, where $z=(P,Q,c)$ and $u$
collects auxiliary variables, we check

$$
A^T\eta=-(w,0),\qquad \eta\in K^*.
$$

For every feasible lift, $0\le\eta^T(A[z;u]+b)=b^T\eta-w^Tz$.
Thus $-b^T\eta$ is a lower bound on the priced minimum. Weak duality
suffices. We solve a linear system for a small correction to stationarity
using rational elimination, then recheck stationarity and the **original**
dual cones exactly. We interpret the emitted binary64 coefficients as
rationals. No derivatives of the solver or the solution map are needed.

## Results

The numerical column is the sign-adjusted ordinary support result minus
the analytical reference. The final column is the reference minus the
repaired lower bound. Displayed decimals are rounded; exact fractions
are in [the witness file](evidence/witnesses.json).

| Probe | Reference | Numerical error | Bound shortfall |
|---|---:|---:|---:|
| Generator, lower limit | 6 | +7.68e-10 | 5.27e-7 |
| Generator, interior | -6.75 | +2.61e-10 | 2.62e-6 |
| Generator, upper limit | -80.5 | -5.96e-9 | 7.56e-6 |
| Ideal, fixed finish | -24 | +7.42e-10 | 6.94e-6 |
| Lossy, fixed finish | -43 | +1.03e-9 | 6.75e-6 |
| Ideal, free finish | -25 | +6.94e-9 | 1.53e-5 |
| Lossy, free finish | -25 | +1.19e-9 | 1.48e-5 |
| Combined portfolio | -171 | +2.05e-7 | 2.33e-5 |
| Hourly ideal | -174.9 | +7.36e-8 | 8.89e-6 |
| Hourly lossy | -155.378853876 | +2.31e-9 | 6.62e-6 |

All ten direct and all ten ordinary support solves returned `optimal`,
with maximum absolute errors of $1.05\times10^{-9}$ or less and
$2.05\times10^{-7}$ or less, respectively. Both passed the predeclared
$10^{-5}$ test. Nine ordinary support values were slightly **above** the
minimum. They would not be safe lower bounds.

In the separate margin solves, eight statuses were `optimal_inaccurate`.
None of the ten raw proposals passed exact stationarity. All ten
repaired vectors passed, with no overshoot and shortfall below the
predeclared $10^{-4}$ limit. The largest change to any multiplier was
$3.96\times10^{-9}$ or less.

## Analytical controls

[The fixtures and independent calculations](cases.py) cover one to
three steps. Except for the last two rows, intervals are half an hour.
The generator uses $7+4P+P^2/2$ on $[2,12]$ MW with reactive limits
$[-3,4]$ MVAr. We use the earlier Arizona quadratic minimum and the
appropriate reactive endpoint. For the 5 MVA batteries, the reference
matches feasible dispatch against a bound from energy prices and
Cauchy–Schwarz on the charge and discharge half-disks. In the fixed
cases the battery charges at 4 MW, fills, then discharges at 3 MW.
The free cases include an idle middle interval. The hourly controls
also check the earlier Arizona box support at zero reactive price,
where taking zero reactive power makes the box optimum attainable on
the disk. The hourly lossy unit includes self-discharge.

In the combined case $p=(1,24)$ and $q=(3,-4)$. Independent
contributions are $-85$, $-43$ and $-43$. The ideal battery sees
different prices here than in its standalone fixed-finish test. The
single generated program returned a numerical estimate of
$-170.9999997952$; its repaired lower bound is about $-171.0000233218$.

## What remains

The exact check applies to the emitted cone data. To use it in a proof
for the physical model, establish that **every** physically admissible
device point admits a lift preserving exports and cost, or bound the
effect of any discrepancy conservatively. That direction of inclusion
is enough; exact equivalence in both directions is unnecessary.
The next useful test is this transfer on a non-dyadic base with realistic
efficiencies, followed by a sparse, blockwise correction. The present
dense rational elimination is a small-problem reference. A margin may
also be impossible on some faces. Failure to find a witness would be
inconclusive. Only equality, nonnegative and second-order cones were
tested. Private CVXPY access for witness extraction is version-sensitive.

## Reproduction

Branch `az-study`, base `597057cf939d7d01817485b625985f92f171f1e6`,
plus local lab code. Python 3.11.15, CVXPY 1.9.3, Clarabel 0.11.1,
SCS 3.2.11 (cone representation, no SCS solves), NumPy 2.4.6 and SciPy
1.17.1. Clarabel: one thread, 200 iterations maximum, absolute and
relative gap and feasibility tolerances all $10^{-10}$.

From the repository root in the prepared development environment,
rebuild the graphs and verify the compact witnesses **without solving**
or requiring the ignored batch directory:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --offline --no-sync --extra dev --cache-dir experiments/opf_splitting/results/uv-cache python -B -m experiments.opf_splitting.device_dual.evidence.replay
```

Append `--compare-batch 1` to check the compact records against the local
raw archive. With the same command prefix through `-m`, use
`experiments.opf_splitting.device_dual.run verify 1` for full archive
verification. Use `run 2` instead of `verify 1` for a new unused batch,
or `resume 2` to finish that interrupted batch. New batches never
replace the historical witnesses. See [lab notes](LAB_NOTES.md).
