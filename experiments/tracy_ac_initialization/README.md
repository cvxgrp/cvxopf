# Tracy day-ahead AC starts

This [experiment](PLAN.md) compares ordinary input-only initialization with a full SOCP-first workflow on fresh 24-hour Tracy Case118 days. Each batch starts with twelve neutral 50% → 50% days, then runs the crossed battery endpoint cases and two fresh repeats if time remains. The donor build, solve, extraction, recovery and seed eligibility are charged to SOCP-first. A returned donor can supply a start without being AC feasible; both final AC solutions must pass the same original-unit checks.

## Inputs and environment

From a fresh clone, obtain the owner-supplied original Tracy CSV and place it at `experiments/battery_terminal/data/9q9wtp_gen_and_load.csv`. Its SHA-256 must be `45e11f061d736741b18334aea0e9525c355c1a13068c291c1db6ed2e614b1b6f`. The repository contains the Case118 source, Stage A manifest and tables, and historical window selection. Admission reconstructs all three annual input arrays and checks them against Stage A. No earlier solve archive is needed.

Install system IPOPT as described in the [project README](../../README.md). Use an existing upgraded interpreter, or create one from the repository root:

```sh
tracy_env=experiments/tracy_ac_initialization/results/_env
uv venv --python 3.11 "$tracy_env"
uv pip install --python "$tracy_env/bin/python" '.[dev,notebook]' 'cvxpy==1.9.4' 'sparsediffpy==0.10.0'
```

The bind step records the actual interpreter, loaded IPOPT library and native extensions, effective solver options, source and input hashes. Use the same environment on resume; do not update it mid-study. Both formulations use the agreed prepared Tracy profiles, one numerical thread, and fresh serial workers. The committed combined builder source is copied by Git revision into the run, without switching branches.

## Bind without solving

```sh
study=experiments/tracy_ac_initialization/results/tracy_starts_001
runner() { "$tracy_env/bin/python" -B -m experiments.tracy_ac_initialization.runner "$@"; }
runner bind "$study"
runner status "$study" --batch pilot
```

Binding freezes both batches' dates, sampled fractions, ordered device targets and order. It builds the AC and SOCP problems without optimizing. For the ordinary AC start, admission replaces the native IPOPT entry so no native optimizer runs. Binding prints three digests: the whole study, the pilot, and confirmation. An incomplete binding is not executable; use a new ignored run directory if admission fails.

## Run the pilot only after separate approval

```sh
runner authorize "$study" --batch pilot --binding-sha256 PILOT_DIGEST --review-reference REVIEW
runner start "$study" --batch pilot --binding-sha256 PILOT_DIGEST
```

In another terminal with the same `tracy_env`, `study` and `runner` definitions:

```sh
runner status "$study" --batch pilot
runner stop "$study" --batch pilot
# After the previous supervisor has exited and continuation is approved:
runner resume "$study" --batch pilot --binding-sha256 PILOT_DIGEST
runner report "$study" --batch pilot
runner report "$study" --batch pilot --endpoint-plot
```

Each whole worker has up to one hour and a sampled 16 GiB RSS ceiling. The batch has four hours of supervised worker effort; a worker at the end gets only the remaining allowance. Finalized supervision records measured time, including cleanup. After an interruption without a final receipt, resume charges the persisted reservation once as estimated effort. A clipped deadline is reported as batch exhaustion; a full one-hour timeout, RSS breach, or numerical/audit rejection is a terminal attempt for that arm. An unusable donor is charged and skips seeded AC; ordinary AC remains eligible. Operator stops and infrastructure interruptions leave unfinished work pending. Resume reuses finalized donor and AC results and does not credit worker-only publications.

`start` and `resume` print the outcome as JSON. Completion, an operator stop, or reaching the batch budget exits with status zero; infrastructure failures exit nonzero. `status` labels the latest invocation and keeps its outcome unset until that invocation has a finish receipt. It reports the preceding finalized outcome separately.

Report the pilot before deciding whether to run confirmation. If separately approved, repeat `authorize` and `start` with `--batch confirmation` and the **confirmation** digest. The pilot cannot authorize or launch confirmation. Status and report can read partial evidence after either batch stops; only `--endpoint-plot` writes a derived figure. The JSON report separates all-attempt effort from end-to-end timings for comparable results and preserves every date's acceptance, cost and load-service outcomes. The month-weighted estimate is only shown when all twelve months have a comparable neutral pair. Endpoint cases and repeats do not count toward it.

## Rehearse without solving

```sh
uv run --extra dev python -B -m pytest -q experiments/tracy_ac_initialization/test_runner.py \
  experiments/ac_spatial_vectorization/test_socp_start_study.py
```

The tests exercise disposable workers in temporary directories, including a supervisor loss with 90 seconds left, repeat resume without double charging, stop after a published donor, publication without clean exit, and pilot/confirmation separation. They do not create launch authority for a real study.
