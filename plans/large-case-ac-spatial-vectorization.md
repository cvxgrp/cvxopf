# Large-case AC spatial vectorization

**Status (2026-12-03):** branch-terminal **definitions** were batched in
`6ab39dac7`; the [completed benchmark](../experiments/ac_spatial_vectorization/REPORT.md)
is recorded at `d60502fb3`. The [follow-on plan](#follow-on-sparse-ac-maps-and-batched-thermal-limits)
below covers explicit sparse AC maps and batched thermal **limits** with
precomputed inverse ratings. It does not authorize implementation or execution.

## Starting evidence

The starting point is a reported **build-only smoke test on a 400+ bus
case**. The handoff says no solves were run. The original command, case
identifier and input, execution revision, effective build options, and raw
measurements were not located in the checkout or originating discussion. In
particular, it is not known whether the test stopped after constructing the
CVXPY problem or also timed DNLP compilation. Recover the original artifact
before calling any comparison a replay. If it cannot be recovered, choose a
separately identified, authorized large fixture and call that a new baseline.

A **different** record is the November 18 pasted log for a single-step,
243-bus, 451-branch AC OPF. It reports recommended preparation
(`normalize_device_limits`, `exact_fixed_boxes`, and `cost_coordinates`),
CVXPY subexpression warnings numbered 5–12, and a native IPOPT return. It
does not identify the exact case input, source revision, or raw constraint
list. The warning is emitted while constructing a CVXPY `Problem` and is
about expression-tree size. Neither the warning nor the log's native and
end-to-end times is an isolated compilation measurement. Do not use this log
to fill in the 400+ bus smoke-test record.

The [Case118 four-way study](../experiments/case118_spacetime_pq_replay/FOUR_WAY_STUDY_REPORT.md)
tested spatial batching of **Ybus P/Q equations**, alongside time
vectorization. It did not batch physical branch terminals. Its results do not
predict the benefit of this change.

## What the baseline builder did

Source inspection at `841d764e2` on `vectorize`. The semantic groups below are
leads from the 243-bus report, not a verified mapping of all eight warning
indices. Resolve every index against the exact `Problem.constraints` list
that emitted it, including any preparation rebuild. Do not assume two named
groups correspond to two constraint objects.

| Reported group | What the current AC path builds |
| --- | --- |
| Four terminal flow equations: from/to P/Q | [`_make_branch_terminal_flow`](../src/cvxopf/ac_problem.py) builds one expression per physical branch and end, then stacks them into four lifted equalities. Time-vectorized assembly batches time *within* each branch; it still loops over branches. Each end's P and Q expressions reuse its sine, cosine, and voltage product, so four warning indices need not imply four independent causes. |
| P/Q nodal balances | [`_make_step_constraints` and `_build_ac_vectorized`](../src/cvxopf/ac_problem.py) already batch each balance over buses. Under the default `vectorize_pq=True`, the Ybus-entry equations are also batched. Distinguish the P/Q row-sum equations from the device-injection balances. The latter sum contributions from the [shared component assembler](../src/cvxopf/_component_assembly.py); inspect their actual children before attempting a rewrite. |
| From/to thermal limits | In the current default single-step builder, zero-based constraints **#11 and #12** are the from-end and to-end limits of the **first in-service branch with a positive finite rating**, when one exists. [`_make_branch_limit_constraints`](../src/cvxopf/ac_problem.py) appends one pair per rated branch in row order. Each inequality reads that terminal's lifted P/Q variables; neither spans the network. |

That numbering is a source-code observation, not an attribution of the
historical warnings. It gives no reason to batch thermal limits in the first
slice: the four terminal definitions stack expressions across branches, while
each limit acts on one terminal. Revisit the limits only if profiling shows
that building or reducing the collection of per-branch limits is costly.

CVXPY's recursive count follows expression arguments; a reused child can
contribute to multiple counts. For the exact fixture, record each warning's
constraint role, shape, and node count, and trace shared child identities
within the problem. Report both recursive occurrences and unique nodes for
the affected groups. Fewer warning messages alone are not evidence of less
compilation work.

## Proposed order

1. **Batch the terminal definitions first.** In the shared AC terminal
   builder, gather voltages and angles by physical branch row. Form one
   elementwise P/Q expression for each orientation, reusing angle differences
   and voltage products where it stays clear. Use the authoritative
   `BranchAdmittance` coefficients; do not derive terminal flows from
   aggregated Ybus entries. Preserve the four lifted variables, names,
   shapes, units, and zero-valued offline rows. Keep single-step `(nl,)`,
   time-last `(nl, T)`, and stepwise publication unchanged. Avoid a second
   production implementation: use the base revision and independent numeric
   checks as references. Stop at this checkpoint and measure it separately.
2. **Batch the two terminal-limit groups only if the baseline or first
   checkpoint justifies it.** Gather the existing constrained rows and
   apply the same elementwise normalized P/Q limit for each end; one
   constraint object per end need not change the number of scalar limits.
   Preserve row-specific normalization errors and option behavior. Return
   no limits for an empty mask. Keep these measurements separate from the
   terminal-definition change.
3. **Leave nodal balances alone unless a specific child is shown to be
   expensive.** Keep the one P balance and one Q balance with component-owned
   injections. Dense `Ybus`, the off-pattern index list, the `Rp` row-sum map,
   and device incidence arrays are separate memory leads. If profiling shows
   they dominate, propose a separate change with an inventory of metadata and
   downstream consumers. Do not conflate sparse storage or CVXPY's automatic
   sparse dispatch with expression batching.

No new public flag; do not broaden the meaning of `vectorize_pq`. Preserve
the AC formulation, device and cost assembly, starts, numerical preparation,
and solver/default policies. Do not alter other formulations, hierarchy
policy, or retained study inputs and evidence.

## Physical equivalence without a solve

- Assign the **same physical state** to both graphs, including non-flat
  angles, unequal voltage magnitudes, and distinct values across time. Match
  rows by branch identity and original order, and variables by physical
  coordinate rather than by canonical array position. Compare all four
  terminal expressions against the old implementation and an independent
  complex-voltage calculation: compute each end's terminal current from its
  two admittance coefficients and evaluate $S = V\overline{I}$ at that end.
  Test parallel branches, tap ratios and phase shifts, reversed row
  orientation with its corresponding coefficients, charging, and offline
  rows. Vary the assigned lifted flows too, so equality residuals are
  compared away from zero as well as at the matching flows.
- Check the exact mask (in service and positive finite `rateA` when limits
  are enabled); preserve the existing validation of invalid ratings. Compare
  signed limit slack for the same lifted values and both ends, with cases on
  each side of the limit and independently binding from/to ends. Cover zero
  ratings, offline rated branches, disabled limits, an empty mask, and
  adversarial rating normalization. Compare values in per-unit and verify
  reported MW/MVAr/MVA and result order; use tight numerical tolerances
  declared before comparison, exact masks and shapes, and exact offline zeros.
- Use small fixtures to cover single-step and multistep (stepwise and
  vectorized, including `T=1`), sparse/dense P/Q storage, and the existing
  Ybus batching override. Check objective and unaffected nodal/device
  residuals on matched states, lift-variable schemas, and start mapping.
  Because batched indexing changes the differentiated graph, compare
  Jacobian actions at matched states against finite differences on a small
  fixture, including repeated bus indices and multiple time steps. Where
  the compile-only interface exposes Hessian actions, compare those too
  with aligned multipliers and coordinates. Equal scalar counts alone do
  not establish equivalent derivatives or identical canonical ordering.

## Matched build and compilation checks

After approval, compare the base and each candidate checkpoint one change at
a time: a small control, then the recovered large smoke fixture or an agreed
replacement. Use the 243-bus fixture only if its exact input and options are
available. Freeze case bytes/hash, revision, public entry point, horizon,
options and starts, versions/native libraries, thread environment, and
backend, including the effective automatic sparse-dispatch policy. Run a
small number of cold repeats in fresh serial processes, alternating order.
Report individual measurements and spread; a change within repeat variation
is not a demonstrated improvement.

Report three separate wall times:

1. **Public model construction:** from entry to the public builder until it
   returns the completed `OPFBuild`.
2. **DNLP reductions:** from application of the public AC path's effective
   reduction chain until it returns the reduced solver data. If this is the
   only compilation phase timed, report **reduction time**, not full compilation time.
3. **Derivative setup:** time construction of the derivative oracle, including
   Jacobian and, when configured, Hessian setup. The IPOPT adapter can defer
   this work until after the reductions. Stop before the native IPOPT solve;
   if setup cannot be isolated without solving, report it as unmeasured.

Record warning attribution, graph counts, modeled scalar sizes, canonical dimensions and stored
derivative entries where available, and peak RSS with its measurement scope.
Retain failures or memory-limit outcomes and report matched-result and timing
evidence separately. Compare counts by role; object counts can shrink while
scalar constraints are unchanged, and canonical ordering can differ.

## Matched AC solves

Run baseline and candidate through `build.solve()` to see whether the setup
gains carry through to an accepted AC solution. Use an agreed small control
and larger fixture, with single-step and bounded multistep cases as the
common resource limits allow. Use the same case data, starting physical values,
effective solver and preparation settings, threads, and resource limits in
both arms. Compare the original builder with the PR candidate; if another
slice is added, use the preceding checkpoint to isolate its effect.

Measure end-to-end wall time from public model construction through result
extraction, and report native IPOPT time and iterations separately. Recompute
the objective and check feasibility in physical units using criteria agreed
before running. Report all outcomes, including timeouts, failures, and
solutions that fail the audit. Report speedup ratios only for pairs where
both arms pass. If accepted local solutions differ materially in cost or
dispatch, report that difference rather than treating them as interchangeable.

## Decisions for the first benchmark (historical)

- Use the six published 24-hour PES2027 Case118/Tracy joint AC cases. Replace
  the unidentified smoke case with the published PGLib 500-bus GOC snapshot
  at one step, as a new benchmark. See the [case list and preflight](../experiments/ac_spatial_vectorization/README.md).
- Agree on starting states, solver settings, time and memory limits, and
  acceptance criteria before launch.
- Review the build-only measurements before expanding into thermal limits or
  nodal balances. Propose sparse network maps separately if the memory
  measurements justify it.

## Follow-on: sparse AC maps and batched thermal limits

**Question.** Can CVXOPF give IPOPT a smaller, equally accurate system by
expressing two known incidence maps as sparse constants and applying inverse
ratings in two groups of terminal inequalities? Keep CVXPY/DNLP, the lifted
terminal powers, the objective, and the solver. Do not turn on automatic sparse dispatch,
change device models, or port a PYPOWER derivative callback.

### What was observed (single-period scratch experiment)

The public path was `build_opf(case, formulation="ac")` → `build.solve()` →
`extract_results(build)`, using the bundled cases, stock preparation and
`automatic_sparse_dispatch=False` throughout the four CVXOPF arms. On Apple
Silicon, with numerical libraries set to one thread, each arm used one warmup
and three timed **fresh models**; medians exclude imports, case loading and
independent auditing. The source was `d60502fb3`, CVXPY 1.9.3. The planning
checkout at `aa35099b4` differs only by the large-surplus replay tooling.

| Assembly | Bundled Case118 median |
| --- | ---: |
| Stock (already batched terminal definitions) | 1,752 ms |
| Sparse bus row sums and generator incidence only | 511 ms |
| Batched thermal limits with precomputed inverse ratings; stock maps | 1,039 ms |
| Sparse maps and batched limits with precomputed inverse ratings | 88 ms |

The measured within-CVXOPF gain was **~20×** (1,752/88 ms) on single-period
Case118. The earlier **~52×** compared stock CVXOPF/IPOPT (1.80 s) with
pypower8/MIPS (34.4 ms) on separate runs with different starts. The benchmark
asks whether the within-CVXOPF gain reproduces; neither ratio is a pass
threshold or a prediction for multihour AC. On Case9 the stock, combined and
pypower8 times were 25.7, 12.3 and 10.8 ms, respectively. A compact
polar prototype at about 65 ms bypassed some device/result machinery; it is
not a production candidate here.

In separate instrumented Case118 runs, stock → combined changed IPOPT's
stored equality Jacobian entries from 134,305 to 9,541, inequality Jacobian
entries from 1,704 to 960, and lower Hessian entries from 3,356 to 1,868.
Native variables fell from 3,020 to 2,276 and equalities from 2,913 to
2,169; both had 588 inequalities. Both took 16 iterations;
`PDSystemSolverTotal` **wall** fell from 1.104 s to 0.033 s.
A fixed derivative pattern can contain structural zeros. Neither
the ~20× end-to-end ratio nor that timer identifies a particular ordering,
pivoting or factorization mechanism; neither establishes multistep reliability.
The nominal Case118 has 186 branches rated 9,900 MVA. Changing only the
unique external 9→10 row's `RATE_A` to 331 MVA gave stock and combined cost
129823.271955 to six decimals; combined independently recomputed imbalance
was below 9e−8 MVA with zero measured overload at either end.

Local provenance: `case118_speed_probe.py` in
`/Users/bmeyers/Documents/Codex/2026-11-30/pp/outputs/` (SHA-256
`52ad552cb0cab9a9a10743c08a432a641a801f1f768270a53188f5f344cc5ca5`),
with `work/profile_stock.txt` and `work/profile_rp+cg+batch.txt` under the
same `pp/` directory. The probe's `--variants stock sparse-maps batched-limits combined --runs 3`
and `--binding` select the nominal matrix and changed rating, respectively.
It substitutes private functions in-process and its audit assumes this fixture;
the production tests and benchmark must work without that script.

### Two independent implementation slices

1. **Sparse constants only where AC uses them.** For sparse P/Q storage,
   `Rp` has shape `(nb, len(rows))`, one unit at `(rows[k], k)` for each
   ordered Ybus entry (not each physical branch). `Cg` has shape `(nb, ng)`,
   one unit at `(ext_to_int[g.bus], k)` per online generator and a zero
   column for each offline generator. Preserve repeated bus IDs in separate
   generator columns. Both multiply per-unit vectors or time-last matrices;
   neither introduces a base-MVA factor. Leave the dense P/Q row-sum path
   and all other incidence maps unchanged.
   For this slice, keep the dense helpers and public `OPFBuild.data["Rp"]` /
   `["Cg"]` contracts. Prepare an internal CSR operand once per AC build
   from each existing map used, reuse across P/Q and periods, and keep
   generator ownership in its adapter. For example, pass the AC-only choice
   through `component_requests(formulation, ...)` to generator preparation;
   `PreparationContext` itself has no formulation. Select the CSR operand in
   the AC bindings, not by reactive capability (SOCP shares it). Check single,
   stepwise and vectorized bindings; the adapter's `_array` is a dense type cast.
   Do not pass CSR through that contract or change the common generator
   factory's return type. Direct CSR construction might later save dense
   allocation, but would need a separate metadata decision. This proposal
   claims sparsity at the **solver** boundary, not dense-free preparation.
   See [map preparation](../src/cvxopf/_admittance_preparation.py),
   [generator metadata](../src/cvxopf/generator.py), and
   [component bindings](../src/cvxopf/_component_adapters.py).
2. **Batch limits and precompute inverse ratings.** In
   [`_make_branch_limit_constraints`](../src/cvxopf/ac_problem.py), use
   the existing ordered indices of online, finite, positive `RATE_A` rows.
   With limits disabled or no such rows, return no inequalities. Preserve
   in-service rating validation, the `sparsity_tol` guard, and the
   row-specific error for a nonfinite or nonpositive normalized rating.
   Compute `r = RATE_A/baseMVA` numerically on the selected rows only.
   Validate that both `r` and its numerical reciprocal `s = 1/r` are finite
   and positive before building expressions; identify the physical row on
   failure. For each end, scale its lifted per-unit P and Q separately with
   `cp.multiply(s, P)` and `cp.multiply(s, Q)`, then sum their elementwise
   squares and bound each entry by one. For K rated rows use `s` of shape
   `(K,)` for single-step and each stepwise group; for time-last `(K,T)` use
   `(K,1)`, including K=1 or T=1. The scalar inequality count remains 2KT. Original from/to
   interleaving becomes a from block and a to block per group. Identify
   rows/duals by **(original branch row, end, interval)** in CVXPY's actual
   flatten order; audit preparation/restoration, raw dual consumers and
   tests before retiring positional assumptions. Do not add a public dual
   field. Preserve all six extracted terminal fields, units, order, shapes
   and unsuccessful-result schema.

### Correctness before timing

- **Isolate the two thermal changes without solving.** On a four-rated-branch,
  three-period example, cross grouping (one inequality per branch end vs.
  one block per end) with arithmetic (divide by the rating vs. multiply by
  its numerical reciprocal). Hold maps, lifted flows, ratings and DNLP settings
  fixed; compare signed residuals by branch/end/time in all four cells.
  Record native variable, equality and inequality counts before IPOPT runs.
  In the reviewer's small reduction, division gave 48 variables / 36 constraint
  rows with either grouping; reciprocal multiplication gave 24 / 12 with
  either grouping. Check the defining equalities for the eliminated rating
  auxiliaries. This isolates a **structural** difference, not a runtime gain;
  these controls do not add timed solves.
- **Solver-free, each change and both.** Compare maps against direct bus
  accumulation on distinct P and Q values with nonconsecutive external IDs,
  colocated/offline generators and empty rows/columns where supported. Check
  actual sparse expression operands and unchanged dense published metadata
  (also on SOCP/DC). Compare old/new signed thermal slacks at deliberately
  unequal terminal powers: make *only* a later rated row violate at its to
  end, then only its from end at a different time. Mix parallel, offline
  rated and unrated lines; include disabled/all-unrated and invalid ratings.
  Use K different from T to catch a transposed broadcast. Compare every row
  by identity, not just the greatest overload. Keep scalar counts, update
  object-count expectations, and use distinguishable per-row multipliers
  to check dual mapping and Jacobian/Hessian actions at nonflat states.
  Structural zeros/order may change; numerical derivatives in matched
  coordinates should agree. Cover sparse/dense P/Q and the existing
  `vectorize_pq` override without expanding the timing matrix.
- **Public solves after authorization.** Use the four assembly arms on
  nominal Case9, nominal Case118 and the 331-MVA Case118. Require successful
  native termination, public optimal status and finite complete outputs.
  Recompute from voltages and physical branch admittances (including taps,
  charging and shunts): both terminal powers, bus P/Q balance against actual
  device injections, voltage/device bounds, each enforced MVA limit, and
  objective from engineering-unit costs. Check the tightened line actually
  binds at the expected end against a stock reference and that removing that
  limit changes its loading; paired feasible objectives alone would miss
  two builds both dropping it. Compare branch reports with recomputed values
  including offline zeros; never treat zero rating as zero capacity.
  Use the [branch behavior tests](../tests/test_ac_branch_limit_behavior.py):
  1e−4 MVA thermal and 1e−7 normalized squared violation. Propose 1e−4 MW/MVAr
  nodal residuals and paired cost agreement within `1e-5 + 1e-7*abs(stock cost)`
  for the bundled cases; freeze before running. Also apply the existing
  [snapshot audit settings](../experiments/ac_spatial_vectorization/settings.example.json)
  for independent cost reconstruction and bounds. A changed local solution
  is a reported difference, not an excuse to adjust tolerances.
- **Time coupling.** Check single vs multistep T=1 and stepwise vs
  time-vectorized T=3 with the [Case9 storage/terminal fixture](../tests/test_vectorized_ac.py)
  (half-hour intervals, 25-MWh initial and equality-terminal state, distinct
  loads across time). Audit all bus/branch/time rows, storage
  power and every SoC transition from the same initial state, terminal
  policy, and integrated cost; check public time-first result order. Use
  that fixture's original acceptance tolerances. Check stock and combined,
  including the supported prepared path with its full
  start and multiplier restoration; use isolated arms if a difference needs
  attribution. Solver timing is not a CI pass/fail test.

### Required hour-6047 decision gate

Use the [three-hour, time-only Case118 historical fixture](../experiments/case118_spacetime_pq_replay/ORACLE_INVESTIGATION.md),
not a new Case118 load slice. On CVXPY 1.9.3 / SparseDiffPy 0.6.1 the
historical default density dispatch hit 3,000 iterations. Disabling it
recovered the accepted 70-iteration solution and all old-stack result fields.
At the frozen start, the two routes had identical numerical Jacobians but
36,167 vs 412,439 stored entries. **Explicit CSR with the global conversion
disabled is a third configuration, not the successful historical control.**

Use the retained shard-008 primary at 6047, its input archive, scientific
audit, historical source and native environment. Verify the unchanged control
using the [historical harness](../experiments/case118_spacetime_pq_replay/dense_route_control.py).
For candidates, use a separately identified overlay on that source containing
only the proposed assembly deltas; keep the original snapshot and evidence
untouched. Record the link from the tested overlay to the production change.
Run the same time-only representation, demand/device/terminal data, effective
IPOPT options, exact Hessian, MUMPS, iteration cap and thread settings.
Keep automatic dispatch disabled in every new arm. Before native entry:

- **Unchanged control:** require exact agreement with the archived full
  native starting vector and bounds, including every auxiliary coordinate.
- **Candidate:** match physical starts, shared auxiliary starts and their
  bounds by identity. If the layout is unchanged, retain the full-vector
  check. If dimensions change, identify every removed coordinate and its
  defining equality, verify that the archived start satisfies the definition,
  and substitute its fixed value into the stock model. In those common
  coordinates compare the objective, row-aligned constraints and bounds,
  Jacobian, and Lagrangian Hessian with matched objective factor and
  constraint multipliers. A shorter vector is expected when constant-rating
  auxiliaries disappear; an unexplained coordinate, row or bound blocks the
  candidate. Do not modify the historical control or guess a permutation.

Compare stock and combined first; if combined fails, test limits-only and
maps-only to identify an independently viable slice. Require original native
and physical acceptance plus a matched scientific result; report cost,
trajectory deltas, iterations and wall time. Exact iteration history or
bitwise output equality is not required of a different assembly. No rescue
start, relaxed tolerance or silently substituted present-day model.

The [24-hour large-surplus replay](../experiments/ac_spatial_vectorization/REPLAY.md)
instead observes accepted-quality *iterates* of historical batched attempt
000045. It is not hour 6047, a new timing arm, or a substitute for this gate.

### One production multihour pair before a default change

The 6047 historical builder still loops over branch-terminal definitions.
To test the combination that would ship, run **one stock/candidate pair**
on the already-bound [24-hour Case118/Tracy forced-shedding fixture](../experiments/ac_spatial_vectorization/README.md#cases):
hours [1165, 1189), original demand multiplier and storage endpoints,
vectorized time assembly and E3+ component-first preparation. Both production
revisions use the already-batched terminal definitions; only the maps and
thermal-limit representation differ. Match the physical start and shared
auxiliaries as above, native options, environment and resource limits.

Before launch, record numerical margins for paired **device cost, energy
not served (MWh), and build-through-extraction wall-time regression**. Apply
the fixture's existing physical and accounting audits to both arms. Report
the paired differences, native time and iterations; the [earlier pair's
88 iterations](../experiments/ac_spatial_vectorization/REPORT.md) are context,
not a required outcome. This pair screens for a material regression on a
prepared production case; it does not estimate a general multihour speedup.

### Timing and adoption

Keep the four timed single-period arms: maps dense/sparse crossed with
**stock limits** (scalar, division) or **candidate limits** (batched,
reciprocal multiplication). Disable automatic sparse dispatch in all arms.
The thermal contrast measures the two thermal changes together. Do not
attribute a timing difference to grouping or arithmetic alone.
Use separate reference/candidate revisions or experiment-private bindings,
not permanent public switches. Pin the baseline to `d60502fb3` or document
production-tree identity to it; record candidate source/lockfile, actual
Python/CVXPY/SparseDiffPy/cyipopt/IPOPT/linear-solver builds, machine,
case bytes, preparation, native start and effective options. In a serial
one-thread environment, time one untimed warmup then three fresh builds per
arm/fixture, rotating arm order across repetitions. Report each elapsed time,
median and range. Primary clock: before public build through extraction;
exclude imports, case I/O, independent audits and profiling. On separate
instrumented pairs distinguish build, DNLP reductions, derivative setup,
native solve and extraction. Record IPOPT exit, iteration count, equality
and inequality Jacobian slots, lower Hessian slots, and
`PDSystemSolverTotal` **wall** (not pure factorization time). Mark missing
counters unavailable. Small-case timings and pypower8 are context, not
speed targets. Report all failures; compare speed only on accepted pairs.

Reuse the [matched benchmark infrastructure](../experiments/ac_spatial_vectorization/README.md)
for longer runs, with new results kept separate: one serial worker/one
numerical thread, proposed limits of 16 GiB sampled RSS and 3,600 s per
worker; freeze settings and timings before launch. Retain each attempt,
audit and exit, resume only unfinished work, and issue a compact final report.
The seven-case first-slice matrix need not be repeated to answer this question.

**Decision for Bennet:** approve or revise the AC-only, metadata-preserving
design and bounded gates before implementation/execution. Recommend a default
only if both changes preserve the contracts and physical checks, pass the
historical 6047 regression, yield repeatable single-period gains beyond timing
spread, and meet the predeclared margins in the production multihour pair.
If only one slice qualifies, propose that slice alone. If the gain is
confined to single-step and multistep regresses,
consider a single-step-only rollout under separate review; otherwise retain
stock. Missing historical inputs, unresolved dual/physics discrepancies or
an unrepeatable benefit defer the affected decision. No solver tuning,
general DNLP modifications or broader timing campaign are implied.
