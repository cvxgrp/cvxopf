# Does hybrid40 transfer beyond the two original Case9 problems?

## 2026-12-11 — networks_001, before running

Compare standalone inverse Broyden with the one-switch Anderson → Broyden
policy, unchanged from [hybrid_001](../hybrid/LAB_NOTES.md). New synthetic
three-hour profiles on the project's MATPOWER cases; no measured time series
or claim of representative operating frequencies. No tuning, IPOPT solves,
or AC repair. Worktree az-study at 597057cf939d7d01817485b625985f92f171f1e6;
the local experiment sources are uncommitted and separately hashed.

| Network | Cycles | Battery bus | Renewable buses (25, 15 MVA) |
|---|---:|---:|---|
| Case9 | 1 | 9 | 5, 7 |
| Case9 with line 5–6 removed | 0 | 9 | 5, 7 |
| Case14 | 7 | 4 | 9, 14 |
| Case30 | 12 | 8 | 7, 21 |

Use native generator boxes and polynomials, including on Case9 (no previous
fixed/near-fixed test bounds). Keep native branch limits, taps, shunts and
voltage limits; no generator voltage setpoint equality. Case14 ratings
are 9,900 MVA. Removing 5–6 makes a connected tree but also removes the
line's admittance and charging; it does not isolate cycle consistency alone.
Only the Case9 pair differs by just that line. Device sizes and objective
scaling are fixed, so comparisons across networks conflate several effects.

| Profile | Demand P and signed Q multipliers | Fraction of renewable rating available |
|---|---|---|
| ramp | 0.75, 1, 1.25 | 1, 0.5, 0 |
| valley | 1.15, 0.70, 1.15 | 0.25, 1, 0.25 |

Equal horizon demand and available renewable energy within a network;
the time distribution changes. Each positive demand can shed up to 100%
at 10,000 per MWh, with proportional reactive relief. Preserve signed Q
(including bus 4 on Case14). Keep the original ideal 10 MVA, 40 MWh
battery, initial 20 MWh, final equality 18 MWh, cycling charge 0.01/MWh.
Renewable curtailment and reactive power have no direct cost.

### Decisions and evidence

Eight paired problems; execute serially with one numerical thread. Alternate
which method goes first. Independently construct the same SOCP start per
arm; check hashes within each pair. Charge the seed separately, then up to
1,000 proximal solves including rejected proposals and the re-evaluation
of the best Z after 40 calls without a strictly smaller gap. The proximal
map, 1.6 relaxation, depth 40, unit penalty, 10,000 cost divisor, CLARABEL
options, rank-one projection and safeguards are unchanged. The original
absolute full-stack Frobenius threshold is deliberately **not** rescaled
with network size. Report relative gap only as a descriptive diagnostic.

Require gap < 1e-7 AND exact projected-product recovery AND a complete
passing unchanged-dispatch AC audit. Audit each new best and every gap
below threshold. Retain the smallest-gap physically passing pair among
those audited separately from the selected pair; neither an AC pass
alone nor an already feasible seed short-circuits the experiment. An
unaudited iterate has unknown physical status. Recheck saved pairs in
engineering units, including objective and ENS. Compare pass counts first,
then calls and elapsed time on jointly successful pairs. Report all budget
stops, inner solver problems and any missing data. A failed arm is not a
proof of infeasibility. Cost differences are descriptive, not optimality
gaps. Timing includes initialization, acceleration and selective audit
but excludes imports and publishing the record.

### Reproduction

