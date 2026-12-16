# Recovering an inventory price from the CVXPY graph

All eight three-hour examples recovered the inventory multiplier without
supplying it. Each returned dual was verified on the entire joint
graph and in physical units. For each **priced battery subproblem**
a feasible trajectory and a dual bound bracket the minimum to less
than \(1.35\times10^{-32}\) objective units. That number is **not**
the AC optimality gap. The largest AC certificate width is still
about 0.271151 ppm.

## Results

The two layouts agreed exactly after undoing the permutation. Columns:
recovered price per MWh, absolute difference from the archived price,
battery feasible cost minus dual lower bound, unrounded improvement of
the battery lower bound, and change in the AC lower bound measured in
\(10^{-10}\) ticks. Values rounded for display.

| Case | Price | Absolute difference | Battery gap | Raw gain | AC ticks |
|---|---:|---:|---:|---:|---:|
| Case9 ramp | 23.3561087505 | 1.47e−8 | 5.18e−35 | 1.55e−14 | +1 |
| Case9 valley | 27.2268570095 | 3.11e−8 | 2.98e−35 | 3.94e−14 | +1 |
| Tree9 ramp | 24.0416097785 | 6.71e−10 | 2.68e−35 | 1.98e−17 | 0 |
| Tree9 valley | 28.1189722782 | 1.08e−7 | 7.14e−35 | 2.14e−13 | 0 |
| Case14 ramp | 39.6866150477 | 2.86e−12 | 1.35e−32 | 6.46e−13 | −1 |
| Case14 valley | 40.3627994130 | 3.70e−9 | 1.10e−35 | 1.70e−14 | −1 |
| Case30 ramp | 3.6984711448 | 7.68e−9 | 3.37e−33 | 1.69e−14 | −1 |
| Case30 valley | 3.9392852104 | 6.01e−8 | 1.85e−35 | 6.39e−13 | −1 |

All gains are smaller than one reporting tick. The new price moves
contributions between hours. Rounding down each hour separately can
therefore move the reported sum in either direction. Exact replay
checks that the entire discrepancy equals the change in discarded
remainders. The 372 nonbattery contributions did not change.

## What the graph tells us

The [previous experiment](../block_recovery/REPORT.md) supplied one
inventory price and used three independent one-hour supports. This time
[the assembler](joint.py) gives the native ideal battery all three
periods at once and keeps its initial condition, three recurrences,
terminal equality, energy bounds, real/reactive disks and cycling cost.
It joins these expressions to the other devices before CVXPY
canonicalization. All battery power exports carry unadjusted nodal
prices. The old price, endpoint term and analytical controls are
excluded from the input to assembly. The archived nodal prices, network
proof and upper witnesses are fixed; the nodal prices themselves were
originally fitted together with an inventory price.

[Recovery](separator.py) sees only \(A,b,K,w\) for the support of
\(Ax+b\in K\) in direction \(w\). It seeks \(y\in K^*\) satisfying
\(A^T y+w=0\); then \(-b^T y\) is a lower bound on the negative support.
After propagating scalar prices from singleton columns, each example
has one 38-row, 19-column connected block beyond the previous method's
size limit. The algorithm identifies private columns that occur in
equalities and, at most, individual scalar bounds. It tries zero
multipliers for these bounds and solves the private stationarity
equations by rational elimination. This is a proposed dual face; the
original inequalities are still present and checked.

Here four private columns constrain five equality multipliers. The
one remaining degree of freedom is the price of stored energy.
Fix it and the remaining equations split into three independent
9-row, 5-column problems. The same small square-cone recovery routine
evaluates them. A scalar Fibonacci search selects a checked candidate
from the sampled prices. No analytical battery expression, previous
price, reference dual or family label enters this search.

## Physical interpretation and independent check

With one-hour intervals, positive discharge \(P_t\), reactive power
\(Q_t\), prices \(p_t,q_t\), cycling weight \(a\), and rating \(S\),
the battery minimizes
\[
\sum_{t=0}^2 (a|P_t|-p_tP_t-q_tQ_t)
\]
subject to \(P_t^2+Q_t^2\leq S^2\), \(E_{t+1}=E_t-P_t\),
\(0\leq E_t\leq40\), \(E_0=20\), \(E_3=18\).
Since \(S=10\), the first and last transitions imply \(E_1\in[10,30]\)
and \(E_2\in[8,28]\). The energy bounds cannot bind. In this graph's
row orientation the multipliers for the initial condition and the three
transitions are all \(\gamma\), and the terminal multiplier is
\(-\gamma\). For any such price the physical lower bound is
\[
\gamma(E_3-E_0)-S\sum_{t=0}^2
\sqrt{(\max\{|p_t-\gamma|-a,0\})^2+q_t^2}.
\]
The endpoint is already included in the joint dual; do not add the
old endpoint or the old price conversion charge. For reporting we
assign this contribution to hour zero, as before.

[Direct replay](evidence/replay.py) verifies canonical and physical
stationarity, cone membership, hourly support inequalities and the
full cost. Independently, [contact reconstruction](contact.py) computes
power from the disk support at the proposed price, rounds it on a
rational grid, corrects the real power with most headroom to close
the terminal balance, and rounds reactive power inward. The stored
trajectory is checked directly for every constraint and its cost
evaluated with the original prices. Thus the **primal and dual values**
certify the reported battery width; there is no assumption that the
search exactly minimizes its rounded objective. The trajectory is not
an AC-feasible dispatch for the whole system.

The eight original layouts took 5.019 s summed over recovery, including
1,186 price samples and global canonical checks. This excludes graph
assembly, permutation controls, physical replay and persistence.
No new OPF or external optimization solver calls. This is evidence
for automation on this class, not a performance comparison. An active
intermediate energy bound can require different prices on either side.
That is the next meaningful test; the present search does not discover
such a change. Lossy storage and arbitrary horizons remain untested.

## Reproduce

From the repo root with the complete local splitting lab, including
the previous linked witness books and their pinned inputs (not just
the Git commit). The ignored raw batches are unnecessary. Use the
locked dev environment, assertions enabled. [Notes](LAB_NOTES.md)
record versions and identities.

```sh
uv sync --locked --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.inventory_recovery.evidence.replay
uv run --no-sync --extra dev python -B -m pytest -q experiments/opf_splitting/inventory_recovery
```

To recompute independently, use an unused batch number:

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.inventory_recovery.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.inventory_recovery.run verify 2
```

Watch the case counter or inspect `experiments/opf_splitting/results/inventory_recovery_002/`.
Ctrl-C stops this short serial run. Replace `run 2` with `resume 2`
on the first command to reuse immutable complete receipts under the
same inputs and settings. Incomplete cases are recomputed. Unsupported
graphs, failed audits or publication errors stop progress. Verification
recalculates both layouts, excluding timing from equality. The local
[evidence book](evidence/witnesses.json) was exported with
`evidence.replay --export-batch 1`; this will not overwrite an existing
book.
