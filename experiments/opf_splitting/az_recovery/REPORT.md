# Automatic inventory duals on Arizona Week003

**The graph-only search achieved the best possible active-battery
contribution at the archived, refined nodal prices.** All 12 priced
subproblems have an exact match between feasible cost and verified dual
bound. The gain over the archived AC lower bound was $0.0000003272.
The remaining 4.46 cents of uncertainty cannot be removed by improving
the active-battery support at those prices.

This is the 730-bus July 15–21 model with ideal storage and throughput
pricing, not a new network dispatch. Each of the 12 units has its own
169 energy boundaries, half-full endpoints and no midnight reset.
The [source model](../../gridsfm_arizona/day_model.py) uses rectangular
P/Q limits. Battery Q is already in the conventional term. We changed
only the active-battery term in the [previous proof](../az_certificate/REPORT.md).

## Matched results

| Inventory-price proposal | AC gap ($, rounded) | Shortfall from best battery contribution ($) |
|---|---:|---:|
| Archived, before network-price refit | 0.044632575587 | 3.2723192e−7 |
| Fresh analytical LP | 0.044632575569 | 3.2721348e−7 |
| Automatic, from the CVXPY graph | 0.044632248355 | 0 exactly |

All three use **the same network prices after the hour-160 refit**.
Only the first inventory vector predates that refit. Each yields the
same outward-rounded AC interval **[$21,799,059.821202, $21,799,059.865835]**.
The width rounds up independently to $0.044633. This bounds the
suboptimality of a verified nearby feasible dispatch. It does not
establish equality to the AC global minimum or measure actual savings.

We checked the historical hourly hashes, physical inputs, all 168 local
existence proofs, voltage Gram witnesses and conventional supports, and
the replacement hour-160 lower witness. The old first-pass width was
$2.116881. The large tightening was already in the network refit; the
active-price change at battery buses was below 4.18e−12 $/MWh. Only two
entries in the fresh LP inventory vector changed, both on #84.
The original checker converts inventory prices to binary64; a separate
pass through that API cost the exact automatic bound $4.33e−11 (rounded).

Aggregate times for 12 devices in one serial run: 0.050 s to assemble
and canonicalize the graphs, 0.379 s for graph-only recovery including
the exact stationarity check, 0.050 s for the fresh hand-assembled LPs.
The separate permutation control took 0.419 s. Excludes imports, network
proofs, independent checks and persistence. These are single observations,
not a speed advantage over the LP. The original AC solve was not repeated.

## What the graph supplies

The [physical adapter](physical.py) exposes net MW and total MWh of
throughput as support coordinates, with direction (nodal prices, −0.01).
It preserves per-unit P and the original discharge epigraph. For one-hour
periods the export is 100 P and throughput is 100 times the sum of
2D − P, where D ≥ 0 and D ≥ P. We keep the original binary64 inputs
as exact numbers and apply the tariff in the direction, so 0.01 times
100 is not rounded before verification. Fixed endpoints and the entire
weekly inventory graph are retained.

[Recovery](recovery.py) sees just the sparse canonical graph and direction.
After singleton elimination it finds the ordered path and two marginal
support slopes per interval by incidence. With the endpoints fixed,
sort these slopes and allocate energy in decreasing order until the
required net export is met. If an interior energy bound is violated,
split the span at the largest exact violation and apply the same rule
to each child. The [clipping argument](../long_breakpoints/REPORT.md)
without strict convexity gives existence of a compatible optimum at the
selected contact: clipping a feasible optimum cannot raise cost. It need
not force every optimum to touch. There is no finite-difference step.

The algorithm propagates allowable prices across the resulting contacts.
The final check requires a nonnegative multiplier on each inequality,
exact canonical stationarity, a feasible lifted point and equality
of support values in original units. Both graph layouts gave the same
mapped results on each unit. This is a structured algorithm for this
affine chain and hinge, not an arbitrary CVXPY graph solver.

## Different prices, one priced schedule

There were 1,031 recursive splits and 1,025 nonzero price jumps (454 up,
571 down). The exact priced schedules touched full at 685 and empty at
851 interior device-boundaries. These counts need not coincide: an energy
bound can be active with zero multiplier, and sorting alone can produce
a contact without a split.

A second exact construction using high rather than low supporting
prices differs at **1,571 of 2,016** entries, including 895 by at least
one cent/MWh. Both price vectors close the priced gap exactly for every
battery. Conversely, every optimal priced schedule must touch the same
bound at each nonzero jump. The endpoints and these contacts, propagated
across hours where the power minimizer is unique, pin **2,028/2,028**
energy states even though 1,037 local powers sit at a price kink.
This proves uniqueness of the priced active schedules at the specified
coefficients, not uniqueness of AC dispatch, reactive power or prices.

Some differences also reflect sensitivity to tiny input changes.
The largest automatic vs fresh LP price differences, $0.7692 and
$0.7381/MWh, are on #51 and #57 in hour 167. At maximum charge, the
exact binary64 limits 100 × 0.30 and 100 × 0.15 fall short of 30 and
15 MW by about 1.11e−15 and 5.55e−16 MW. The preceding optimal states
are positive by those amounts in MWh, so the price must stay constant
across that boundary. Rounding those products to 30 and 15 allows
contact at zero and a price drop. This illustrates why equality of
individual prices would make a poor accuracy criterion.

## Reproduction

From the repository root, the [compact book](evidence/witnesses.json.gz)
and [standard-library replay](evidence/replay.py) suffice for all
physical battery comparisons and global arithmetic **conditional on**
the retained common network lower term and feasible upper. This small
book does not itself prove the network terms. The focused tests also
rebuild the canonical witnesses.

```sh
uv run --no-sync python -I -S experiments/opf_splitting/az_recovery/evidence/replay.py
uv run --no-sync --extra dev python -B -m pytest -q experiments/opf_splitting/az_recovery
```

For full reproduction, use the locked dev environment, the original
[Arizona inputs and runs](../../gridsfm_arizona/README.md), the local
splitting lab, and the pinned az_001_week003_short proof folder plus
its sibling _refit160.json.gz in the lab's ignored results/. These are
required historical inputs, not supplied by a fresh checkout. Use an
unused batch number (here 2) for both steps:

```sh
uv sync --locked --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 MKL_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.az_recovery.archive run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.az_recovery.run run 2 --proof-batch 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.az_recovery.run verify 2 --proof-batch 2
```

Single operator. Watch hourly and device counts. Ctrl-C to stop;
replace run (the verb) by resume to continue either stage. Immutable
published work is checked and reused. Only unfinished work is repeated.
Stop and investigate an invalid witness, LP failure or identity mismatch;
no automatic retries. Results live under the lab's results/az_recovery_proof_NNN
and results/az_recovery_NNN. Archive verify checks receipts; a fresh
archive run recomputes the hourly proofs. See [lab notes](LAB_NOTES.md)
for the retained batch and known differences from historical sources.
