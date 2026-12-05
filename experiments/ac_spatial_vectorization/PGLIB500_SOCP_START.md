# Does a shared SOCP primal start help IPOPT on PGLib 500?

Yes on this instance. Starting from the recovered SOCP voltage and generator
dispatch, both stacks took 42 IPOPT iterations and 43 objective evaluations.
Both returned native success, passed the same independent AC physical and cost
audit, and reached cost 454,763.85846. The largest difference in generator
active power between the two returned points was 1.6e-9 MW or less.

| Single-period, combined builder | Pinned stack | Upgraded stack |
|---|---:|---:|
| Flat-start iterations (previous instrumented run) | 194 | 1,130 |
| SOCP-start iterations | 42 | 42 |
| Flat build through AC extraction (s) | 2.791 | 12.732 |
| SOCP-start native IPOPT (s) | 0.596 | 0.509 |
| SOCP-start AC build, initialization, solve and extraction (s) | 0.804 | 0.652 |
| SOCP build, solve, extraction and voltage recovery + AC path (s) | 1.026 | 0.873 |
| Flat / two-stage wall time | 2.72× | 14.58× |

The same pinned-stack donor is charged once in each independent workflow:
0.206 s for build through extraction and 0.016 s for forest recovery (rounded
separately). CLARABEL reported optimal after 26 iterations; its objective
was 453,656.33, about 0.244% below the final AC cost. This is a numerical
objective comparison, not an independently certified global optimality gap.
Timings exclude fresh-interpreter startup, supervision and evidence publication;
the flat control also had lightweight Python callback timers. These are
single observations, not timing distributions.

The SOCP audit passed. The recovered voltage did **not** satisfy the AC
equations with the SOCP generator dispatch: the largest absolute nodal
imbalances were 2,838 MW and 526 MVAr, and the largest cycle angle
inconsistency was 0.224 radians. We retained the recovered magnitudes and
angles and SOCP generator P/Q and initialized every AC network auxiliary
from those voltages using the actual admittances. We verified that every
one of the 8,980 primal coordinates reached IPOPT identically on both stacks.
No dual multipliers, active set, or cached solver state were transferred.
The terminal nodal balance residuals were below 8e-11 MW/MVAr on both solves.

With the same number of warm-start iterations, IPOPT's primal-dual
linear-system times were 0.324 and 0.325 s. Its NLP evaluation times were
0.226 and 0.140 s, respectively; the Lagrangian Hessian accounted for
0.121 and 0.046 s within those totals. The upgraded stack did not exhibit
the flat-start convergence penalty in this pair. This does not establish
which feature of the seed helped most, or generalize to other networks.

## Reproduction

Uses the archived `results/dependency_study_001` case, combined source
snapshot (`6f6758273`) and interpreter paths. Pinned is CVXPY 1.9.3 /
SparseDiffPy 0.6.1; upgraded is 1.9.4 / 0.10.0. Both use the same
IPOPT 3.14.19/MUMPS and the bound numerical options; only reporting is
enabled. Starting from the repo root, for a separately requested rerun:

```sh
.venv/bin/python -B -m experiments.ac_spatial_vectorization.pglib500_socp_start run pglib500_socp_start_002
```

Recorded run: `results/pglib500_socp_start_001/{donor,pinned,upgraded}`.
Flat comparators: `results/pglib500_callback_pair_001/{pinned,upgraded}`.
The donor ran once on the pinned stack; each AC run read the same archived
candidate. All three workers ran serially, exited zero and were reaped.
No existing study, stack, solver policy or production code was modified.
