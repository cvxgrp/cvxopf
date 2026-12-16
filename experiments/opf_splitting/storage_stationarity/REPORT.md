# Ideal storage dual recovery on eight AC examples

**The sum of storage-bound errors across 24 device-hours is below
\(4.69\times 10^{-15}\) objective units** after joint recovery.
All 32 paired global AC intervals tightened. For the primary generator
source, the median width fell 21.1% and the worst width fell 8.5%.
The feasible points, physical models and costs did not change.

## What changed

The [predeclared design](LAB_NOTES.md) starts from the previous
[balanced renewable result](../renewable_stationarity/REPORT.md),
including its generator boundary recovery. There is one ideal battery
per example. We replay the same three hourly prices, network proof,
feasible upper witness and nonstorage terms. Four generator-margin
sources share those same 24 battery supports. No new optimization run.

The starting discrepancy from the separately rounded analytical
battery controls was 0.00032729129 objective units, summed over the
24 distinct hours. Each row adds one change to the previous row.

| Change | Remaining discrepancy | Share of starting discrepancy removed at this step |
|---|---:|---:|
| Balance disk multiplier and recover both squares | 0.00013181725 | 59.725% |
| Make remaining affine equations stationary | 0.00013180133 | 0.005% |
| Zero redundant local inventory prices | 0.00003625719 | 29.192% |
| Choose the cycling-cost split jointly with the disk | 4.685e−15 | 11.078% |

Each step tightened all 24 device bounds. After flooring the **complete**
hourly sum at \(10^{-10}\), the affine step tightened 21/32 AC
intervals and tied 11. Each other step tightened 32/32. The split
above depends on the order of the interventions.

## Constructing the dual

Positive battery power \(P\) means discharge. The original
[certificate](../device_substitution/REPORT.md) prices the terminal
equality at \(\gamma\). The constant \(\gamma(E_T-E_0)\) occurs once,
and each independent hour has effective real price \(p-\gamma\).
The emitted price is \(a=\mathrm{fl}(p-\gamma)\); subtract
\(S|a-(p-\gamma)|\) from the resulting lower bound. Neither this
charge nor the endpoint can be discarded.

The ideal battery has radius \(S=10\) MVA, a one-hour step, aging
cost \(w|P|\), and reactive price \(q\). In each independent support
problem, starting at 20 MWh permits every point on the disk without
violating the [0,40] MWh box. Removing the **dual prices** on these
redundant local bounds does not remove any physical constraint. The
three-hour feasible witness still ends at 18 MWh.

For a given signed aging split \(s\in[-w,w]\), the two nonnegative
multipliers for \(t-P,t+P\) are \((w+s)/2,(w-s)/2\).
These sum to \(w\), making the throughput coordinate stationary.
Set the cost epigraph multiplier to one, the export equality
multipliers to \(a,q\), and both local energy equality multipliers
to \(\nu=l-u\), where \(l,u\) price the lower and upper energy bounds.
The stationary cone tails must then be

\[
 d=-\tfrac12(a-\nu-s,q).
\]

The disk step alone keeps the archived tails. For all steps the two
square multipliers satisfy \(a_i+b_i=\lambda\) and
\(a_i-b_i=d_i^2/\lambda\) where \(\lambda\) is the shared multiplier
of \(S^2-z_P-z_Q\). Choose the smallest multiple of \(2^{-72}\)
at least \(\|d\|_2/S\); use zero pairs for zero tails. This minimizes
the disk intercept \(S^2\lambda+\|d\|_2^2/\lambda\) up to the
dyadic rounding. All 16 entries are retained as exact rationals.

The affine step keeps \(l,u\) and the previous signed split clipped
to its valid interval. Once \(l=u=0\), the remaining problem is

\[
 \underset{-w\le s\le w}{\operatorname{minimize}}\quad
 S\sqrt{(a-s)^2+q^2}.
\]

Its solution is the projection of \(a\) onto \([-w,w]\).
The [implementation](recover.py) uses this to construct a witness
for the actual CVXPY lift. It does not fill the lower bound from the
analytical formula or change a primal trajectory. **Stationarity
leaves a choice of duals**: the inventory and aging steps both
improve an already stationary witness.

## Independent error check