From the CVXOPF root, project environment and experiment files only:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --extra dev python -m pytest -q experiments/opf_splitting/networks
uv run --extra dev python -m experiments.opf_splitting.networks.run networks_001
uv run --extra dev python -m experiments.opf_splitting.networks.report networks_001
```

One short in-process arm at a time. Inspect terminal updates and local
`../results/networks_001/`. Use a new run name for a repeat. Ctrl-C stops
the process. Append `--resume` to reuse completed arms and run unstarted
arms with the same setup. No mid-arm restart; a leftover .started marker
requires review. Preserve solver failures and proceed to the next independent
arm without a retry. Unexpected software errors stop the screen. Report-only
reconstruction does not run an optimizer.

### Operator note after 9/16 arms, before the seven remaining arms

Two CLARABEL failures were retained on Case9 valley. On Case14 ramp,
standalone Broyden stopped at the existing pre-solve input guard after 342
recorded calls. The rejected input was not archived. The method always
supplies unit penalty, so the likely issue is loss of Hermitian symmetry,
but the size and source of the error are unknown. Do not correct the input,
weaken the check, or rerun this arm. Treat this specific guard as a terminal
numerical failure for the affected arm and continue **only unstarted arms**
with exactly the same evaluator. No change to scientific settings. A
different software error still halts the run.

For this state use
`uv run --extra dev python -m experiments.opf_splitting.networks.remaining networks_001`
with the same thread settings. The supplement checks the original setup,
preserves all existing files, records its own identity, and admits no
retries. If an accelerator exits by exception, infer the switch call from
the retained accelerator labels and check the replay input hash; call this
partial handoff evidence because the full matrix is only returned on normal
completion. The failed attempt is included in calls when the solver was
invoked. A guard rejection before a solve adds no proximal call.

### 2026-12-11 — results, networks_001

All 16 arms accounted for: five joint passes, six budget stops, two inner
solver errors and three rejected proximal inputs. The continuation checked
the original nine records and ran only the seven unstarted arms. There
were no retries. The report reproduced the matched input and seed hashes,
switch points, selected gaps, AC audits, costs and energy not served (ENS)
from disk. Neither method began with a passing AC seed. See the
[per-arm table](networks_001.csv) for all timings, residuals and errors.

Cells give outcome at charged call count and best absolute gap. Switch =
last Anderson call; a dash means no switch.

| Problem | Standalone Broyden | Hybrid40 | Switch |
|---|---|---|---:|
| Case9 ramp | pass 509 / 9.80e-8 | pass 105 / 9.99e-8 | — |
| Case9 valley | solver 404 / 5.21e-6 | solver 646 / 8.69e-7 | 216 |
| Tree9 ramp | pass 65 / 8.11e-8 | pass 55 / 9.73e-8 | — |
| Tree9 valley | budget 1000 / 3.49e-7 | pass 164 / 9.69e-8 | 141 |
| Case14 ramp | guard 342 / 1.75e-5 | guard 753 / 8.60e-6 | 259 |
| Case14 valley | budget 1000 / 2.44e-5 | guard 815 / 1.60e-5 | 189 |
| Case30 ramp | budget 1000 / 2.96e-4 | budget 1000 / 9.54e-6 | — |
| Case30 valley | budget 1000 / 1.69e-4 | budget 1000 / 1.67e-5 | 491 |

Hybrid40 passed 3/8 vs 2/8. On the two shared passes, it used 160 vs
574 calls and 0.98 vs 2.67 s including initialization. **Both wins came
entirely from Anderson.** Of five switches, only Tree9 valley reached
consensus. Its first audited AC pass was call 66. After 40 calls without
improvement, the algorithm replayed call 101 (gap 1.24e-7) and passed
after 23 Broyden calls including that replay. There is no standalone
Anderson control here to show the switch was necessary.

Both policies found an audited AC-feasible dispatch on the same three
problems. On Tree9 valley standalone Broyden passed the physical audit at
823 (gap 4.04e-7); its smaller-gap result at 992 missed reactive balance
(1.049e-4 MVAr vs 1e-4). A minimum-gap record can lose physical feasibility.
Unaudited candidates remain unknown.

Removing line 5–6 helped on both profiles, but changed the network physics
as well as the cycle count. On Case14 neither switch beat the replayed
point. On Case30 the hybrid's best gaps were 31.0× and 10.1× smaller
than standalone Broyden's, still 95× and 167× the threshold. The ramp
kept improving often enough to avoid a switch. The valley gap improved
only 0.29% after the switch. Neither profile passed the AC audit.

Both Case9 valley runs ended in a CLARABEL error; 299/403 and 457/645
preceding returns were optimal_inaccurate. All three Case14 guard stops
occurred in Broyden. The guard checks penalty, shape and Hermitian symmetry
(absolute tolerance 1e-12); without the rejected matrix we cannot distinguish
roundoff from a nonfinite or otherwise invalid target. First diagnostic:
retain that target, check finiteness and measure max |Z − Zᴴ| before
considering any symmetrization. No change to this screen's acceptance rule.

### 2026-12-11 — separate direct AC check requested after the screen

Does the ordinary IPOPT path work on these same eight examples? **Yes, 8/8.**
This was a one-shot diagnostic after the comparison, not part of its
algorithm, initialization or acceptance criterion. No tuning or retries.
Use the same numerical preparation as the fixtures (normalized device
limits and exact fixed boxes); solver options are the library defaults.

Reproduction from the repo root with the same one-thread environment:
for each name in `networks.cases.CASES`, take `kw = fixture(name)`, check
`tests.socp_matched.digest(kw)` against `networks_001/setup.json` inputs,
then use the existing matched-pair test helpers:

```python
from cvxopf import extract_results
from tests.socp_matched import build_pair, check_containment

assert kw.pop("formulation") == "socp"
spec = dict(case=kw.pop("case"), kwargs=kw)
ac, socp, _ = build_pair(spec)
ac.solve()
result = extract_results(ac)
checks = check_containment(spec, ac, socp, result)
```

Every AC solve returned `optimal` via IPOPT, reached 18 MWh terminal
energy, and passed direct nodal and branch checks, product recovery,
unchanged-device AC feasibility and component accounting. The companion
SOCP model is for auditing only. Maximum absolute cost reconstruction
error 3.64e-12. The table retains the diagnostic observations; no raw
IPOPT trajectories saved. Times are single wall observations for
`ac.solve()` only, not end-to-end comparisons with splitting.

| Case | ms | Objective | max P (MW) | max Q (MVAr) | ENS (MWh) |
|---|---:|---:|---:|---:|---:|
| case9 ramp | 52.3 | 14977.4777548 | 1.72e-10 | 1.49e-9 | 1.83e-10 |
| case9 valley | 27.3 | 14989.0376794 | 1.26e-9 | 4.52e-9 | 1.53e-10 |
| tree9 ramp | 28.1 | 15206.3318972 | 1.00e-8 | 2.36e-8 | 1.41e-10 |
| tree9 valley | 24.2 | 15212.2796101 | 2.25e-7 | 8.03e-7 | 2.14e-9 |
| case14 ramp | 55.1 | 21937.0250759 | 1.28e-8 | 1.65e-7 | 4.43e-9 |
| case14 valley | 73.0 | 22005.0640277 | 6.66e-8 | 1.14e-6 | 3.59e-10 |
| case30 ramp | 107.4 | 1520.7348096 | 8.30e-8 | 4.83e-7 | 2.25e-10 |
| case30 valley | 97.4 | 1509.7893986 | 1.14e-7 | 2.47e-6 | 2.38e-10 |

The five cases missed by both splitting policies have feasible AC
witnesses. The three passing hybrid objectives agreed with IPOPT to
within 0.000067 cost units. Agreement does not establish global optimality;
close costs on failed splitting arms do not confer feasibility.
