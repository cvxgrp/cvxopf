# Replacing analytical device bounds in eight AC certificates

**All eight global objective brackets survived the substitution.** Holding
the dispatch witnesses, network proof and prices fixed, the widest new
bracket was 1.243 ppm, up from 0.272 ppm. The [original analytical
bounds](../certificate/REPORT.md) remain tighter in every case. These
are bounds on how suboptimal a feasible realization could be, not a
change in the dispatch or its cost.

## Paired results

For these [synthetic three-hour models](../networks/cases.py), let
\(p^\star\) denote the global minimum of the nonconvex AC problem.
The unchanged [feasibility proof](../certificate/UPPER.md) establishes
the existence of a dispatch near a saved center with
\(L\le p^\star\le f(x_{\rm feasible})\le U\). Physical inputs, profiles,
costs and computed binary64 admittances have the same exact-data
interpretation as before. This does not certify the floating-point
center itself, uniqueness, or exact attainment of the lower endpoint.

Here \(L\) is the new device-dual lower bound. Width is \(U-L\) in
objective units. Both ppm columns give \(10^6(U-L)/L\) with their own
lower endpoint. Values rounded outward independently from exact rationals.
The count below 1 ppm (6 of 8) is descriptive.

| Fixture | Devices × hours | New L | Fixed U | New width | Old ppm | New ppm |
|---|---:|---:|---:|---:|---:|---:|
| case9 ramp | 27 | 14977.47050672 | 14977.47775423 | 0.00724751 | 0.000074 | 0.483894 |
| case9 valley | 27 | 14989.03159516 | 14989.03767870 | 0.00608354 | 0.000113 | 0.405867 |
| tree9 ramp | 27 | 15206.32620078 | 15206.33189406 | 0.00569328 | 0.000073 | 0.374402 |
| tree9 valley | 27 | 15212.27279445 | 15212.27955928 | 0.00676482 | 0.000122 | 0.444695 |
| case14 ramp | 57 | 21937.01388154 | 21937.02500753 | 0.01112598 | 0.130270 | 0.507179 |
| case14 valley | 57 | 22005.05430548 | 22005.06402470 | 0.00971921 | 0.105971 | 0.441681 |
| case30 ramp | 87 | 1520.73291870 | 1520.73480863 | 0.00188992 | 0.271151 | 1.242769 |
| case30 valley | 87 | 1509.78767710 | 1509.78939494 | 0.00171784 | 0.076925 | 1.137797 |

Case14's bounds are still within 0.508 ppm, including the leaf
strengthening. Case30 has the smallest absolute widths but objectives
about one tenth those of Case9, hence larger relative widths.

## What was automated

[Freeze](fixed.py) verifies the two pinned original archives and
reconstructs the original lower endpoint and feasible upper witness
for each case. The new calculation retains the exact old network
terms, thermal multipliers, voltage corrections, and selected Case14
leaf prices (5,4,0 and 2,5,2). The analytical supports are controls
only. No device is filled in from a formula if a proposal fails.

For each device-hour, [assemble](devices.py) the native AC component
at the archived prices, specialize parameters and use CVXPY's
`suppfunc` canonicalizer to generate a conic dual for its exports
and cost. CLARABEL proposes multipliers once. As in the
[transfer experiment](../device_transfer/REPORT.md), prices have
direction \(w=(p,q,-1,0,\ldots)\) in MW, MVAr and cost coordinates.
The exact physical lift has a representative \(x\in B\) in a known
box for every admissible dispatch, with \(Ax+b\in K\).
For \(y\in K^*\),

\[
 -w^T x\ \ge\ -b^T y-\sup_{z\in B}(w+A^Ty)^T z .
\]

The runner pays separately for imperfect stationarity and discrepancies
between emitted and physical coefficients. [Portable replay](evidence/replay.py)
instead checks the entire right side with physical rows and rational
arithmetic, then applies the price conversion and offset. It checks
the original multipliers with no projection, no solve and no use of
the runner's residual calculation. Across the 24 hours the lower
sums are floored at \(10^{-10}\) per hour as before.

Two prices deserve special attention:

