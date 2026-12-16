# Exact stationarity for the generator cost lift

Changing just two dual coordinates tightened **all 408** archived
generator bounds and all 32 corresponding global AC brackets. This is
a deterministic correction of saved multipliers, not a new dispatch
or a solver run. It eliminated the scaled Tree9 ramp outlier. It had
little effect on the worst small-uniform certificate, Case30 ramp.

## Experiment

[Predeclared comparison](LAB_NOTES.md): eight three-hour synthetic
AC examples, each under the four previous proposal margins. Small
uniform was the primary comparison. The same checked witnesses, including
earlier cone repairs, feed both corrections. The 294 nongenerator
device-hour witnesses, network terms, price inputs and feasible upper
witnesses never change. The [original AC interpretation](../certificate/REPORT.md)
holds: \(L\leq p^\star\leq f(x_{\rm feasible})\leq U\) for a feasible
point near each archived center with the same exact-data interpretation.
Widths are \(10^6(U-L)/L\) in ppm. They are not observed dispatch losses.

### Small uniform margin

Each entry is an upper bound rounded up to six decimal places.
Minimal means exact square stationarity with the smallest required
change to the dual constant. Boundary also removes any remaining
interior slack in this cone.

| Fixture | Archived | Minimal | Boundary |
|---|---:|---:|---:|
| Case9 ramp | 0.040156 | 0.019486 | 0.019429 |
| Case9 valley | 0.021533 | 0.017956 | 0.017946 |
| Tree9 ramp | 0.036996 | 0.016284 | 0.016273 |
| Tree9 valley | 0.028138 | 0.013412 | 0.013383 |
| Case14 ramp | 0.146917 | 0.142460 | 0.142444 |
| Case14 valley | 0.118901 | 0.118166 | 0.118141 |
| Case30 ramp | 0.442044 | 0.441815 | 0.441723 |
| Case30 valley | 0.260947 | 0.259478 | 0.259376 |

The summed generator shortfall from the old analytical infima fell
from 0.00114558 to 0.00012690 with minimal change and to 0.00012407
on the boundary, an 89.2% reduction overall. This isolates a large
benefit from stationarity itself on this arm.

### Sensitivity to the original proposal margin

Median / maximum over all eight cases (ppm, nearest six decimals).
No selection across arms. The rows reuse the same eight physical
examples, not 32 independent networks.

| Source | Archived | Minimal | Boundary |
|---|---:|---:|---:|
| Original 1e-7 | 0.464294 / 1.242769 | 0.366287 / 1.181966 | 0.077572 / 0.441728 |
| Capacity-scaled | 0.131081 / 1.547648 | 0.074177 / 0.441864 | 0.074172 / 0.441724 |
| Small uniform | 0.079528 / 0.442044 | 0.068826 / 0.441815 | 0.068784 / 0.441722 |
| Zero extra | 0.099109 / 0.443506 | 0.070563 / 0.441740 | 0.070561 / 0.441740 |

The minimal rule improved 269/408 and tied the rest. The larger
original margin leaves substantial slack even after minimal recovery;
the extra boundary step matters there. With boundary recovery, the
maximum width varies by less than 0.00002 ppm across all four sources.

The scaled Tree9 ramp gap went from 1.547648 to about 0.030200 ppm.
In hour three, the bounds at buses 2 and 3 improved by 0.018892 and
0.004147 objective units. Neither input required an earlier cone repair.

## Why the recovery works

CVXPY lifts the generator square to a variable \(z\) with
\((z+1,z-1,2P)\) in the second-order cone. Let its dual be
\((a,b,d)\), and let \(\lambda\) price the cost epigraph. Writing
\(u=a+b\), \(v=a-b\), the dual contributes \(uz+v+2dP\).
Cone membership is \(u,v\geq0,\ uv\geq d^2\). The coefficient of
\(z\) in the support residual is \(u-\lambda c_2\).

Keep \(d,\lambda\) and every other multiplier fixed. Set
\(u=\lambda c_2>0\). Either take \(v=\max(v_{\rm old},d^2/u)\)
or take \(v=d^2/u\). Then \(a=(u+v)/2,\ b=(u-v)/2\). This requires
only rational operations. The latter choice minimizes the constant
\(v\), hence maximizes the corrected lower bound for these fixed
coordinates. There is no general guarantee of improving on an input
with a nonzero residual; the savings on the residual can be offset by
increasing \(v\).

[Recovery](recover.py) checks the emitted and physical priced lifts
separately. On Case14 the previous rounded leaf-adjusted quadratic
coefficient is used and the offset and conversion charge are retained.
The correction zeros the square residual exactly in both lifts. All
other residuals and the coefficient transfer charge remain the same.
For the existing box stationarity charge \(C\), the bound gain is
\(v_{\rm old}-v+C_{\rm old}-C_{\rm new}\), checked without rounding.
The full hourly lower sum is floored once at \(10^{-10}\) as before.
Analytical infima are comparison controls only.

## What remains

In the small-uniform boundary result, the original analytical bracket
accounts for 61.4% of the Case30 ramp width, the unchanged renewable
bounds 31.5%, and dispatchable generators only 0.38%. On Case30 valley
the corresponding shares are 29.7%, 57.0% and 0.74%. Storage and load
bounds account for the rest, up to hourly rounding. The next device
worth studying is the renewable P/Q disk. Its square multipliers share a
disk constraint rather than a cost, so this experiment does not establish
the appropriate recovery rule for it. No extrapolation to Arizona or
general CVXPY graphs is implied.

## Reproduction

From this lab snapshot, keep both pinned books in the [log](LAB_NOTES.md)
and their original certificate inputs. No raw results needed:

```sh
uv sync --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.square_stationarity.evidence.replay
```

The [portable replay](evidence/replay.py) substitutes only the two
stored coordinates and checks physical inequalities directly over
the representative boxes. It checks stationarity and the rule defining
each mode, reconstructs hourly floors and verifies all bounds without
the recovery function, solver or two-charge routine.

Optional fresh calculation with a vacant batch number:

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.square_stationarity.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.square_stationarity.run verify 2
```

The serial job prints each completed case. Setup, immutable receipts
and summary go to `../results/square_stationarity_NNN/`. Ctrl-C stops
it; replace `run 2` with `resume 2` to check the setup and reuse
hash-checked receipts. Only missing cases are recomputed. `verify`
reconstructs all results. `evidence.replay --export-batch N` verifies
before publishing to a vacant book path; do not replace the included
book. No optimization work or time budget is carried over.
