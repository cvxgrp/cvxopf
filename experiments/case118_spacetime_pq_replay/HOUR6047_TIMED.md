# Hour 6047: matched timed comparison

**Hold: do not launch either arm until cvxopf-review has independently
reviewed the actual timed runner under the experimental-runner skill and the
scientific and public-API registers, and the owner has approved the new binding
digest.** The [solver-free preflight](HOUR6047_PREFLIGHT.md) does not satisfy
that review. No optimizer has been run through this runner.

## What the pair measures

The two fresh serial workers use the retained shard-008 primary, hours
`[6047, 6050)`, and the frozen, time-only Case118 source and `env-b`. The
combined arm uses the same in-memory overlay reviewed in the preflight: two
explicit sparse maps and batched inverse-rating limits. The historic terminal
equations are retained. Both arms disable automatic sparse dispatch. Both use
the retained thread environment and IPOPT options: exact Hessian, historical
MUMPS and default 3,000-iteration limit. They both turn up native logging to
`print_level=5`; no numerical option is changed. The actual options and
matching start are checked before native entry. The original historical
archive and prior preflight receipts are not writable outputs of this runner.

The clocks are comparable within this pair:

- **Native wall clock:** around `cyipopt.Problem.solve` in each worker. Retain
  IPOPT's printed time and iterations separately.
- **Historical execution clock:** around the same historical worker call in
  both arms. Includes canonicalization, native handoff and solve, extraction,
  the historical worker's original audit, and writing its attempt records.
  Excludes frozen-input admission, the complete solver-free recheck of both
  arms, and the independent archive audit after the call returns.
- **Supervised whole-worker wall clock:** spawn through supervision and cleanup.
  Includes admission, verification, auditing, and writing. All attempts count
  here, including stopped or unsuccessful ones.

These are not measurements of production model construction. This is one
attempt per arm unless interrupted, not a timing distribution or a test of
the later prepared production pair. The control must pass before the combined
arm is admitted. A terminal unsuccessful control closes the pair as
`control_not_accepted` and records the combined arm as not run. Resuming that
pair does not schedule another attempt. Each returned arm must have a
successful native exit, a verified log, and pass the original physical audit
to be credited. A missing banner or final iteration count is recorded
separately: it cannot reopen a native rejection or credit an unverified
success. Status reports the objective and
trajectory differences only for two accepted, matching arms. It does not
declare the trajectories interchangeable or invent a margin for paired cost.

## After review and separate owner approval

This diagnostic needs the original local archive, source snapshot, binding,
`env-b`, and retained preflight `-004` receipt listed in the preflight report.
The runner binds those inputs, the current relevant runner code, and the
owner-selected whole-worker seconds and sampled RSS MiB limits. No new limit
values are approved by this document. No cumulative time cap is imposed;
all-attempt effort remains visible. The process sample interval is one second.

From the repository root, run the module via
`uv run --extra dev python -B -m experiments.case118_spacetime_pq_replay.hour6047_timed`
with these subcommands. Use a fresh `timed-hour6047-*` directory directly under
`experiments/case118_spacetime_pq_replay/results/hour6047_environment_reproduction/`.

| Subcommand | What to pass |
|---|---|
| `bind RUN` | `--wall-seconds SECONDS --rss-mib MIB`. Prints the new digest; does not run workers. |
| `authorize RUN` | `--binding-sha256 DIGEST --review-reference REVIEW`. Only after explicit independent review and owner approval of that digest; records authority, no worker. |
| `start RUN` | `--binding-sha256 DIGEST`. Fresh authorized execution only. |
| `status RUN` | No extra flags. Read-only projection of receipts, dispositions, effort, and any accepted pair. |
| `stop RUN` | No extra flags. Records an operator stop request for the supervisor. |
| `resume RUN` | `--binding-sha256 DIGEST`. Requires separate owner go-ahead to continue the same bound run. |

Each attempt retains its own worker log, resource samples, start and result
records, and final supervision evidence. Stop and resume never overwrite
attempts: a previously accepted control is reused, and an interrupted or
launch-failed arm remains pending. A worker result without supervisor-observed
clean exit is not credited; an unfinalized lost attempt conservatively charges
the whole-worker ceiling as unknown effort. A numerical rejection or enforced
resource timeout is terminal; it is not retried on resume. The supervisor
publishes its stop trigger before closing the lifetime pipe or signaling the
child. If the supervisor dies during cleanup, the next supervisor cannot
proceed while the worker holds the inherited lock. After reacquiring the lock,
it retains the original trigger and charges at least the attempt ceiling as
unknown total effort, without claiming an observed exit code. A finalized
cleanup failure still blocks another launch pending review. Required RSS monitoring is fail-closed; the runner
does not make optional thermal instrumentation a prerequisite and does not
claim matched thermal conditions.

## Solver-free review

```sh
uv run --extra dev python -B -m pytest -q \
  experiments/case118_spacetime_pq_replay/test_hour6047_timed.py \
  experiments/ac_spatial_vectorization/test_runner.py
```

The hour-6047 rehearsal substitutes a deterministic child in temporary
directories. It exercises the same launch gate, supervisor, stop receipts,
publication, and fresh-process resume. There are two interrupted combined
attempts after an accepted control, a crash after finalized publication, a
failed spawn, a bound-input change, and refusal after unresolved cleanup.
The checks also interrupt cleanup after an RSS breach, rehearse resume while
the old child still owns the lock and after it exits, and verify that a
censored control never schedules the combined arm. The native handoff check
uses a stand-in native object; a fake return with an incomplete IPOPT log
exercises rejection and unverified success. None of these tests run IPOPT or
rerun the solver-free preflight.
