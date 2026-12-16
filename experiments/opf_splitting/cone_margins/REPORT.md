# Generator dual margins and the width of AC certificates

A smaller **uniform** margin tightened all 102 generator bounds and
all eight [AC objective brackets](../device_substitution/REPORT.md).
The median certified width fell from 0.4643 to 0.0795 parts per million.
Scaling by each generator's power range improved seven brackets but
made the eighth worse. Zero extra margin was competitive. These results
favor reducing the margin, not a particular formula for allocating it.

## Paired experiment

For generator output \(P\) in MW, the cost lift has cone coordinates
\((1+P^2,P^2-1,2P)\). Its dual cone coordinates \(a,v\) must satisfy
\(a\geq\|v\|_2\). We ask the proposal solver for
\(a\geq\|v\|_2+\mu\). A head shift of \(\mu\) contributes
\(\mu(1+P^2)\) to complementarity at the physical representative.
Choosing \(\mu=10^{-7}/(1+\max(P_{\min}^2,P_{\max}^2))\) therefore
limits the contribution of the requested shift to \(10^{-7}\).
The solver need not attain that shift, and this calculation does not
control stationarity errors.

The [protocol](LAB_NOTES.md) compares the archived uniform \(10^{-7}\)
with that scaled rule, a uniform control at the same mean request
(\(1.8934954766273708\,10^{-11}\)), and zero. The same additional
cone row is present even at zero. Scalar inequality margins stay at
\(10^{-7}\). CLARABEL options, prices (including Case14 leaf prices),
network and upper proofs, and the other 294 device-hour witnesses stay
fixed. There were 306 new small dual solves and no new AC solves.

## Certified widths

For each of the eight synthetic three-hour problems, \(L\leq p^\star
\leq f(x_{\rm feasible})\leq U\). Entries are \(10^6(U-L)/L\), rounded
up independently. The proof applies to the same physical inputs and
nearby feasible dispatch as the [previous certificate](../certificate/REPORT.md).
It measures uncertainty about optimality, not a change in dispatch.
No case-by-case selection was used.

| Problem | Previous | Scaled | Uniform, small | Zero |
|---|---:|---:|---:|---:|
| Case9 ramp | 0.483894 | 0.103986 | 0.040156 | 0.045353 |
| Case9 valley | 0.405867 | 0.045570 | 0.021533 | 0.033978 |
| Tree9 ramp | 0.374402 | 1.547648 | 0.036996 | 0.020887 |
| Tree9 valley | 0.444695 | 0.024961 | 0.028138 | 0.061724 |
| Case14 ramp | 0.507179 | 0.143162 | 0.146917 | 0.151824 |
| Case14 valley | 0.441681 | 0.119001 | 0.118901 | 0.136495 |
| Case30 ramp | 1.242769 | 0.442026 | 0.442044 | 0.443506 |
| Case30 valley | 1.137797 | 0.261289 | 0.260947 | 0.260567 |

The small uniform arm gave the lowest median and maximum, not the
lowest width in every case. The original analytical device bounds
remain tighter (worst case 0.272 ppm).

## Why exact verification matters

Per 102 generator-hour proposals, raw margin attainment is checked
exactly at the requested binary64 value. Head repairs are needed only
for violation of the actual cone, not of the requested margin. Shortfall
is the sum of the analytical generator infima minus the checked generator
lower bounds in objective units, before the unchanged hourly rounding.

| Arm | Improved vs previous | Met requested SOC margin | Needed head repair | `optimal_inaccurate` | Shortfall |
|---|---:|---:|---:|---:|---:|
| Scaled | 99 | 29 | 46 | 43 | 0.0253053 |
| Uniform, small | 102 | 22 | 39 | 46 | 0.0011456 |
| Zero | 100 | 43 | 59 | 51 | 0.0021724 |

All 306 ultimately passed direct rational checks. The uniform arm cut
the previous pooled shortfall of 0.0425673 by 97.3%. About 85% of its
remaining shortfall is residual conservatism rather than interior cone
slack. The requested uniform shift is below the solver's feasibility
tolerance. Its numerical value is not a recommended general default.

The scaled Tree9 ramp outlier comes principally from buses 2 and 3 in
hour 3. Neither dual needed projection. The stationarity residuals on
the lifted square coordinate were \(2.10235\,10^{-7}\) and
\(6.18585\,10^{-8}\). The corresponding upper limits were
\(300^2\) and \(270^2\). Multiplication alone contributes 0.01892
and 0.00451 to the box correction. Charges differ from net shortfall
because the uncorrected dual is not necessarily a bound. These two
units account for about 92% of pooled scaled generator shortfall.

The next numerical question is how to reduce the lifted-square
stationarity charge, for example by enforcing that coordinate's
stationarity during dual recovery. These data do not establish a
best margin, performance on Arizona, or validity without repair and
the independent physical check.

## Reproduction

Use this lab snapshot including the original certificate files and
[prior book](../device_substitution/evidence/witnesses.json).
The [new book](evidence/witnesses.json) contains the setup, raw changes,
final rational multipliers and all new lower endpoints. To verify
without any raw runs from the repository root:

```sh
uv sync --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.cone_margins.evidence.replay
```

For a fresh batch, use an unused ID and the same environment:

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.cone_margins.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.cone_margins.run verify 2
```

Reports print after each case. See `../results/cone_margins_NNN/` for
immutable setup, individual proposals, case receipts and summary.
Stop with Ctrl-C. Use `resume 2` in place of `run 2` to reuse and
recheck published records and compute missing ones, never retrying
published failures. An interrupted unpublished proposal may be repeated;
its elapsed time is unknown. No external workers. The batch uses
the archived package versions, options and source hashes. The portable
checker uses the physical inequality directly without fitting, solving
or repairing. `evidence.replay --export-batch N` checks completed raw
records and publishes only to a vacant book path.
