# Comparing two AC dependency stacks

The [plan](../../plans/large-case-ac-spatial-vectorization.md#dependency-comparison-on-nine-production-cases)
holds the model builders fixed while changing CVXPY and SparseDiffPy together.
The baseline and maps-only builders are unchanged. Both stacks use the CI-fixed
thermal-limit code in the limits-only and combined builders. Earlier results
from those two arms remain in the eight-case archive and are not used as
comparison cells.

## Current checkpoint: inputs and admission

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

```sh
uv run --extra dev python -B -m pytest -q \
  experiments/ac_spatial_vectorization/test_dependency_study.py
```

The tests use temporary source snapshots and the existing mocked native
handoff. They verify the fixture and matching production handoffs on the
installed stack. Negative controls check changed hourly inputs, fallback
starts, mismatched historical starts or options, a second-hour balance error,
a wrong final battery energy, and missing or incorrect storage cost. Tests
that need retained archives skip if the archives are absent; they fail if the
admitted evidence is changed.

This checkpoint does not enable timed workers. The two-stack environment
check, cohort binding, serial execution and resume, and comparison report
are still to be wired and rehearsed. The original
[eight-case runner](PRODUCTION_STUDY.md) is unchanged.
