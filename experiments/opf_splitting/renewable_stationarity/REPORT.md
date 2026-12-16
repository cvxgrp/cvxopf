# Recovering the renewable P/Q disk dual

All 48 renewable device bounds tightened, as did all 32 corresponding
AC brackets. **Removing square residuals alone gave little improvement.**
On these examples it recovered 0.19% of the shortfall relative to the
analytical renewable supports. Keeping stationarity and moving to the
cone boundaries recovered 45.4%. Adjusting the shared disk multiplier
as well recovered 97.2%. These are improvements in lower bounds, not
changes to dispatch, cost incurred, or the feasible AC witnesses.

## Paired design

[Lab notes](LAB_NOTES.md) record the comparison before the calculation.
We used eight three-hour synthetic examples, two renewables per hour.
For each of four previous generator-margin sources, start from the
[generator boundary recovery](../square_stationarity/REPORT.md).
All four reuse the same 48 renewable witnesses. We did not choose the
best source per case. Network prices and proofs, the physical upper
witness, all nonrenewable device terms, and the availability prices
are held fixed. No solver calls.

The [original AC interpretation](../certificate/REPORT.md) applies:
\(L \le p^\star \le f(x_{\rm feasible}) \le U\), for a feasible point
near the saved center under the same exact-data conventions.
Widths are \(10^6(U-L)/L\) ppm. The small-uniform comparison below
rounds widths **up** to six decimals. Equal displayed entries can
differ before rounding.

| Fixture | Previous | Minimal | Boundary | Balanced |
|---|---:|---:|---:|---:|
| Case9 ramp | 0.019429 | 0.019427 | 0.014087 | 0.006067 |
| Case9 valley | 0.017946 | 0.017943 | 0.012191 | 0.003888 |
| Tree9 ramp | 0.016273 | 0.016273 | 0.006117 | 0.006116 |
| Tree9 valley | 0.013383 | 0.013252 | 0.003818 | 0.003818 |
| Case14 ramp | 0.142444 | 0.142444 | 0.140403 | 0.132659 |
| Case14 valley | 0.118141 | 0.118099 | 0.116024 | 0.108418 |
| Case30 ramp | 0.441723 | 0.441721 | 0.388885 | 0.306680 |
| Case30 valley | 0.259376 | 0.259375 | 0.198331 | 0.115525 |

## Why the shared multiplier matters

The physical constraint \(P^2+Q^2\le R^2\) becomes two lifted
cones \((z_i+1,z_i-1,2x_i)\) with \(x=(P,Q)\), coupled by
\(R^2-z_P-z_Q\ge0\). For the duals \((a_i,b_i,d_i)\), write
\(u_i=a_i+b_i,\ v_i=a_i-b_i\). Dual feasibility is
\(u_i,v_i\ge0,\ u_iv_i\ge d_i^2\). Stationarity in both squares sets
\(u_P=u_Q=\lambda\), where \(\lambda\) multiplies the shared inequality.
The two tails \(d_i\) remain fixed, so the coefficients on \(P,Q\) do
not change. The part of the affine upper bound we can reduce is

\[
R^2\lambda+v_P+v_Q.
\]

- **Minimal** keeps the original positive \(\lambda\) and sets
  \(v_i=\max(v_i^{old},d_i^2/\lambda)\). In all 48 witnesses this
  left both constants unchanged. Only the residual charge fell.
- **Boundary** (primary) keeps the same \(\lambda\) and sets
  \(v_i=d_i^2/\lambda\). Removing interior slack helps even if
  the old residual cost was zero.
- **Balanced** also minimizes \(R^2\lambda+\|d\|_2^2/\lambda\).
  For nonzero tails the minimizer is \(\|d\|_2/R\), with value
  \(2R\|d\|_2\): the support function of the disk in direction
  \(2d\). Round the multiplier upward on a \(2^{-72}\) grid and
  recompute both boundary pairs as exact fractions. The excess
  above this minimum is at most \(R^2 2^{-72}\). Zero tails allow
  the zero witness. Availability bounds still apply separately.

