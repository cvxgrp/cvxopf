# Comparing two AC dependency stacks

The [plan](../../plans/large-case-ac-spatial-vectorization.md#dependency-comparison-on-nine-production-cases)
holds the model builders fixed while changing CVXPY and SparseDiffPy together.
The baseline and maps-only builders are unchanged. Both stacks use the CI-fixed
thermal-limit code in the limits-only and combined builders. Earlier results
from those two arms remain in the eight-case archive and are not used as
comparison cells.

## Inspect the inputs without solving

From the repository root, these commands are read-only and do not solve:

```sh
uv run --extra dev python -B -m experiments.ac_spatial_vectorization.dependency_study matrix
uv run --extra dev python -B -m experiments.ac_spatial_vectorization.dependency_study retained
```

`matrix` lists the new work separately for each stack. `retained` checks the
binding, supervision and publication receipts for the 13 reused baseline and
maps-only observations in `results/production_study_001`. It compares the
observed starts and IPOPT options with the binding. To point at a
relocated copy of that exact archive, pass `--historical PATH`. A missing or
different archive cannot supply the old-stack comparison cells.

The hour-6047 fixture uses hours `[6047, 6050)` of the retained Case118 annual
study. It checks the annual inputs, preceding controller and battery targets
against the saved request, and maps the primary's assigned start into the
production build. The accepted historical control is used only to check the
new three-hour audit. It never supplies a start. Each production admission
checks the demand and renewable availability used in the build, and the start
observed at handoff, against the retained fixture.

## Prepare and bind the two stacks

From the repository root, use the original pinned interpreter and its
`uv.lock`. Make a separate environment from that installation so the
Python, NumPy, SciPy and cyipopt binaries carry over. Apply only the two pins
in [dependency-upgrade.txt](dependency-upgrade.txt) with `--no-deps`.
For this project’s uv virtual environment on the same host:

```sh
study_dir=experiments/ac_spatial_vectorization
env_dir=$(mktemp -d "$PWD/$study_dir/results/dependency-env.XXXXXXXX")
cp -Rp .venv "$env_dir/upgraded"
uv pip install --python "$env_dir/upgraded/bin/python" --no-deps \
  -r "$study_dir/dependency-upgrade.txt"
uv pip check --python "$env_dir/upgraded/bin/python"

bench() { .venv/bin/python -B -m experiments.ac_spatial_vectorization.dependency_cohorts "$@"; }
run_dir="$study_dir/results/dependency_study_001"
bench bind "$run_dir" --pinned-python .venv/bin/python \
  --upgraded-python "$env_dir/upgraded/bin/python"
```

Use each copy’s Python executable directly; a copied shell entry point
may still name the original environment. Binding writes the installed
versions and native-binary identities to a separate runtime lock for each
cohort. It compares the original stack against the archive and fails if
anything other than the two named dependencies differs between stacks.
It also checks the real DNLP handoff through a fake IPOPT constructor before
writing the comparison digest. No optimization runs. Use a new directory
if a bind fails; do not edit a partial binding.

The binder uses the same retained annual and Tracy inputs as the plan.
The PGLib bytes default to the eight-case archive. Use `--historical PATH`
for a relocated copy of that archive and `--case500 PATH` if the pinned
PGLib file is stored separately. It does not fetch data or install packages.

## After separate launch approval

```sh
bench authorize "$run_dir" --binding-sha256 DIGEST --review-reference REVIEW
bench start "$run_dir" --stack pinned --binding-sha256 DIGEST
bench start "$run_dir" --stack upgraded --binding-sha256 DIGEST
bench status "$run_dir"
bench report "$run_dir"
```

The pinned cohort runs first. A shared lock prevents concurrent cohorts.
Each cohort uses one worker and one numerical thread. The 3,600-second wall
and 16 GiB sampled RSS limits cover the whole worker, including warmup and
publication. Stop and resume are explicit:

```sh
bench stop "$run_dir" --stack pinned
bench resume "$run_dir" --stack pinned --binding-sha256 DIGEST
```

Resume requires owner approval and the same binding. It keeps finalized
observations and runs only pending work. A new stop request during resume
validation is still honored. As in the
[eight-case supervisor](PRODUCTION_STUDY.md#after-clean-review-and-approval-of-the-digest),
a failed warmup skips the remaining series, a measured resource breach censors
the active attempt without retry, and missing required monitoring or
unconfirmed cleanup stops execution. If the last pinned worker hits a limit
and its cleanup is unconfirmed, resume the pinned cohort to reconcile cleanup
before starting the upgraded cohort. The report preserves unaccepted and
unrun cells and summarizes each complete three-sample timing series even if
its comparison partner is incomplete. It shows timing ratios only for
matched, accepted, economically comparable results, with the execution
sessions identified. RSS is the sampled peak for the whole worker group.

## Rehearse without solving

```sh
uv run --extra dev python -B -m pytest -q \
  experiments/ac_spatial_vectorization/test_dependency_study.py \
  experiments/ac_spatial_vectorization/test_dependency_cohorts.py \
  experiments/ac_spatial_vectorization/test_study.py
```

The tests use temporary source snapshots, mocked native handoffs, and
disposable workers under the real supervisor. They check stop and repeated
resume, bound receipts, and comparison reporting. The fixture audit checks
that bad hourly inputs, fallback starts, second-hour balance errors, wrong
final battery energy, or bad storage-cost results do not pass. Tests that
need retained archives skip if the archives are absent and fail if admitted
evidence changes.
