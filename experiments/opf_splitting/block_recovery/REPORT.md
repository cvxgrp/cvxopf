# Automatic decomposition of a combined CVXPY support graph

**All eight examples gave exactly the same AC lower bounds as
[isolated recovery](../canonical_recovery/REPORT.md).** The new
proposal routine was given one canonical graph per example. It did
not receive device boundaries. All 396 individual dual vectors and
physical contributions matched, including after randomly permuting
the canonical data. The gain here is removing manual partitioning
from dual recovery; the bounds did not change.

## Experiment

Each case has three hours. Reuse the archived prices, voltage proof,
upper witnesses, generator adjustments, battery inventory price and
physical accounting. Combine the original CVXPY expressions *before*
canonicalizing the joint set. Pool real and reactive exports separately
by hour, bus and exact effective price, with a single epigraph on total
cost. This allows co-located devices to share an output without losing
the battery's adjusted real price or Case14's reactive adjustment.
There are additional isolated canonicalizations for checking the
mapping. This is not a timing test of a single compilation pipeline.

The following sizes apply to **each** of the two operating conditions.

| Network | Joint rows × columns | Raw components | Largest component, rows: raw → pass 1 → pass 2 | Final blocks | AC width, ramp / valley (ppm) |
|---|---:|---:|---:|---:|---:|
| Case9 | 295 × 202 | 10 | 259 → 16 → 13 | 36 | 0.00007375 / 0.00011239 |
| Tree9 | 295 × 202 | 10 | 259 → 16 → 13 | 36 | 0.00007202 / 0.00012182 |
| Case14 | 517 × 376 | 7 | 493 → 16 → 13 | 72 | 0.130270 / 0.105970 |
| Case30 | 748 × 568 | 13 | 700 → 16 → 13 | 105 | 0.271151 / 0.076925 |

Width means \(10^6(U-L)/L\), where \(U\) is the original upper
endpoint and \(L\) is the checked lower endpoint. Counts below use
each case once, excluding permutation controls.

## Why separation works

For the priced support problem

\[
\begin{array}{ll}
\text{maximize} & w^T x \\
\text{subject to} & Ax+b \in K,
\end{array}
\]

a dual vector \(y\in K^*\) with \(A^T y+w=0\) gives
\(w^Tx=b^Ty-y^T(Ax+b)\leq b^Ty\). The nominal contribution to the
AC lower bound is therefore \(-b^Ty\).

The key observation is that the **aggregate cost can connect many
devices without creating an unknown tradeoff**. If column \(j\) occurs
only in scalar row \(i\), stationarity forces \(y_i=-w_j/A_{ij}\).
For example the total-cost epigraph has price \(-1\), coefficient
\(+1\), hence multiplier 1. Pay \(b_i y_i\) once, add \(A_{i:}^T y_i\)
to the remaining direction, and remove row \(i\) from the unknowns.
Check consistency and signs, and repeat. These are exact eliminations,
not a threshold on weak coefficients.

Connect remaining rows through shared columns and join all coordinates
of each second-order cone, including constant rows. The components
now have independent stationarity systems, cone constraints and costs.
A real joint constraint such as \(x_1+x_2\leq 1\) on two independently
bounded variables stays in the same component when its multiplier is
not fixed. In a negative control this changed the support from 14 to
8, exactly as expected.

Two passes determined 1,808 of 3,710 row multipliers. The other
1,902 rows separate into 498 blocks:

| Rows × columns | Count | Interpretation after mapping back |
|---|---:|---|
| 2 × 1 | 324 | 222 load fractions and 102 generator reactive powers |
| 5 × 2 | 102 | Generator real power and quadratic cost |
| 9 × 4 | 48 | Renewable real/reactive disk |
| 13 × 7 | 24 | Ideal battery, disk, inventory and cycling cost |

In particular, there are 102 more blocks than device-hours. Splitting
by device would miss the separability of the generator real and
reactive decisions. Recovery visited 2,508 active faces versus 5,628
for the prior isolated lifts. Original-order decomposition, recovery
and canonical checks took 0.417 s summed over eight cases; compilation,
physical transfer, permutation controls and persistence are excluded.
These counts and timings do not predict end-to-end speedup.

## What was verified

- [Assembly](combined.py) checks equality, orthant and SOC row roles,
  intercepts, and the multiset of complete sparse columns with their
  prices. This verifies the physical pullback up to column permutation,
  including repeated columns, for the pinned CVXPY layout.
- [Recovery](split.py) receives only the joint coefficients, cone
  partition and direction. It uses the unchanged small square-cone
  routine and rechecks all global equations exactly. The second arm
  shuffles rows, columns, cone order and cone tails, then undoes the
  permutation for checking. Coincidence of the duals is an observation,
  not an assumption about uniqueness.
- [Direct replay](evidence/replay.py) reconstructs the graphs and checks
  the stored multipliers with rational arithmetic, without running
  decomposition, recovery or an optimizer. It verifies both joint and
  individual stationarity, dual cones and intercepts. It bounds the
  physical affine expression on each representative box, retains all
  128 positive transfer charges, applies Case14 offsets and conversion
  fees, adds the battery endpoint once and rounds down each hour.
  The aggregate support error bound before flooring is below
  \(5.059\times10^{-10}\) objective units for either layout.

## Scope and next question

This automates partitioning of the **priced device subproblem**.
The graphs already use relaxed intertemporal inventory coupling, fixed
network prices and a separate network proof. There is no claim that
the entire AC problem separates, that a feasible dual must be optimal,
or that arbitrary CVXPY cones can be handled. The existing local
recovery rule rejects unsupported blocks (including large orthants
and independent moving square denominators). The physical mapping
still requires device knowledge.

A useful next test would retain battery inventory continuity and
terminal equality across all three hours. Measure what stays coupled
and whether its multipliers can be recovered without a supplied
inventory price. Keep the current priced relaxation as the comparator.

## Reproduction

See [LAB_NOTES.md](LAB_NOTES.md) for input identities, validation and
batch details. From the project root in the locked dev environment,
with Python assertions enabled:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.block_recovery.evidence.replay
uv run --no-sync --extra dev python -B -m pytest -q experiments/opf_splitting/block_recovery
```

For a fresh batch, use an unused positive number; `resume` only for
the same configuration after interruption. `verify` repeats both
layouts and compares the deterministic fields. The portable book is
immutable; exporting again to its existing path is not necessary.

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.block_recovery.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.block_recovery.run verify 2
```