[Replay](evidence/replay.py) tests the multipliers against the emitted
and physical affine systems. It checks the cone and orthant conditions,
the stationarity equations for the selected rule and the direct bound
on the full physical representative box. Independently, the exact
one-hour support has square

\[
 H^2=S^2\big((|p-\gamma|-w)_+^2+q^2\big).
\]

For the stored lower bound \(-C\), verify \(C\ge0,\ C^2\ge H^2\).
For \(C>0\), \(H\ge H^2/C\), so an entirely rational enclosure is

\[
 0\le C-H\le\frac{C^2-H^2}{C+H^2/C}.
\]

The zero case has zero error. Summing the 24 nonnegative upper
bounds gives less than \(4.69\times10^{-15}\). This avoids cancellation
against the old analytical comparator. That implementation rounds the
norm upward separately; the joint witness is actually tighter in 23
hours by at most \(2.12\times10^{-21}\) each. Case30 ramp hour 3 was
the only nonzero price-conversion charge (\(1.78\times10^{-14}\));
the net discrepancy there was \(4.69\times10^{-15}\). In Case14 ramp
hour 2, \(a-w\approx9.47\times10^{-12}\); the joint witness agreed
with the old comparator within \(1.34\times10^{-21}\) without a
threshold heuristic.

## Global AC certificates

Small uniform generator margin, \(10^6(U-L)/L\) ppm, rounded upward.
The [existing upper proof](../certificate/UPPER.md) concerns a feasible
point near the saved center, with \(L\le p^\star\le f(x_{\rm feasible})\le U\).
A tighter interval does not mean dispatch or operating cost changed.

| Fixture | Previous | Disk | Stationary | Inventory | Joint |
|---|---:|---:|---:|---:|---:|
| Case9 ramp | 0.006067 | 0.004596 | 0.004596 | 0.003802 | 0.003511 |
| Case9 valley | 0.003888 | 0.002184 | 0.002184 | 0.001383 | 0.001090 |
| Tree9 ramp | 0.006116 | 0.004705 | 0.004705 | 0.003917 | 0.003629 |
| Tree9 valley | 0.003818 | 0.002117 | 0.002117 | 0.001338 | 0.001052 |
| Case14 ramp | 0.132659 | 0.131613 | 0.131613 | 0.131069 | 0.130797 |
| Case14 valley | 0.108418 | 0.107202 | 0.107202 | 0.106657 | 0.106457 |
| Case30 ramp | 0.306680 | 0.291089 | 0.291086 | 0.283261 | 0.280592 |
| Case30 valley | 0.115525 | 0.097542 | 0.097542 | 0.089599 | 0.086722 |

Sensitivity: median / maximum over eight cases, ppm, nearest six decimals.

| Generator source | Previous | Joint |
|---|---:|---:|
| Original 1e-7 | 0.066030 / 0.306685 | 0.054776 / 0.280597 |
| Capacity-scaled | 0.064233 / 0.306680 | 0.052020 / 0.280593 |
| Small uniform | 0.057267 / 0.306679 | 0.045175 / 0.280592 |
| Zero extra | 0.060433 / 0.306697 | 0.046748 / 0.280610 |

For Case30 ramp, the original analytical bracket accounts for 96.6%
of the remaining 0.000426706 absolute width. Of the extra 0.000014357,
renewables contribute 0.000005999, loads 0.000005828 and generation
0.000002530, up to hourly rounding. More storage polishing is unlikely
to help. Neither these numbers nor the analytical construction qualify
lossy storage, active local energy bounds, arbitrary CVXPY graphs or
the Arizona examples. This is a structure-specific dual construction,
not generic recovery by canonicalization alone.

## Reproduction

Run from the repository root with this local lab, the previous linked
books and their pinned original AC evidence. The revision alone does
not contain the untracked lab. Replay needs no ignored batch results.

```sh
uv sync --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.storage_stationarity.evidence.replay
```

For a fresh calculation choose a vacant batch number:

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.storage_stationarity.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.storage_stationarity.run verify 2
```

The serial script prints each case and writes immutable records under
`../results/storage_stationarity_NNN/`. Ctrl-C stops. Use `resume 2`
instead of `run 2` to check the setup and reuse completed hash-checked
receipts. Bad inputs, layout changes or audit failures stop processing.
`verify` reconstructs all results. `evidence.replay --export-batch N`
verifies a new book before publishing to a vacant destination; keep
the included book unchanged.
