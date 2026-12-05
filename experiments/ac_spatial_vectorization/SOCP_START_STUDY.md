# Does an SOCP start pay for itself?

This study tests the [eight-case initialization plan](../../plans/large-case-ac-spatial-vectorization.md#does-an-socp-start-pay-for-itself-on-the-other-eight-cases)
on the upgraded CVXPY/SparseDiffPy stack and the CI-fixed combined AC builder.
It uses fresh ordinary AC controls. The prior dependency study supplies the
fixture and initializer definitions, not timed controls or donor primals.
PGLib 500 motivated the study and is not rerun here.

Each case runs serially: ordinary AC, full-horizon SOCP, then AC from the SOCP
primal if there is a usable seed. Hour 6047 compares against the archived
causal initializer for the same hard-target problem; all other controls are
input-only. Both AC runs use fresh processes with no warmup. Each whole worker
has a 3,600-second wall limit and a 16 GiB sampled RSS limit.

## Bind without solving

From the repository root, with the retained upgraded environment, Tracy
inputs and annual hour-6047 trace available:

```sh
bench() { .venv/bin/python -B -m experiments.ac_spatial_vectorization.socp_start_study "$@"; }
output=experiments/ac_spatial_vectorization/results/socp_start_study_001
bench bind "$output"
bench status "$output"
```

Binding starts from the archived `dependency_study_001` manifests. Use
`--dependency-study PATH` for a relocated copy of the same binding. The
upgraded interpreter remains at its recorded path. Binding snapshots the
combined source from Git, checks the runtime and actual ordinary IPOPT
handoffs without entering the optimizer, and records the effective CLARABEL
settings and its binary fingerprint. The CLARABEL profile is the same on all
eight cases, although the nominal donor uses a stock SOCP build and the
multistep donors use prepared SOCP. A partial binding is not executable; use
a fresh ignored results directory if binding fails.

## Run only after separate launch approval

```sh
bench authorize "$output" --binding-sha256 DIGEST --review-reference REVIEW
bench start "$output" --binding-sha256 DIGEST
bench status "$output"
bench stop "$output"
bench resume "$output" --binding-sha256 DIGEST
bench report "$output"
```

Resume requires explicit approval. It reuses finalized donor and AC results
and retains all attempts. An operator or infrastructure interruption can
leave a unit pending; a measured resource limit or numerical rejection is a
terminal disposition for that unit. A donor that returned no usable primal
leaves seeded AC marked **not run**. The ordinary AC result remains in the
report, and the donor's effort is still visible. A complete, finite public
primal can supply a seed even if its relaxed or recovered AC residuals fail.
Final AC acceptance still requires the same native and physical audits.

The timing comparison charges build through extraction on both AC arms,
including their own start assignment. The seeded arm also pays for SOCP
build, solve, extraction, the full recovery call and seed eligibility checks.
A verified donor that gives the ordinary native start is reported as a null
initialization result and still pays the full donor cost. Separate diagnostics
for reporting and benchmark instrumentation are outside those clocks.
Supervision records total worker effort including interruptions. The report
gives speed ratios only for matched, accepted AC pairs within the cost and
ENS margins, and separates the causal comparison from the seven input-only
controls.

## Rehearse without solving

```sh
uv run --extra dev python -B -m pytest -q experiments/ac_spatial_vectorization/test_socp_start_study.py
```

The tests use fabricated primals, a fake IPOPT handoff, and disposable
workers. They exercise an audit-failing but usable donor, an unusable donor,
and stop and resume without rerunning a finalized donor or accepting a
worker-only publication.
