# Hour 6047: sparse maps and thermal limits in isolation

The [combined overlay](HOUR6047_PREFLIGHT.md) matched the frozen control at
the start but reached IPOPT's iteration limit in the timed comparison. The
control passed. This preflight separates the two changes on the same retained
Case118 shard-008 primary, hours `[6047, 6050)`, with the original time-only
builder, causal start, and automatic sparse dispatch disabled.

- **Maps only:** replace the `Rp` bus row-sum and `Cg` generator-injection maps
  with shared sparse constants. Retain the original thermal constraints and
  the full order of native variables and rows.
- **Limits only:** use the batched reciprocal-rating limits at both branch
  ends. Retain the original dense maps and all nonthermal constraints. For
  comparison, substitute the exact ratings for the control's fixed rating
  variables and align the remaining coordinates by identity.

| Arm | Native variables | Native constraint rows | Stored Jacobian entries |
| --- | ---: | ---: | ---: |
| Frozen control | 9,124 | 10,601 | 412,439 |
| Maps only | 9,124 | 10,601 | 40,379 |
| Limits only | 6,892 | 8,369 | 407,975 |

Limits only removed 2,232 rating coordinates and their 2,232 fixing
equalities. The starts and bounds matched in the common coordinates. The
objective, objective gradient, constraints, Jacobian, and Lagrangian Hessian
agreed exactly at the frozen start. The Hessian checks used objective factor
one with zero, all-one, and seeded multipliers. These checks do not measure
solve time or distinguish which change affected IPOPT convergence.

The final preflight receipt is `isolated-preflight-003/comparison.json` under
the historical results directory (SHA-256
`a2ea855a838eaad5c2773d5e2008d2431d48c4496e9fe7a37880adf8ec01840e`).

## Reproduce without solving

From the repository root, with the retained hour-6047 source and `env-b`:

```sh
archive=experiments/case118_spacetime_pq_replay/results/hour6047_environment_reproduction
env -u OMP_NUM_THREADS -u OPENBLAS_NUM_THREADS -u MKL_NUM_THREADS \
    -u VECLIB_MAXIMUM_THREADS -u BLIS_NUM_THREADS \
    "$archive/env-b/bin/python" -B \
    experiments/case118_spacetime_pq_replay/hour6047_isolated.py \
    --output "$archive/isolated-preflight-next"
```

Use a fresh output directory. The script checks the frozen start and bounds
with the historical dry-run harness, blocks optimizer entry during comparison,
and writes `comparison.json` under the new directory. The existing timed
runner still supports only the original control/combined pair. No isolated
timed arm has been bound or launched.