- With discharge positive, the battery uses \(p_t-\gamma\) and the
  constant \(\gamma(E_T-E_0)\) once. On the original trajectory
  these terms cancel the added price exactly. Dropping the intermediate
  coupling in this Lagrangian is the same relaxation as before. Each
  independent hour can start at 20 MWh: ±10 MW for one hour stays
  in [0,40] MWh. The original upper witness still ends at 18 MWh.
- At Case14 bus 8, pricing subtracts \(k(P^2+Q^2)\). Replace \(c_2\)
  by \(c_2-k>0\); on the independent reactive box \([l,h]\) use
  \(-k(l+h)Q+klh\) for \(-kQ^2\). The chord lies below the curve
  and agrees at both endpoints, where the priced concave term attains
  its minimum. This preserves the infimum; conversion to binary64
  incurs an explicit conservative charge.

The renewable disk permits reactive power even at zero real availability.
Loads export negative served P and Q and can shed at the original cost.
The physical lift rules, price binding and network proof are still
model-specific. This is not a certificate for arbitrary DCP graphs,
a new AC solve, an Arizona test or a production feature.

## Where the width came from

| Family | Checked | `optimal_inaccurate` | Sum of analytical minus new support |
|---|---:|---:|---:|
| Dispatchable generator | 102 | 85 | 0.04256734 |
| Renewable | 48 | 24 | 0.00160772 |
| Ideal battery | 24 | 16 | 0.00032729 |
| Load | 222 | 0 | 0.00001588 |

These are pooled absolute contributions before hourly rounding, not
economic losses. The other 271 proposals reported `optimal`. All
396 passed the cone and physical checks. The sum of charges for
canonical-to-physical coefficient drift was only \(5.07\,10^{-10}\)
or less; the sum for price/coefficient conversion was below
\(3\,10^{-14}\).

Generators account for 95.6% of the above sum. A post-run
[decomposition](evidence/diagnose.py) at the known priced minima
attributes 81.63% **of that generator contribution** to the strictly
interior part of quadratic-cone complementarity, 17.20% to remaining
conservatism after paying for stationarity and transfer, and 1.17% to
scalar inequality complementarity. The other terms total under 0.001%.

In detail, the generator-square cone has primal slack
\(s=(1+P^2,P^2-1,2P)\). With dual \(y=(a,v)\), the interior contribution
to \(s^T y\) is \((1+P^2)(a-\|v\|_2)\). The calculation rounds the norm
up, counting any difference in the remainder. The requested safety
margin was \(10^{-7}\); the actual median interior distance in this
head-minus-tail convention was \(5.65\,10^{-8}\). Exact cone membership
requires only nonnegativity. The result suggests a paired test with
smaller or scale-dependent proposal margins on these cones. It does
not measure the effect of changing that setting.

## Reproduction

Use this lab snapshot including the prior `certificate/witnesses.json`
and `certificate/bounds.csv` (identities in [fixed.py](fixed.py)).
[Compact evidence](evidence/witnesses.json) is 163,283 bytes, SHA-256
`e011c94dc448e3fcc66ed26c13984ae9180b7b8344e6ead7c818efe59b3a9a89`.
It contains the setup, source hashes, multipliers and endpoints.
No local raw results are needed for the first two commands after setup.

```sh
uv sync --extra dev
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.device_substitution.evidence.replay
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.device_substitution.evidence.diagnose
# Optional fresh proposals. Pick an unused batch number.
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.device_substitution.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.device_substitution.run verify 2
```

Batch 001 used CVXPY 1.9.3 and CLARABEL 0.11.1, all three tolerances
\(10^{-10}\), 200 iterations maximum, one thread. In the single run
the sum of graph build/check times was 1.26 s plus 0.97 s for proposal
construction and solving (0.031 s reported by the solver). Neither
sum includes network replay or artifact publication. No large-system
timing claim follows.

The serial CLI prints the checked count per case. Raw setup, proposals,
case checks and summary live in the ignored `../results/device_substitution_NNN/`
relative to this report. Use Ctrl-C to stop and replace `run 2` by
`resume 2` to resume. It checks relevant sources, input identities and
settings, rechecks published proposals including failures, and computes
only missing units. Unpublished interrupted work is not counted. Missing
or unsuccessful proposals yield an inconclusive case, never an analytical
fallback; inconsistent evidence stops verification. The separate export
`evidence.replay --export-batch N` is for a complete batch with no cone
projection and a vacant portable destination; it never overwrites the
included book.