Thus one scalar calculation can recover the tight disk term for
fixed tails. It does not optimize the other dual variables or
guarantee improvement on an arbitrary nonstationary starting witness.

## Accounting and limitations

Summed once over the 48 device-hours, in objective units. The shortfall
is the analytical device lower bound minus the generated bound, before
hourly flooring. Gains are relative to the unmodified renewable duals.

| Rule | Improved / tied | Shortfall | Charge relief | Nominal gain |
|---|---:|---:|---:|---:|
| Previous | — | 0.001607720 | — | — |
| Minimal | 33 / 15 | 0.001604740 | 0.000002980 | 0 |
| Boundary | 48 / 0 | 0.000877659 | 0.000002980 | 0.000727081 |
| Balanced | 48 / 0 | 0.000045795 | 0.000002980 | 0.001558945 |

The balanced nominal gain includes a **0.001621432** reduction in
the disk intercept and a **0.000062487** increase in cone constants.
[Recovery](recover.py) verifies this identity exactly, checks both
square residuals in the emitted and physical models, and retains the
transfer charge and all other residuals. Total lower bounds are floored
once per hour on the previous \(10^{-10}\) grid.

Post-hoc split of the incremental balanced-over-boundary gain by
available real power, not actual dispatch: 0.000626698 for 24 partial
hours, 0.000205165 for eight zero hours, and just \(9.56\times10^{-11}\)
for 16 hours at full availability. These are device-hours. Reactive
power remains available when the real-power cap is zero. This pattern
is descriptive; it does not establish a rule for other cases.

Median / maximum widths across the eight examples, nearest ppm
to six decimals:

| Generator source | Previous | Boundary | Balanced |
|---|---:|---:|---:|
| Original 1e-7 | 0.077572 / 0.441728 | 0.073843 / 0.388890 | 0.066030 / 0.306685 |
| Capacity-scaled | 0.074172 / 0.441724 | 0.068036 / 0.388886 | 0.064233 / 0.306680 |
| Small uniform | 0.068784 / 0.441722 | 0.065055 / 0.388885 | 0.057267 / 0.306679 |
| Zero extra | 0.070561 / 0.441740 | 0.066832 / 0.388902 | 0.060433 / 0.306697 |

Small-uniform Case30 ramp remains widest. Of its 0.000466378
absolute width, 0.000412348 (88.4%) was already present with analytical
device bounds. Of the extra 0.000054029, storage contributes 0.000039672,
renewables 0.000005999, loads 0.000005828 and generators 0.000002530,
up to rounding. Storage is the next device to examine, but even perfect
device recovery at these fixed prices would return us to roughly
0.27115 ppm on this case. These results are for the checked graph
layout and fixtures only; no general CVXPY or Arizona claim.

## Reproduction

From the repository root with this local lab, including its pinned
analytical, device, cone-margin and generator books (see [notes](LAB_NOTES.md)).
The Git revision alone does not include the untracked lab. No ignored
batch outputs required. Use the locked development environment.

```sh
uv sync --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.renewable_stationarity.evidence.replay
```

[Replay](evidence/replay.py) substitutes the five saved rational
multipliers into the original device duals, checks the declared rule
and direct physical inequalities over the representative boxes, then
reconstructs the AC intervals. It uses no solve, recovery, or two-charge
routine. To repeat the dual calculation with a vacant batch number:

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.renewable_stationarity.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.renewable_stationarity.run verify 2
```

The serial CLI prints each case and writes immutable receipts under
`../results/renewable_stationarity_NNN/`. Ctrl-C stops; use `resume 2`
instead of `run 2` to check the configuration and reuse verified cases.
Input drift or audit failure stops processing. `verify` recalculates
every case. `evidence.replay --export-batch N` verifies a new book
before publishing to a vacant path; leave the included book intact.
