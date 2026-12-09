# AC assembly: eight-case production study

The [plan](../../plans/large-case-ac-spatial-vectorization.md#eight-case-production-study-planned)
compares sparse AC maps and batched reciprocal-rating limits after branch
terminal definitions were already batched. This runner does not run the
separately approved correctness studies or change public defaults.

The nominal Case118 probe has four serial arms: baseline, maps-only,
limits-only, and combined. Each gets one audited warmup and, only after it
passes, three timed fresh builds. The six original 24-hour Case118/Tracy
fixtures and stock PGLib 500 each get a single baseline/combined pair with
alternating order. With no failures or interruptions this is 18 workers,
26 timed solves and four warmups. No timings or outcomes from the earlier
benchmark or hour-6047 replay enter the new comparison.

## Prepare and bind without solving

Use the [same retained inputs](README.md#check-the-inputs-without-solving) as
the first benchmark: the owner Tracy CSV, pinned E3+ input binding and pinned
PGLib snapshot. The nominal Case118 source comes from the bound CVXOPF
snapshots. The runner uses the original Git revisions, including the limit
helper from the combined revision on baseline maps for the limits-only arm.

From the repository root:

```sh
run_dir=experiments/ac_spatial_vectorization/results/production_study_001
bench() { uv run --extra dev python -B -m experiments.ac_spatial_vectorization.study "$@"; }
bench bind "$run_dir"
bench status "$run_dir"
```

Use `--case500 PATH` on `bind` if the same pinned PGLib bytes are elsewhere.
Binding uses fresh model builds and the actual DNLP reduction, with the
native constructor replaced by a solver-free recorder. It rejects any
unmatched starts, retained coordinates, bounds or solver settings before
writing a digest. No timed worker starts. The new output directory is ignored;
use a fresh name if binding failed rather than editing a partial archive.
The input and environment checks are local; the runner does not fetch data.

## After clean review and approval of the digest

```sh
bench authorize "$run_dir" --binding-sha256 DIGEST --review-reference REVIEW
bench start "$run_dir" --binding-sha256 DIGEST
bench status "$run_dir"
bench report "$run_dir"
```

Use host process-monitoring permissions for `start` and `resume`. One worker
and one numerical thread run at a time. The 3,600-second wall and 16 GiB
sampled RSS limits apply to the **whole worker**, including its warmup,
timed samples, and audit and publication. The timer does not reset between
samples. The run is bound to snapshots and the relevant source/fixture and
execution environment, not to general worktree cleanliness. Neither clean
review nor binding is launch approval.

```sh
bench stop "$run_dir"
# Only after separate owner approval to continue the same run:
bench resume "$run_dir" --binding-sha256 DIGEST
```

Each worker attempt keeps its reservation, launch and RSS records, log, stop
trigger (when applicable), and final supervision. Each sample has its own
reservation, verified start, result archive and hash-checkable completion
receipt. Completed repetitions of a probe worker may be reused after a stop
once worker supervision is finalized or the lifetime lock is safely recovered
and valid RSS evidence is retained. A single-solve worker must have a clean
supervised exit; its archive alone is not credited. Resumed probe workers
warm up again before executing just the pending repetitions. Warmup failure
skips the remaining series, even if the worker was interrupted after
publishing a credited rejection; a whole-worker resource limit censors the active
sample and leaves the other unstarted samples marked not run. Neither is an
automatic retry. Worker loss or required-monitoring failure stops the
invocation. A child that still holds the inherited lock prevents further work.
If cleanup could not be confirmed, resume records recovery under the reacquired
lock without changing the original supervision record or stop reason. All worker
effort, including replacements and interruptions, stays on disk; recovered
unknown effort is charged at the ceiling, not treated as a measurement.

The primary clock includes public build, quiet solve and extraction. The
timed graph is not precompiled or inspected. In-memory handoff capture is timed
separately and excluded. Verification of the captured start, bounds and options
against the bound layout runs after extraction and before crediting the sample.
Independent audit, receipt writes, imports and fixture loading are outside the
primary clock. Native wall time is around
the IPOPT call. Optional native statistics that are not exposed on the quiet
path are missing, not reconstructed from another solve.

`report` reads existing receipts, compares accepted results and applies the
plan's cost, ENS and wall-time margins. An economic mismatch does not revoke
physical acceptance. It prevents a like-for-like speedup claim. The single
pair on each original fixture is an observation, not a timing distribution.

## No-solve tests

```sh
uv run --extra dev python -B -m pytest -q experiments/ac_spatial_vectorization/test_study.py
```

The lifecycle tests run disposable children through the real supervisor and
check stop/resume, warmup failure, process loss, missing RSS, publication
recovery, and a resource-limit cleanup interruption. They do not run IPOPT.
