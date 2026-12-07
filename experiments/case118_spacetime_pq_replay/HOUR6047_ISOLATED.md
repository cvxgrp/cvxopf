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
and writes `comparison.json` under the new directory.

## Serial timed comparison

The separate timing command runs maps-only, then limits-only, in fresh workers
under the same `env-b` and IPOPT settings as the earlier pair. Each worker has
3,600 seconds and a 16,384 MiB sampled RSS limit, with one-second polling. No
cumulative deadline is imposed. Each worker verifies the actual selected graph,
start, bounds, and options before native entry. Successful native termination
and the original physical audit are both required for acceptance.

The runner compares each accepted arm with the archived accepted control from
`timed-hour6047-001`. The control is read-only; it is neither rerun nor counted
in the new study's effort. Only the accepted control's receipts are required
from that run; the rejected combined attempt is not an input. Status shows
original-unit cost and trajectory differences for accepted returns, and retains
the outcomes and work spent on rejections and timeouts. It records native wall
time, historical execution time, and supervised whole-worker time separately.
Historical execution starts after
model construction and verification. It includes canonicalization, the native
solve, extraction, the historical worker's audit, and its attempt record
writes, but excludes the separate post-return audit. Whole-worker time also
includes verification and the post-return audit. This is one diagnostic sample
per arm, with the historical control measured in an earlier session.

After independent review, from the repository root:

```sh
archive=experiments/case118_spacetime_pq_replay/results/hour6047_environment_reproduction
run_dir="$archive/timed-isolated-hour6047-001"
uv run --extra dev python -B -m experiments.case118_spacetime_pq_replay.hour6047_isolated_timed bind "$run_dir"
```

`bind` prints the digest and does not run a worker. The following actions use
the same module and directory. Record launch authority only after the owner
explicitly approves that digest and the isolated timed runner has a clean review.

| Action | Additional arguments and effect |
| --- | --- |
| `authorize` | `--binding-sha256 DIGEST --review-reference REVIEW`; no worker starts. |
| `start` | `--binding-sha256 DIGEST`; starts the approved fresh run. |
| `status` | Read-only view of attempts, limits, evidence, and comparisons. |
| `stop` | Journal a stop request and preserve the active attempt. |
| `resume` | `--binding-sha256 DIGEST`; separately owner-authorized continuation. |

An operator stop or infrastructure failure keeps the affected arm pending;
resume uses the original start in a fresh worker. Accepted arms, numerical or
audit rejections, and measured resource-limit exits are terminal and not rerun.
A finalized rejection or resource-limit outcome does not block the other arm.
Missing required RSS monitoring stops the invocation, and unverified cleanup
blocks another attempt. Worker-only results without supervised clean exit are
not credited. All attempts remain on disk.

The original control/combined run and receipts remain unchanged. Its original
binding records the prior worker source, so replay of that earlier execution
requires the original execution revision. Its read-only status still works.

## Solver-free rehearsal

```sh
uv run --extra dev python -B -m pytest -q \
  experiments/case118_spacetime_pq_replay/test_hour6047_isolated_timed.py \
  experiments/case118_spacetime_pq_replay/test_hour6047_timed.py \
  experiments/ac_spatial_vectorization/test_runner.py
```

The isolated tests use disposable fake workers and exercise serial ordering,
terminal rejection and measured RSS limit, unavailable RSS, failed spawn,
repeated stop/resume, recovery after finalized publication, and read-only
comparison against the bound control. No timed arm was launched in rehearsal.
