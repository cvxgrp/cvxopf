# Large-surplus iterate replay

This diagnostic asks when the batched 24-hour Case118/Tracy large-surplus
solve first produced a schedule that passed the existing physical checks and
was economically indistinguishable from its final audited schedule. It is not
an online stopping rule or a new vectorization timing trial. Iteration 289 is
the baseline's final iteration and a comparison landmark only. The original
batched log's objective moved from 49.195603 at 289 to 49.190121 at 391; the
logged primal violation fell from `1.40e-5` to `6.76e-8`. Neither quantity
tells us which physical checks passed at 289. See the [benchmark report](REPORT.md).

## Fixed inputs and margins

Replay only `benchmark_001_continuation_001/attempts/attempt-000045`, importing
its frozen batched source (`6ab39dac7`). Reuse the input hashes, named and actual
prepared starts, applied options, and native environment. Keep one serial
worker and numerical thread, 16 GiB sampled RSS, one-second polling, 3,600 s
whole-worker time, and the original IPOPT stopping settings. The worker checks
the bound native handoff before calling IPOPT. The instrumentation only observes;
it does not stop IPOPT when any candidate passes. No other arm is rerun.

Owner-approved margins are separate from the unchanged physical tolerances:

| Quantity | Margin, relative to the replay's final audited schedule |
| --- | --- |
| Total reconstructed cost | Absolute difference at most 0.01 cost units (roughly 0.02% of the historical total). |
| Energy not served | At most `1e-6` MWh additional across the horizon (one Wh above essentially zero). |
| Total renewable curtailment | Absolute difference at most 1 MWh across the horizon (the original curtailed about 255,646 MWh). |

There is no requirement to match battery trajectories. The native objective
can include numerical effects from the canonical formulation, so compare
independently reconstructed generator, storage and load-shedding costs,
energy not served, and curtailment in original units.

## Capture and audit

Record every intermediate callback's iteration, regular/restoration phase,
sequence, monotonic time since native entry, and unscaled native primal. Store
only the vector in a fixed-width little-endian stream, with a separate row
index. Keep the final native return and normal public extraction separately.
Report time spent taking and writing the samples. The stream has a 3 GiB
disk cap (about 244 MiB at the original iteration count), plus admission
headroom for final artifacts. A missing vector or capped stream gets explicit
missing rows, not interpolated points. A required write failure is an
infrastructure failure; a partial trace is retained, not promoted to a result.

The solver-free preflight rebuilds the canonical layout from the historical
case, checks the exact prepared start and fixed/free map, and reverses both the
shedding and battery cost-coordinate transforms. It also re-audits the original
published physical endpoint from the frozen data. The original benchmark did
not store native iterates; this is not a replay of its historical vectors.

Before classifying any recorded candidate, the native return must reproduce
the normal public extraction and physical audit. The last callback must have
the same schema, shapes and identities, pass the same audit and materiality
margins, and match each numeric field to within `1e-9 + 1e-12 * abs(reference)`
in its published units (`1e-7` absolute for the objective). The analysis reports
the observed differences. These are parity checks, not new audit tolerances.
The returned native objective is checked against the rebuilt canonical
objective separately. Intermediate iterates retain a non-solution
status; only the existing numeric physical and accounting checks determine
audit pass/fail. An iterate is usable if those checks pass and all three margins
hold. Compare the printed trace and audited endpoint against the historical
run; if they differ, attribute the trace only to the replay.

Report the first usable iterate and the first after which every remaining
iterate is usable, with elapsed native wall time and wall time left to native
return. Missing earlier captures leave the true first unknown; a missing row
breaks a sustained suffix. If callback and printed-log iteration/phase coverage
does not match, or the native iterations do not cover 0 through the native
final count without gaps, report only the first observed usable point as
descriptive. Multiple callbacks at a single iteration remain distinct.
The two-panel figure shows audited cost difference versus time, marking audit
passes/failures, and the worst numeric audit residual divided by its tolerance.
The latter includes the lifted AC branch-flow equations as well as reporting
and accounting checks. The report names the limiting check for each point.

## Operate the diagnostic

From the repository root, use the project environment (`dev`; `notebook` also
installs the offline plotter). The bound historical benchmark and its existing
[Tracy inputs](README.md#check-the-inputs-without-solving) must be available on
the execution host. All new outputs go under the experiment's ignored
`results/large_surplus_replay_*` directory, never into the benchmark record.

```sh
replay() { uv run --no-sync --extra dev python -m experiments.ac_spatial_vectorization.replay "$@"; }
out=experiments/ac_spatial_vectorization/results/large_surplus_replay_001
replay verify "$out"    # solver-free; does not create the output directory
replay bind "$out"      # checks the preflight again and prints a new binding digest
```

Only after separate owner authorization of that digest, launch with the macOS
process/RSS permissions required by the serial supervisor:

```sh
replay start "$out" --authorize-execution APPROVED_REPLAY_BINDING_SHA256
replay status "$out"
replay stop "$out"       # when an operator stop is needed
```

With separately authorized `resume` and the same digest, reuse a terminal unit
without solving again, or restart an interrupted unit from the original cold
start in a new attempt once the exclusive worker lock clears. IPOPT's in-flight
state cannot be resumed. The previous effort and partial trace stay in the old
attempt; lost supervision is charged as an estimate, not a measured duration.
A native/audit rejection or a resource limit is terminal and is not retried.
`complete` means the unit has a terminal disposition; offline analysis further
requires an accepted normal endpoint, clean supervised exit and valid trace.

```sh
uv run --no-sync --extra dev --extra notebook python -m experiments.ac_spatial_vectorization.replay analyze "$out"
```

Analysis can run again without solving and writes a new `analysis/` bundle
containing `audit.json` and `trace.png`. The bundle records the actual analyzer
version and environment separately from the frozen execution binding. A plot
change does not require rebinding or solving. Reanalysis still checks the
historical receipt, frozen inputs and model, coordinate maps, and trace
integrity. It does not rewrite raw evidence or use post-solve audit time as
hypothetical saved IPOPT time.
