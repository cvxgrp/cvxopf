# PR #33 before-and-after timing

The ordinary-start comparison uses the full baseline and PR source snapshots on
the same numerical stack. It repeats the nominal Case118 and stock PGLib
500-bus pairs three times, and runs one pair each for the 24-hour Tracy
large-deficit and large-surplus cases. Two additional PR-side runs use the
public SOCP initialization option: Tracy large surplus and PGLib 500-bus. Each
is compared separately with the first ordinary PR run for that fixture.

The primary clock measures public AC build through result extraction and
includes the donor build, solve, and recovery with SOCP initialization. The
runner also retains IPOPT time, original-unit audits, and all supervised
worker effort. A natively successful solve is not accepted until it passes its
physical audit. The report only computes paired speedups when both results
pass the audit and the cost and load-service comparisons.

The launcher uses fresh workers, one at a time, with one numerical thread,
a one-hour whole-worker limit and a 16 GiB sampled RSS limit. Timeouts, memory
limits, rejected results and unusable SOCP starts are terminal outcomes.
After an infrastructure or operator interruption, an explicit resume retries
the pending arm, not any previously finalized arm.

## Running the comparison

From the repository root, set `run_dir` to the new directory used for binding.
Use the interpreter recorded in that archive's `protocol.json`, not
the project default. The original source snapshots, case inputs, and frozen
environment must still be available to start or resume a run.

```sh
run_dir='experiments/ac_spatial_vectorization/results/pr33_closeout_launch_REPLACE_ME'
launcher=experiments.ac_spatial_vectorization.pr33_closeout
frozen_python=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["environment"]["executable"])' "$run_dir/protocol.json")
```

Binding does not grant launch authority. After the owner explicitly approves
the printed launch digest, enter that digest and a reference to the approval.
Start and resume require access to host RSS sampling.

```sh
digest='REPLACE_WITH_APPROVED_LAUNCH_SHA256'
approval='REPLACE_WITH_OWNER_APPROVAL_REFERENCE'
"$frozen_python" -m "$launcher" authorize "$run_dir" --binding-sha256 "$digest" --approval-reference "$approval"
"$frozen_python" -m "$launcher" start "$run_dir" --binding-sha256 "$digest"
```

To stop, run the following command in a second terminal from the repository
root, using the same variables. Wait for the supervisor to exit before
resuming with the same digest.

```sh
"$frozen_python" -m "$launcher" stop "$run_dir"
"$frozen_python" -m "$launcher" resume "$run_dir" --binding-sha256 "$digest"
```

## Reading the archive

From a compatible CVXOPF checkout, use the project Python environment to read
the retained archive. Its `protocol.json` is the exact approved protocol and
is verified against the launch binding. These commands also work on a relocated
archive without the original data, source snapshots, or frozen environment.

```sh
python -m experiments.ac_spatial_vectorization.pr33_closeout status "$run_dir"
python -m experiments.ac_spatial_vectorization.pr33_closeout report "$run_dir"
```

Report the two three-repeat snapshot cases as medians and observed ranges of
their paired speedups, and the two Tracy windows as individual matched results.
Keep the SOCP-start comparisons separate: they compare two starts on PR code,
including donor time, rather than baseline to PR.
