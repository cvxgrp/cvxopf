# When the battery fills or empties, does its price have to change?

**In 16 of 18 three-hour problems, yes.** The canonical graph revealed
where the optimal inventory price had to rise or fall. The two controls
admitted a constant price. In one of these the battery reached full
capacity exactly, yet there was no marginal value to additional capacity
at that boundary.

These are **priced battery subproblems** with ideal storage, one-hour
intervals, a 10 MVA power disk and 8 MWh capacity. The first ten cases
are constructed controls. The last eight use the original examples'
battery-bus prices with a resized battery and different initial and
terminal inventories. No new AC dispatch or whole-network certificate
is implied.

## Results

The two internal boundaries can be interior (I), strictly full (U) or
strictly empty (L). Each combination was tested, with 4 MWh at each
endpoint. The algorithm received only the CVXPY sparse graph, cone
partition and direction. Selected values below are rounded; prices
are in objective units per MWh.

| Pattern | Energy path (MWh) | Recovered prices | Gain over common price |
|---|---|---|---:|
| II | 4 → 4 → 4 → 4 | 19.990, 19.990, 19.990 | 0 |
| IU | 4 → 6 → 8 → 4 | 20.214, 20.214, 27.554 | 37.112 |
| IL | 4 → 2 → 0 → 4 | 19.786, 19.786, 12.446 | 37.112 |
| UI | 4 → 8 → 6 → 4 | 20.446, 27.786, 27.786 | 37.112 |
| UU | 4 → 8 → 8 → 4 | 20.446, 27.990, 35.554 | 78.796 |
| UL | 4 → 8 → 0 → 4 | 20.446, 26.657, 20.446 | 9.622 |
| LI | 4 → 0 → 2 → 4 | 19.554, 12.214, 12.214 | 37.112 |
| LU | 4 → 0 → 8 → 4 | 19.554, 13.343, 19.554 | 9.622 |
| LL | 4 → 0 → 0 → 4 | 19.554, 11.990, 4.446 | 78.796 |
| Weak upper, I | 2 → 8 → 2 → 2 | 10, 10, 10 | 0 |

For the nine-pattern grid, start the real price at 20, then change it
by 0, +8 or −8 at the intended I, U or L boundary. Reactive prices
are (1, −1, 1) and the cycling cost rate is 0.01. Between contacts
the optimal power is constant by strict convexity with identical
local costs, giving linear energy interpolation. Independent checks
verify this trajectory and the corresponding price conditions. On
zero-power intervals the cycling cost has a kink. In particular II,
UU and LL have nonunique prices, so the reference checks an interval.

The weak example uses real prices (6.875, 13.125, 10), reactive prices
(4, 4, 4) and rate 0.125. At price 10 the exact optimum is
\(P=(-6,6,0)\), \(Q=(8,8,10)\), cost −140, with or without the
intermediate energy bounds. This analytical witness establishes
contact; the rounded feasible witness alone sits just below capacity.
The II control has cost −30 with or without the bounds.

## Eight archived price traces

Initial and terminal energies 5 and 3 MWh preserve the original net
discharge of 2 MWh. Ramp variants follow 5 → 8 → 8 → 3; valley
variants follow 5 → 0 → 8 → 3. All these jumps are necessary.

| Trace | Inventory prices | Gain (objective units) |
|---|---|---:|
| Case9 ramp | 17.084, 23.370, 29.994 | 75.464 |
| Case9 valley | 27.248, 15.959, 27.248 | 22.470 |
| Tree9 ramp | 17.447, 24.064, 31.159 | 78.948 |
| Tree9 valley | 28.167, 16.281, 28.167 | 23.611 |
| Case14 ramp | 34.376, 39.687, 40.563 | 41.025 |
| Case14 valley | 40.364, 33.203, 40.364 | 14.132 |
| Case30 ramp | 3.523, 3.706, 13.525 | 13.814 |
| Case30 valley | 3.944, 3.535, 3.944 | 0.597 |

On Case9 ramp the relaxed trajectory would reach 15.00 and 12.99 MWh.
Allowing the inventory price to change recovers the economic effect
of the missing energy limits. The gains here are improvements in a
lower bound at fixed prices, **not** demonstrated operating savings.

## Why price changes appear

Let \(P_t\) be positive for discharge, \(Q_t\) be reactive injection,
\(E_t\) be energy, \(a\) be the cycling rate, and \(p_t,q_t\) be the
real and reactive nodal prices. With one-hour intervals, minimize
\[
\sum_{t=0}^2 (a|P_t|-p_t P_t-q_t Q_t)
\]
subject to \(E_{t+1}=E_t-P_t\), \(P_t^2+Q_t^2\le S^2\),
\(0\le E_t\le K\) and fixed endpoints. With multiplier \(\gamma_t\)
on \(E_{t+1}-E_t+P_t=0\), stationarity at internal boundary \(t\)
gives
\[
\gamma_t-\gamma_{t-1}=u_t-\ell_t
\]
for upper and lower bound multipliers \(u_t,\ell_t\ge0\).
An upward jump requires a full battery; a downward jump requires
an empty one. A zero jump alone cannot establish that a bound is slack.

