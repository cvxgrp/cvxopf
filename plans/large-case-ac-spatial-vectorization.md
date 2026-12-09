# Large-case AC spatial vectorization

**Status (2026-12-05):** the eight-case production study and the nine-case
dependency comparison are complete. A separate PGLib 500 diagnostic found
that an SOCP-derived start reduced IPOPT iterations on both stacks. The
[eight-case initialization follow-up](#does-an-socp-start-pay-for-itself-on-the-other-eight-cases)
is proposed for review only; it does not authorize solves or a default change.
A **terminal definition** calculates real and reactive
flow at a branch end. A **thermal limit** constrains the magnitude of that flow
against its rating. Batching the definitions and rewriting the limits were
separate changes. The **maps** sum flows at buses (`Rp`) and assign generators
to buses (`Cg`).

| In order | What changed between the arms? | What did we learn? |
| --- | --- | --- |
| 1. [Original seven-case benchmark](../experiments/ac_spatial_vectorization/REPORT.md) | Per-branch → batched **terminal definitions** (`812aa7d62` → `6ab39dac7`). Both used dense maps and per-branch thermal limits. | All seven pairs passed; six finished faster with batched definitions. Large surplus took more iterations and finished later. |
| 2. [Single-period Case118 speed probe](#what-was-observed-single-period-scratch-experiment) | Starting **with batched definitions already in place** (`d60502fb3`), vary the maps and thermal limits in scratch code. Both changes were subsequently implemented in `511ad8df6` (maps) and `ca3167768` (limits). | Stock → combined was 1,752 → 88 ms within CVXOPF (~20×). The ~52× comparison was stock CVXOPF versus pypower8, not the improvement within CVXOPF. |
| 3. [Historical hour-6047 replay](../experiments/case118_spacetime_pq_replay/HOUR6047_ISOLATED.md) | Apply the newer map/limit changes to a frozen three-hour model. All four arms retain that historical model's **per-branch terminal definitions**. | Control and limits-only passed (70 and 249 IPOPT iterations); maps-only and combined hit 3,000. This is a convergence counterexample, not a timing replication of step 2. |
| 4. [Eight-case production study](#eight-case-production-study) | Same comparison as step 2 on production snapshots, then baseline vs. combined on step 1's seven **inputs**. Both builders already batch terminal definitions. | All 26 timed solves accepted. Nominal Case118: 1.684 s → 0.089 s (18.9×). Six of the other seven pairs met cost/ENS margins and were 3.72–11.86× faster; large surplus missed the cost margin. |
| 5. [Dependency comparison on nine production cases](#dependency-comparison-on-nine-production-cases) | Compare the pinned stack with CVXPY 1.9.4 / SparseDiffPy 0.10.0, with CI-fixed thermal limits in the limits-only and combined arms. Include the actual three-hour window from step 3. | Both cohorts completed. On the combined PGLib 500 case, the same flat start gave 2.81 s pinned vs. 13.42 s upgraded. A separate replay traced the difference to 194 vs. 1,130 IPOPT iterations. |
| 6. [PGLib 500 initialization diagnostic](../experiments/ac_spatial_vectorization/PGLIB500_SOCP_START.md) | Keep the combined AC builder and IPOPT settings fixed. Replace the flat primal with one recovered from a shared SOCP solution. | Both stacks took 42 iterations and passed the AC audit. Including the SOCP, wall time fell to 1.03 s pinned and 0.87 s upgraded. |
| 7. [Initialization follow-up](#does-an-socp-start-pay-for-itself-on-the-other-eight-cases) **(proposed)** | Change only initialization on the upgraded combined builder across the eight remaining cases. | Does the SOCP save total time at comparable AC cost and service? Does it also help when a causal start already exists? |

Step 3 supplies the ninth case's inputs and motivation, **not** its production control.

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

### Correctness checks and separate solve approval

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
- **Public correctness solves require separate owner approval.** Use the four
  assembly arms on nominal Case9, nominal Case118 and the 331-MVA Case118.
  Require successful native termination, public optimal status and finite
  complete outputs.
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
  is a reported difference, not an excuse to adjust tolerances. These are
  separate from the timed study; approval to run the benchmark does not include
  them.
- **Time coupling.** Check single vs multistep T=1 and stepwise vs
  time-vectorized T=3 with the [Case9 storage/terminal fixture](../tests/test_vectorized_ac.py)
  (half-hour intervals, 25-MWh initial and equality-terminal state, distinct
  loads across time). Audit all bus/branch/time rows, storage
  power and every SoC transition from the same initial state, terminal
  policy, and integrated cost; check public time-first result order. Use
  that fixture's original acceptance tolerances. Any time-coupling solves
  also require separate approval. Check stock and combined,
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

<a id="eight-case-production-study-planned"></a>

### Eight-case production study

**Completed on CVXPY 1.9.3 / SparseDiffPy 0.6.1.** The [study runner and reporting
instructions](../experiments/ac_spatial_vectorization/PRODUCTION_STUDY.md) apply to
the retained `production_study_001` under that experiment's `results/`
(binding SHA-256 `7de0058963880df4c30bd29604e256cd4c611432d11d51f334bbc65413579259`).
All four warmups and 26 timed solves passed their individual audits; 18 worker
groups consumed 36.1 minutes in total. Large surplus took 1,011 s vs. 91.9 s,
but combined's operating cost was 0.0254 lower, outside the 0.0149 margin:
two accepted solutions, no like-for-like speedup claim. Across the six
24-hour cases, sampled peak RSS was 4.87–7.30 GiB for baseline and
1.12–1.17 GiB for combined. The protocol below records what was tested.

This replaces the proposed forced-shedding-only production screen. Forced
shedding is now one of six 24-hour cases, not an extra pair. **Baseline**
means the production builder at `d60502fb3`: batched terminal definitions,
dense maps, per-branch limits using division by rating. **Combined** means
`ca3167768`: the same definitions, sparse maps, and one thermal-limit block
per end using inverse ratings. Use those source snapshots or verify identity
of the relevant production code. Do not use `812aa7d62` or substitute the
old seven-case timings for newly measured baselines.

1. **First, reproduce the speed probe on nominal bundled Case118 (one period).**
   Use the original case bytes and stock public `build_opf` → `build.solve()`
   → `extract_results` path, default start and effective IPOPT settings. Time
   four CVXOPF arms: baseline, maps only (`511ad8df6`), limits only (the
   committed limit change on baseline maps), and combined. Verify which
   production operands and limit expressions reach each build; use
   experiment-private bindings for mixed arms, not new public switches.
   Use the arm order listed above. In each arm's worker, run one untimed warmup
   with the same acceptance checks. Only an accepted warmup admits the three
   timed fresh models. If the warmup is numerically rejected, fails the audit,
   or hits a resource limit, retain its outcome and effort, skip that arm's
   remaining timed repetitions, and proceed to the next arm. Mark skipped
   repetitions as not run, not as failed solves. Retain each timed repetition
   by arm and repetition number. A numerical or audit rejection of a timed
   repetition does not block the next one while the worker is within its limits.
   After an interruption that leaves work pending, keep finalized observations;
   on authorized resume, warm the
   replacement process before timing only the remaining pending repetitions.
   The same warmup rule applies. Record all warmups as effort, never as timed
   samples. Report every observation and the accepted count out of three.
   Report the three-run median and range only for a complete accepted series,
   and the baseline/combined median ratio only when both series qualify. A
   smaller ratio than the original ~20× is a result, not a reason to tune
   settings or withhold the seven other cases. The retained 34.4 ms
   pypower8/MIPS time is cross-package context, not a CVXOPF arm or target.
   Separately approved correctness solves are not part of the timing counts.
2. **Then compare baseline versus combined on all seven original fixtures.**
   Run one fresh solve of each arm per fixture (14 attempts before any
   interruptions); counterbalance arm order across cases. Use the
   [original fixture definitions, hours and input provenance](../experiments/ac_spatial_vectorization/README.md#cases):
   **large surplus, large deficit, deficit depletion, surplus to deficit,
   deficit to surplus, and forced shedding**, each a 24-hour joint Case118/Tracy
   AC problem with the original demand multiplier, cost data, storage
   endpoints, vectorized time assembly and E3/E3+ component-first preparation.
   The seventh is the pinned **PGLib 500-bus GOC typical-operations** snapshot,
   a stock single-step AC build without added storage or Tracy inputs.
   No donor starts, recovery ladder, four-arm sweep on these seven, or repeat
   of the old compile-only matrix. One pair per fixture describes those
   observations; it does not estimate timing variability.

**Compare like with like.** Keep automatic sparse dispatch off. Before launch,
bind fixture hashes, production and harness sources, lockfile, machine,
Python/CVXPY/SparseDiffPy/cyipopt/IPOPT and linear-solver builds, per-case
preparation, initialization and effective native settings. Verify the actual
physical and shared auxiliary starts/bounds by identity, accounting for
removed fixed-rating coordinates as above; identical full native lengths
are not required. Use one serial worker and one numerical thread. Enforce
3,600 s and 16 GiB sampled RSS per whole worker. For the nominal Case118
probe, that hour covers the warmup, all three repetitions, and worker
overhead together; it does not reset between solves. For the other seven
fixtures, it covers each single-solve worker. Freeze iteration limits and
physical/accounting tolerances before running. Preserve the original audits.

**Proposed paired-result margins.** Use these as reporting thresholds, subject
to owner approval before binding. They do not change the solver settings or
any individual solution's physical and accounting acceptance checks.

| Quantity | Proposed margin relative to the matched baseline |
| --- | --- |
| Operating cost excluding load-shedding penalties | Absolute difference at most **0.01 cost units + 0.01% of the absolute baseline operating cost**. Use independently reconstructed costs and still report the total objective, including any shedding penalty. |
| Energy not served (ENS), where applicable | Absolute difference at most **0.01 MWh + 0.001% of baseline ENS** over the entire window. Sum shed MW across loads and intervals, multiplied by the interval length in hours. |
| Build-through-extraction wall time | Flag a regression when the candidate is slower by **more than the larger of 0.10 s or 10% of baseline time**. Use complete three-run medians for the nominal speed probe, and observed paired times for the seven other fixtures. |

The cost and ENS floors give the margins meaning near zero. For scale, a
49-cost-unit baseline gives a cost margin of about 0.015 cost units, while
571,000 MWh of ENS gives an ENS margin of about 5.72 MWh. Report actual deltas
even within these margins. If cost or ENS is outside its margin, keep both
physically accepted results and show their times, but flag the outcome
difference and omit a like-for-like speedup claim. Report reactive dispatch
differences without treating them as an acceptance or agreement threshold.
The timing margin is a regression flag, not a test of statistical repeatability.

**What to report.** The primary clock covers public build, solve and extraction
on the quiet path, with no verbose IPOPT logging or profiling. Keep imports,
case I/O and independent audit outside it. Inspect the graph on a separate
build; do not precompile a timed model. Capture the actual native start and
options in memory at handoff. Exclude and report benchmark-only capture time
separately; verify, hash, compress and write the receipt after timing. The
existing worker's in-clock receipt write is not part of the original 88 ms
comparison. For every case show each arm's disposition, primary time when
available, sampled peak RSS and physical audit. Report IPOPT exit, iterations,
and native seconds when available on the quiet path; otherwise mark the missing
fields unavailable. Do not change logging or rerun an arm just to fill them.
Distinguish acceptance of an individual solution from agreement between
solutions: compare cost, ENS, curtailment and device trajectories where
applicable. Keep materially different local dispatches visible. Report speedup
only for comparable, audited pairs with matched settings and starts. Keep all
failures and consumed effort in the denominator for completion. Build, DNLP reductions,
derivative setup, extraction, stored derivative counts and IPOPT's
`PDSystemSolverTotal` wall time are diagnostic breakdowns when available,
not alternative definitions of end-to-end time.

**Completion and decision.** Reuse the [serial benchmark supervision and
resume protocol](../experiments/ac_spatial_vectorization/README.md#stops-and-resume)
with a new binding and result directory; the older runner's hard-coded
revision pair and work list are not this study. Select the shared supervisor's
`journal_stop=True` path, as in the [isolated hour-6047 runner](../experiments/case118_spacetime_pq_replay/hour6047_isolated_timed.py).
Before launch, rehearse with a fake worker: interrupt cleanup after a recorded
resource-limit stop and verify that resume retains the censored unit, does not
retry it, and selects the correct next unit. A numerical rejection,
audit failure or observed resource limit is a terminal observation for that
attempt: preserve it and continue the other arms and cases. A whole-worker
resource limit ends that worker's series; retain finalized repetitions and
distinguish a censored repetition from those never started.
An unmatched input/start, loss of required monitoring or unconfirmed cleanup
is not a numerical result; stop affected execution for review. Resume only
unfinished work under unchanged settings. The historical hour-6047 rejection
remains evidence against an unconditional multistep default, not a reason to
skip this study. Report single-period and multihour findings separately; no
default change, solver tuning, isolated-arm follow-up or launch is authorized
by this plan. Runner review and owner execution approval are separate steps.

### Dependency comparison on nine production cases

**Question.** CVXPY 1.9.4 admits SparseDiffPy 0.10.0, which incorporates
[faster Hessian evaluation for certain sparse products](https://github.com/cvxpy/cvxpy/issues/3683).
Test the two released packages as **one** change. Measure the effect on each
production assembly, and whether the advantage of sparse maps plus rewritten
limits persists. An end-to-end time cannot identify a Hessian speedup, a change
in IPOPT iterations, or either package's individual contribution.

**Builder sources.** Use the same four builders on both dependency stacks.
Baseline (`d60502fb3`) and maps only (`511ad8df6`) are unchanged from
step 4. Combined uses `6f6758273c1bde06bb3753c646780b843a811123`, which
includes the CI fix to the batched AC thermal limits. For limits only, use
the baseline source with just the thermal-limit helper from that same
CI-fixed commit, retaining the dense maps. Verify and bind the resulting
source snapshot for each arm. Keep the original step 4 combined and
limits-only results under their recorded source identities; they are not
comparison cells for the corrected builders.

| Production workload | Pinned: CVXPY 1.9.3 / SparseDiffPy 0.6.1 | Upgraded: CVXPY 1.9.4 / SparseDiffPy 0.10.0 |
| --- | --- | --- |
| Nominal Case118, one period: baseline, maps only, limits only, combined | Reuse baseline and maps-only series from step 4. Run limits only and combined with the CI fix, each with one audited warmup and three timed fresh builds | Run all four arms in the original order, each with one audited warmup and three timed fresh builds |
| Six 24-hour Tracy cases and the one-period PGLib 500 | Reuse the seven baseline runs from step 4. Run the CI-fixed combined arm once per fixture, including large surplus | Run all seven baseline/combined pairs with the same fixtures, counterbalanced order and settings as in step 4 |
| Shard 008, hours `[6047,6050)`, three-hour hard-target primary | New combined and baseline runs, one solve each | Same builders, one solve each in the same order |

Admit the 13 unchanged baseline and maps-only timed observations from their
verified receipts without editing the archive. On the pinned stack, schedule
the 6047 pair first, then the two nominal Case118 arms, then the seven
combined runs in the original case order. On the upgraded stack, preserve
the original workload order and append 6047. That is **43 new timed solves**
(15 pinned and 28 upgraded), **6 warmups** (2 pinned and 4 upgraded), and
**31 serial worker groups** (11 pinned and 20 upgraded) before interruptions,
assuming the warmups pass. There is no recovery ladder or extra profiling
solve in this study.

**Build the ninth fixture from evidence, not from its hour number.** Use the
[retained primary and its provenance](../experiments/case118_spacetime_pq_replay/HISTORICAL_PROVENANCE.md):
`s4b-shard-008/ac-006047-spec-00/{request,start}.json` beneath
`experiments/case118_vectorization_replay/results/case118_vectorization_replay/run/`.
Resolve and verify the request's references, predecessor and S4 outer inputs;
use the three annual-study intervals, not a Tracy CSV slice or the entire
shard. Bind the bus/branch/device identities, P and Q demand, availability,
ratings, device costs and limits, one-hour step, realized initial energy and
each device's hard target at boundary 6050. Reconstruct the physical inputs
against the archived window and preserve the primary's **assigned causal
start**, including both ends' branch powers and all storage boundaries.
Neither the converged outcome nor a recovery solution supplies a start.

On both stacks, build these inputs through the **same production multistep**
baseline (`d60502fb3`) and CI-fixed combined (`6f6758273`). Use vectorized time
and P/Q assembly, batched branch-terminal definitions, the multistep
component-first AC preparation and existing quiet paired IPOPT options,
with automatic sparse dispatch off. Retain the window's physical model;
do not import historical builder code or give this case the Tracy devices,
shedding policy or endpoints. Map the archived physical start by coordinate
identity and units; check it at the actual solver handoff after preparation.
Derive new auxiliaries from their definitions and align shared coordinates
and bounds, accounting for fixed coordinates and rating lifts. Do not copy
the old flat native vector by position. If a required input, start or audit
cannot be reproduced, stop before timing and report the discrepancy rather
than substituting a flat start or another case.

**6047 acceptance (same rule for all four cells).** Require native IPOPT
status 0, extracted status `optimal`, and finite, identity-aligned results
of the correct shape for **all three hours**. Route this fixed-load case to
the [annual AC audit](../experiments/case118_annual_hierarchy/audit.py)
(`audit_probe`, terminal check on), not the Tracy sheddable-load audit.
Use the [frozen annual tolerances](../experiments/case118_annual_hierarchy/p0_fixture.py):
P/Q balance and voltage violation ≤ 1e-6 p.u.; both branch ends within
1e-4 MVA and 1e-7 normalized squared excess; SoC recurrence ≤ 1e-4 MWh
and endpoint error ≤ 1e-3 MWh per battery. Retain its curtailment and
branch-loss checks. Compare injections and both terminal flows reconstructed
from voltages/admittances with the reported P/Q at 1e-6 p.u. Check fixed
P/Q withdrawals against the bound demand, and use the annual
[`box_residuals`](../experiments/case118_annual_hierarchy/s5_speculative_archive.py)
on the aligned 6047 slice: generator P/Q boxes, storage energy and inverter
limits, nondispatchable availability, curtailment identity and inverter limits,
and full fixed-load service. Limits are 1e-6 p.u. of base MVA for power and
1e-4 MWh for energy. ENS is inapplicable, not a missing shedding output.
Independently integrate the conditioned generator polynomials in MW and the
storage cycling cost over the three steps; compare reported cost components
where exposed and the reported objective against the reconstructed sum using
the step 4 snapshot accounting tolerance (1e-4 cost units + 1e-8 times the
absolute reconstructed value). This is a within-solve accounting check,
distinct from the between-solution cost margin.

Rehearse this audit without solving: use the retained accepted control's
three-hour result from `timed-hour6047-001` as a positive **audit fixture
only**. Reject independent copies with a second-hour active balance error
and with a wrong final battery energy; assert the corresponding residual
fails in each case. Never feed these result arrays to a new solve.

**Admission and execution.** Preserve the pinned environment and its lock;
prepare a separate upgraded environment/lock and fresh result roots for the
two new execution groups. Bind the same CVXOPF production snapshots, fixture
bytes and effective solver settings. Compare runtime inventories and native
binaries on the same host, holding Python, NumPy/SciPy, cyipopt, IPOPT/MUMPS,
BLAS and thread counts fixed. Disclose any unavoidable additional runtime
change for review before launch. Reuse the existing serial supervisor,
receipts, stop/resume and reporting path; add only the fixture, cohort
selection and cross-environment analysis needed. Keep the old archive
readable under its recorded binding, without requiring the analyzer to run
under the old environment or editing the old receipts.

Before timing, demonstrate on separate, solver-free builds that each arm
uses its intended graph, the original eight fixtures match their recorded
inputs/starts/options, and all four 6047 cells consume the same physical
problem and start. Verify that the reused baseline and maps-only receipts
match the bound source, inputs, starts and settings for those cells. Do not
substitute the original limits-only or combined receipts if a new run is
missing or rejected. Inspect the actual DNLP reduction on **both** stacks;
explain any changed native layout or adapter behavior and verify equivalence
on the common physical/shared coordinates. Do not weaken the check to get
the new version through preflight. Rehearse admission, report generation
using retained and new-format records, and interrupted/resumed work without
solving. Review the implementation, environment diff and binding digests,
then seek separate owner launch approval.

Keep step 4's build-through-extraction clock, native timing when available,
one numerical thread, one worker, **3,600 s and 16 GiB per whole worker**,
physical audits and reporting margins. Retain unsuccessful attempts, spent
effort, censored times and missing diagnostics; do not tune or retry a
numerical rejection. An interruption resumes only unfinished work under its
own binding. Keep both execution generations separate from analysis revisions.

**Readout.** For each case report (1) pinned vs. upgraded at fixed assembly
and (2) baseline vs. combined within each stack. For cross-stack deltas use
the pinned result as reference; for assembly deltas use that stack's baseline.
Apply the step 4 cost/ENS margins to the actual pair being compared. Show
acceptance, cost, ENS where applicable, trajectory differences, wall time and
sampled peak RSS; give a speedup only for matched, accepted, economically
comparable outcomes. Retain all three nominal samples and their median/range;
the other fixtures have one observation per cell, not timing distributions.
Identify the source revision and execution session in the table: the
retained step 4 runs, the new pinned-stack runs, and the upgraded-stack runs
are separate cohorts. Cross-stack comparisons, and pinned-stack assembly
comparisons that pair a retained run with a new one, are **between-session
observations**. Matching the host, binaries, thread counts and clock limits
confounding, but does not eliminate run-to-run host variation. Do not rerun
the unchanged baseline or maps-only arms to estimate it.
For 6047, lead with **which of the four production solves converge and pass
the independent audit**. If both arms pass before the dependency upgrade,
that establishes convergence on this window for the baseline (`d60502fb3`)
and CI-fixed combined (`6f6758273`) builders on the pinned stack. A rejection
before the upgrade and a pass afterward for the same builder would document
a changed outcome on this case, not prove a general fix. Historical time-only
results remain context only.
This plan authorizes neither dependency adoption nor a change of AC defaults.

### Does an SOCP start pay for itself on the other eight cases?

**Decision.** Test whether solving the matched SOCP first is worth its cost
when AC would otherwise use its ordinary input-only start. PGLib 500 motivated
the question; count it as discovery evidence, not a ninth confirmation or a
reason to repeat it. The proposed first pass uses only the upgraded stack
(CVXPY 1.9.4 / SparseDiffPy 0.10.0) and step 5's combined builder
(`6f6758273`). This is an initialization comparison, not another comparison
of builders or dependency versions.

| Fixture | Ordinary AC control | What this pair tells us |
| --- | --- | --- |
| Nominal Case118, one period | Fresh build with the stock start and the nominal probe's effective IPOPT options | Does paying for a conic solve make an already easy case slower? |
| Six 24-hour Tracy cases: large surplus, large deficit, surplus-to-deficit, deficit-to-surplus, deficit depletion, forced shedding | Each case's prepared, input-only primary start and its paired AC options | Does initialization help across different operating conditions, storage boundaries and load service? |
| Annual shard 008, hours `[6047,6050)` | The mapped **causal** primary start from the preceding controller state, with its three-hour hard target | Is SOCP helpful even against an informed start? Report separately from the seven cold-start cases. |

**Make the two arms differ only in the primal start.** Both solve the same
AC problem through the public build/solve/extract path. The seeded arm first
solves one CLARABEL relaxation of the **entire AC horizon**, not independent
hourly relaxations. Match device identities, costs, ratings, hourly P/Q
demand and availability, initial battery energies, dynamics and per-device
terminal targets. Preserve the fixed-load vs. sheddable-load distinction.
Use the stock SOCP for nominal Case118 and the repository's prepared SOCP
policy for the multistep cases (normalized device limits, exact fixed boxes,
and `joint5`). Use the same explicit [prepared E3 CLARABEL profile](../experiments/case118_tracy_2021/e3_prepared.py)
for all eight donors, independent of how the model is built: QDLDL, one thread,
5,000 iterations, relative gap `1e-6`, absolute gap and feasibility `1e-10`,
and minimum termination step `1e-8`. Set the reduced absolute and relative
gap, feasibility, and absolute and relative infeasibility tolerances to
`1e-10`, and the reduced k/t ratio tolerance to `1e-6`. Bind the effective
CLARABEL settings on the upgraded stack before launch; do not vary them by
fixture or solver outcome. These are explicit solve options, not defaults
implied by numerical preparation.
Do not use a published solution, relax an endpoint, or retune a failed arm.

Recover voltage magnitudes and angles with the existing forest routine; copy
the donor device primals (including battery P/Q and all energy boundaries,
nondispatchable P/Q and any load-shed fractions). Recompute AC nodal and
branch-flow auxiliaries from those voltages and the actual admittances.
Verify units, bus/device/time order, initial and terminal indexing, and the
actual IPOPT starting vector after numerical preparation, including fixed and
transformed coordinates. Transfer no duals or solver cache. At 6047 only the
guess changes: realized initial state, forecast and hard target stay fixed.
Never use the accepted AC outcome to construct a start.

**Match the AC problems; verify the starts separately.** Require the same AC
inputs, objective and constraints, prepared coordinate layout and bounds,
effective IPOPT options, and acceptance criteria across arms. Compare those
facts without including the starting vector (`x0`) in the cross-arm check.
Instead, verify each actual IPOPT start against its own source: the fixture's
ordinary initializer (the retained causal start at 6047), or the recovered
SOCP donor mapped to AC coordinates. Keep the step 5 builder comparator
unchanged: both its start hash and its shared-coordinate digest depend on
`x0`. Apply its cost and ENS margins only after the new pair check and both
individual AC audits pass.

**Donor eligibility.** Try any complete, finite primal in the public result
units from a finalized donor worker, if forest recovery returns a candidate
that can be mapped and verified at the IPOPT handoff. Record donor status,
SOCP audit residuals, and recovered AC residuals separately. A loose
relaxation, a failed SOCP audit, or an
AC-infeasible recovered point does not disqualify a usable seed, including
on forced shedding. The final AC acceptance checks are unchanged. If only
an internal scaled iterate is available, or the public primal is missing,
incomplete, nonfinite, unrecoverable, or unmappable, report **no usable seed**.
Charge the donor effort and mark seeded AC **not run**; do not substitute the
ordinary start.

**Work and controls.** Use one serial worker at a time, one numerical thread,
and fresh processes. Run one fresh ordinary AC control, one donor, and at
most one seeded AC solve per fixture, for **up to 24 new solves** (eight
ordinary AC, eight SOCP, and at most eight seeded AC). Run the ordinary
control even when no seed is usable. Both AC arms use the same timing
boundaries and first-solve process policy, with no benchmark warmup. Use
step 5 to identify the inputs and ordinary start recipes; keep its results
as historical context, not as timing controls or donor solutions.

Reuse the existing audited serial supervisor, 3,600 s / 16 GiB whole-worker
limits and stop/resume path. Keep the donor and each AC outcome independently
on disk; resume from a completed donor without recomputing it. Without
solving, rehearse the prepared multistep start mapping, a usable donor that
fails its SOCP audit, and a donor with no usable primal.
In the same solver-free rehearsal, admit a pair that differs only in its
verified starts; reject a changed bound, a changed IPOPT option, and a seeded
arm that receives the ordinary start instead of its distinct donor start.
Retain rejections, resource stops and spent time. No automatic numerical
retry, fallback solve, second stack or annual rollout in this first pass.

**Readout and decision rule.** Lead with a row per fixture: did each AC arm
pass the *same* native, physical and cost-accounting checks, and how much
wall time did it take to produce that result? For each arm, time AC build,
its own start assignment, solve and extraction. The seeded arm also pays for
SOCP build, solve, extraction, the **entire voltage-recovery call**, and any
additional check required to admit the seed to IPOPT. Recovery already audits
both the relaxed solution and the recovered AC point; count that work once.
At 6047, build the same hard-target AC problem for both arms, then pack and
install only the selected start. The ordinary arm pays for its causal start;
the seeded arm must not install that start and then overwrite it. Keep
imports, benchmark instrumentation and independent reporting-only checks
outside both clocks; report their costs separately where measured. Retain native
solver time, IPOPT iterations when available, and peak RSS. A timeout is not
a time-to-solution.

Report objective including shedding, independently reconstructed operating
cost, ENS and curtailment where applicable, and battery energy differences.
Use step 4's cost/ENS margins and timing-regression flag against the **ordinary
start**. Show the direction and magnitude of changes: a faster but materially
more expensive local solution is not a like-for-like speedup; a cheaper one
is a substantive result, not just a timing result. Report easy-case overhead
and changes on the slowest cases, not just an average. One pair per fixture
can identify counterexamples, not establish universal benefit or a runtime
distribution.

Whether the net time savings justify a **cold-start-only** default is an
owner judgment from the seven per-fixture results: weigh acceptance, operating
quality, added time on easy cases and time saved on difficult ones. Neither
a majority vote nor a pooled speedup decides it. The six Tracy scenarios
span four distinct 24-hour windows: large deficit, deficit depletion and
forced shedding all use `[1165,1189)`. Report all three as variants of that
window, not as independent observations of how often initialization helps.
If gains are confined to difficult cases, consider an opt-in
or conditional policy instead. In either design an explicit or causal start
takes precedence, and an unusable donor would fall back to the existing
initializer; that fallback is a future policy, not a success in this study.
Hour 6047 informs the separate causal-start question. Implementation, numerical
execution and any production default change require separate approval.
