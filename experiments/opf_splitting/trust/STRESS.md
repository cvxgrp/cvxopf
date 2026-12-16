# Timing, starting-point sensitivity and restoration

Replay of local records from 2026-12-11. The same eight synthetic
three-hour systems are used throughout. A change to the starting voltage
is not a new load scenario.

## Timing

[timing.csv](timing.csv) contains six fresh trials per case and treatment:
each case saw all six orders of the three treatments. All 144 endpoints
passed the original nonlinear AC and service audit.

| Angle start, 0.064 pu box | Median wall (ms) | Calls | CVXPY optimal_inaccurate | First / later compilation (ms) |
|---|---:|---:|---:|---:|
| Prepared, fresh canonicalization | 172.9 | 186 | 12 | unavailable |
| Unprepared, fresh canonicalization | 180.9 | 198 | 198 | 34.68 / 33.36 |
| Unprepared, DPP reuse | 77.2 | 192 | 192 | 39.91 / 0.385 |

Wall times are medians across the eight within-case medians. The matched
fresh/reuse ratio on the unprepared path was 2.22× (1.45–3.59). The
corresponding reuse/IPOPT ratio was 1.345×; IPOPT is a **single historical**
trial per case. Reuse reduced later compilation, but changing preparation
and canonicalization can also change iterates and stopping. Every repeat
within a cell used the same number of calls. Tree9 valley used six fresh
unprepared calls vs four otherwise; Case30 ramp used five reuse calls vs
four otherwise. Worst absolute accepted cost difference from IPOPT was
3.65e−5 percent or less. Physical acceptance does not upgrade solver status.

Columns are in seconds. Min/max wall retain the spread over all six repeats.
Setup and graph times are medians; bind, solve and audit are medians of
per-trial sums. First and later compilation summarize the corresponding
calls within each case, then the table takes the median across cases.
Compilation and native solver times are inside solve time, not additional
charges. Phase medians need not sum to median wall.

## Stress and recovery

[stress.csv](stress.csv) retains 48 original stress paths, 12 restoration
paths and six reconstructed resets. Mild/strong starts share a direction
within each topology, with voltage magnitude/angle errors up to
0.04 pu/0.08 rad and 0.10 pu/0.20 rad, respectively.

| Policy | Flat passes (calls) | Mild | Strong |
|---|---:|---:|---:|
| No box | 8/8 (32) | 6/8 (26) | 4/8 (20) |
| 0.128 → 0.256 → 0.512 on reported primal infeasibility | 7/8 (33) | 6/8 (30) | 4/8 (34) |

Both Case30 profiles missed from both perturbed starts; both Case14
profiles missed from the strong starts. These six unboxed first calls
reported PrimalInfeasible. The additional flat miss with a box was an
InsufficientProgress exit, ineligible for expansion. These statuses are
about local subproblems, not infeasibility of the underlying AC systems.

| Response to the six unboxed misses | AC passes | Calls including first failure | Total charged wall (s) |
|---|---:|---:|---:|
| Halve rectangular error toward merit angle | 6/6 | 31 | 1.786 |
| Elastic P/Q, then retry hard equations | 2/6 | 20 | 0.933 |
| Reset to merit angle (reconstructed) | 6/6 | 28 | 1.574 |

Both elastic returns were on Case14. The four Case30 elastic subproblems
also reported PrimalInfeasible, so the shorter total is largely early
failure. Relaxing nodal balances alone left the other constraints in
place. This does not isolate one particular limiting constraint.

Every response charges the full failed invocation plus the full follow-up,
including both setups and all attempted calls, with an eight-call cap.
Reset uses the archived box_001 open control once per path: four distinct
controls for six paths, not independent timings. The alternatives share
failed prefixes. Do not sum these rows as additional executed wall time.
Elastic updates are centers only; cost comparisons use the first accepted
hard endpoint and the unpenalized operating objective.

## Replay

From the repository root with original ignored archives and single-thread
settings in [LAB_NOTES.md](LAB_NOTES.md), these commands print the tables:

```sh
uv run --extra dev python -B -m experiments.opf_splitting.trust.replay_stress timing
uv run --extra dev python -B -m experiments.opf_splitting.trust.replay_stress stress
```

The [replay](replay_stress.py) checks source and input identities, donor
hashes, ordering and clock accounting, merit prices and the angle equation
using centered differences of MATPOWER powers, deterministic perturbations,
step limits and stop decisions. It verifies physical audits, terminal flows,
costs and omitted losses. For the elastic step, after movement d to v,
the affine injection is S(v) − S(d). Both signed P/Q mismatches after
device injections are checked in per unit. The elastic objective is their
sum of squares plus the squared rectangular movement. No new solves.
