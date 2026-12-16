# First-order check of archived AC endpoints

**Post hoc, 2026-12-11.** The loss-priced steps reached points with small
first-order residuals on the original AC economics. A correction that only
minimized movement often passed the same physical checks without doing so.
For example, from the same eight recovered SOCP starts, the median residual
was 2.64e−6 with loss pricing versus 0.408 with proximity. This comparison
includes the fourth-step proximity rescue and stops at the first physical
pass. It does not establish local or global optimality.

## Results

The [replay](stationarity.py) checks each returned endpoint against the
original AC/service audit and direct MATPOWER power and cost calculations.
The [CSV](stationarity.csv) retains 177 records including 34 physical misses
and four solver failures; only 139 accepted endpoints have diagnostics.
These are repeated starts on eight synthetic three-hour cases, not independent
systems. The seven seed-only passes in trust_003 and the separate fourth-call
pass in trust_004 give eight endpoints, keeping the original miss visible.

| Endpoint group | Checked / attempted | Median relative residual | Maximum | Median, tight / loose activity band |
|---|---:|---:|---:|---:|
| Direct IPOPT | 8/8 | 8.16e−6 | 4.69e−4 | 6.10e−5 / 4.28e−6 |
| Proximity, seed only (through fourth) | 8/8 | 0.408 | 0.486 | 0.408 / 0.408 |
| Proximity, 10–100 proximal calls | 32/32 | 0.569 | 17.4 | 0.391 / 0.194 |
| Economic, no loss term | 5/40 | 4.16e−8 | 2.74e−4 | 4.16e−8 / 9.23e−9 |
| Loss-priced, 0–100 calls | 40/40 | 5.51e−7 | 6.20e−4 | 1.06e−6 / 3.40e−6 |
| Cold: flat | 6/8 | 2.71e−5 | 4.97e−4 | 2.71e−5 / 2.29e−5 |
| Cold: angle | 8/8 | 6.84e−6 | 4.20e−4 | 3.59e−6 / 3.66e−6 |
| Cold: forest, common price | 8/8 | 1.29e−6 | 3.38e−5 | 1.81e−6 / 2.65e−6 |
| Reuse: prepared | 8/8 | 6.84e−6 | 4.20e−4 | 3.59e−6 / 3.66e−6 |
| Reuse: unprepared, fresh | 8/8 | 2.24e−4 | 0.492 | 4.57e−3 / 7.46e−6 |
| Reuse: unprepared, DPP | 8/8 | 9.24e−7 | 8.52e−4 | 0.178 / 5.17e−6 |

## What is measured

No solver dual vectors were retained for these arms. At the final voltage
and dispatch, differentiate the **nonlinear AC** objective and constraints,
not the earlier tangent, its box or its step penalty. Use rectangular voltage
times base MVA and all generator, storage and renewable P/Q in MW/MVAr.
The objective is quadratic generation plus battery throughput. Battery power
is nonzero at every evaluated hour. Eliminate ideal energy recurrence: all
energy bounds are strictly slack, leaving sum of discharge equal to initial
minus terminal MWh at one-hour intervals.

Equality normals include P/Q balances (network injection + demand − supplied
power), zero reference imaginary voltage, terminal energy and renewable P
at zero availability; renewable Q remains free within its rating. For
inequalities written g ≤ 0, include generator boxes, nonfixed renewable P
bounds, renewable and battery disks, voltage magnitudes and both thermal
ends within 1e−4 MW/MVAr/MVA of a face. Use base MVA times voltage magnitude
for this test (1e−6 pu on these cases). Repeat at 1e−5 and 1e−3 in the
same scaled units. These bands select normals; they do not change acceptance.

Project −∇f onto the span of the unit-length selected normals by SVD
(relative cutoff 1e−11). Undo row normalization to obtain multipliers.
The unrestricted residual is `span`. Keep equality multipliers free, replace
negative inequality multipliers by zero **without refitting**, and set
inactive multipliers to zero. Report `relative` =
‖∇f + Jᵀλ‖₂ / ‖∇f‖₂ after this sign check, and `complementarity` =
max |λᵢgᵢ| in cost units. The latter was ≤2.25e−5 on all 40 loss-priced
points. Negative counts and worst family refer to the unrestricted fit.
The equality and inequality maxima are raw diagnostics in the stated row
units, not a common physical tolerance.

Use the same no-shed face on all trajectories, including IPOPT (maximum
archived absolute shed fraction 5.12e−11). For each positive-P load, the
lower-bound multiplier per MW shed would be 10,000 − λP − (Q/P)λQ under
these balance signs; the smallest is above 9,956 at the main width.
This tests the sign separately without letting a large shedding penalty
dominate the gradient norm. Original signed costs and audits are unchanged.

## Limitations and replay

A small sign-correct residual with small complementarity is evidence of
approximate first-order consistency in these coordinates. A large value
can reflect a missed face or a poor multiplier estimate. Clipping can break
cancellation between nearly parallel normals and even yield a ratio above
one. For fresh unprepared Case9 ramp the main ratio is 0.492, versus
8.64e−5 at the loose width. Do not rank algorithms by these residuals,
especially across different success populations, or infer convergence
from one endpoint. This is a diagnostic, not an additional stopping gate.

From the repository root, using the original ignored archives and one
numerical thread per backend as in [LAB_NOTES.md](LAB_NOTES.md):

```sh
uv run --extra dev python -B -m experiments.opf_splitting.trust.stationarity
uv run --extra dev python -B -m pytest -q experiments/opf_splitting/trust/test_stationarity.py
```

The first command prints the CSV. The tests check all derivative rows
against centered differences, sign handling, assumptions and archived
coverage. Neither command runs an optimizer.
