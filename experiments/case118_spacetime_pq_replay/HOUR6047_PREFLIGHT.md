# Hour 6047: sparse maps and batched thermal limits

This check uses the retained shard-008 primary and its original three-hour,
time-only AC model. Both arms turn off CVXPY's automatic density-based sparse
dispatch. The control uses the frozen source and the same isolated environment
as the historical [density-disabled control](ORACLE_INVESTIGATION.md).

The candidate is an in-memory overlay on that historical model. It replaces
four matrix products with shared private sparse constants, following
`511ad8df6`, and uses the thermal helper from `ca3167768`. All other
expressions, including the historical branch-terminal definitions, stay in
place. This does not exercise the current production builder or predict
convergence on a new case.

## Solver-free result

The historical harness reproduced the full start, bounds, and adapter options
before the comparison. The candidate removed 2,232 coordinates, each fixed to a
rating by a corresponding equality that the archived start satisfies.

| Quantity | Historical control | Candidate |
|---|---:|---:|
| Native variables | 9,124 | 6,892 |
| Native constraint rows | 10,601 | 8,369 |
| Stored Jacobian entries | 412,439 | 35,915 |

After substituting the fixed ratings and aligning the remaining rows and columns,
starts and bounds matched exactly. The objective, its gradient, the constraints,
the Jacobian, and the Lagrangian Hessian also matched exactly at this point.
Hessians used objective factor one with zero, all-one, and seeded multipliers
on the common rows. This is evidence about the formulation at the archived
start, not IPOPT convergence or wall time.

The first complete comparison is retained under the historical results root as
`thermal-sparse-preflight-003/comparison.json` (SHA-256
`653f5c1174f340a52aea01906137a73e0ba780db6dca985fbadb03df20f7b0d4`).
Run `-001` verified the control only; `-002` stopped during overlay construction,
before the two models were compared. After adding the fresh-directory check,
`thermal-sparse-preflight-004/comparison.json` (SHA-256
`f00f599bd91cb500a01673ab2bac6f19736f3771b578f907de3981ca39adf55e`)
reproduced every comparison field; only the script hash changed.

## Reproduce the check

From the repository root, with the original hour-6047 archive, source,
binding, and isolated `env-b` still in place:

```sh
archive=experiments/case118_spacetime_pq_replay/results/hour6047_environment_reproduction
env -u OMP_NUM_THREADS -u OPENBLAS_NUM_THREADS -u MKL_NUM_THREADS \
    -u VECLIB_MAXIMUM_THREADS -u BLIS_NUM_THREADS \
    "$archive/env-b/bin/python" -B \
    experiments/case118_spacetime_pq_replay/hour6047_preflight.py \
    --output "$archive/thermal-sparse-preflight-next"
```

Use a fresh output directory on each invocation. The prior archive stays
untouched. The command runs the historical harness with `--dry-run` and blocks
optimizer entry in the overlay comparison. It records the control receipts and
`comparison.json`, including each removed coordinate block and its defining
native equality rows. This short diagnostic has no solve or resume command.