[Recovery](faces.py) starts from the [previous graph-only
method](../inventory_recovery/REPORT.md). It finds private columns
linking equality rows and their paired scalar bounds. Each possible
cut substitutes its lower or upper value into the two affine rows.
This separates the price searches on either side. After recovering
one price per connected span, reconstruct the proposed bound
multipliers, reject negative ones and check the full dual against the
uncut graph. Select the strongest verified bound including the no-cut
candidate. The algorithm never receives the pattern or original prices
of stored energy. Enumeration here costs three choices per internal
boundary; it is not a long-horizon algorithm.

For any prices the best physical lower bound at those prices is
\[
\gamma_2 E_3-\gamma_0 E_0+
 K\sum_{t=1}^2\min(0,\gamma_{t-1}-\gamma_t)
 - S\sum_{t=0}^2\sqrt{(\max\{|p_t-\gamma_t|-a,0\})^2+q_t^2}.
\]
The replay proves the emitted lower bound does not exceed this value
by squaring each nonnegative disk ceiling. It also checks the complete
canonical stationarity equations and cone memberships. The feasible
trajectories are verified independently in original units.

## What the gaps establish

With a single inventory price the capacity term vanishes. Any such
bound holds even if both internal energy boxes are removed. Keep
initial and final inventory, the dynamics, cycling costs and disks
in that relaxation. Let \([L,U]\) and \([B,C]\) be verified dual and
feasible objective intervals for the full and relaxed problems.
Then \(L-C\) is a guaranteed improvement of the recovered full bound
over **any** constant-price bound. The full-minus-relaxed optimal
value lies in \([L-C,U-B]\). Both problems have strict interior
points relative to the equalities (use constant discharge and zero
reactive power); strong duality also identifies the relaxed optimum
with the best constant-price bound. Tables show the common rounded
value, with analytical ties for II and the weak control.

We can also check that a price jump is necessary without trusting
the winning face. Eliminating reactive power leaves the stage term
\(-|q_t|\sqrt{S^2-P_t^2}\) in addition to the linear and cycling
costs. Its second derivative is at least \(|q_t|/S>0\), so every
optimal real power satisfies
\[
|P_t-P_t^\star|\le\sqrt{2S(U-L)/|q_t|}.
\]
The feasible witness need not maximize its reactive revenue for
this inequality. Its cost is an upper bound on the reduced cost.
These intervals constrain the two internal energies via the fixed
endpoints. Since \(K<S\), the real power stays strictly inside the
disk's real-axis range. Evaluate
\[
\gamma_t^\star\in p_t-
 |q_t|P_t^\star/\sqrt{S^2-(P_t^\star)^2}
 -a\,\partial |P_t^\star|
\]
over the power intervals, retaining the whole subgradient at zero.
Disjoint consecutive price intervals establish 28 necessary jumps:
18 upward and 10 downward. Seven states are provably interior and
the one weak contact follows from the exact control. This argument
uses nonzero reactive prices and is specific to the tested model.

## Replay and limitations

Both original and permuted layouts produced identical physical
schedules, dual vectors and bounds. Worst absolute gaps were below
\(3.79\times10^{-28}\) (full) and \(8.05\times10^{-25}\) (relaxed).
The 18 original-layout recoveries took 59.34 s total excluding assembly,
permutation controls, physical comparison and persistence. No external
solver calls. See the [lab notes](LAB_NOTES.md) for inputs, versions,
controls and batch identities.

Use the repo root with this local splitting lab, its preceding code
and the original `certificate/witnesses.json` and `certificate/bounds.csv`
inputs. The portable replay does not require the raw batch.

```sh
uv sync --locked --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.inventory_changes.evidence.replay
uv run --no-sync --extra dev python -B -m pytest -q experiments/opf_splitting/inventory_changes
```

To reproduce the searches in a fresh batch (choose any unused number):

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.inventory_changes.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.inventory_changes.run verify 2
```

Check the case counter or `experiments/opf_splitting/results/inventory_changes_002/`.
Ctrl-C stops the serial process. Replace `run 2` with `resume 2` to reuse
completed receipts under matching settings. The unfinished case is
recomputed. Failed scientific checks halt the run. Verification repeats
the numerical proposals; portable replay checks their saved evidence
without searching. The book was published using `evidence.replay
--export-batch 1` and cannot be overwritten by re-export.
