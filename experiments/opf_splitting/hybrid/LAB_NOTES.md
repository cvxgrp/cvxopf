# Anderson handoff on three-hour Case9

## 2026-12-11 — pre-run design, hybrid_001

Question: can we keep Anderson's quick base-case convergence and improve on
Broyden's 589 charged stress calls? Is clearing Anderson's memory alone enough?
This is an exploratory comparison on the two cases that suggested the policy,
not independent validation. Use the original [screen](../LAB_NOTES.md)
fixtures, SOCP start, inner solver settings, projection and audit unmodified.
Run all five arms separately, serially on each case, with fresh starts:

1. Safeguarded Anderson (depth 40).
2. Safeguarded inverse Broyden (up to 40 corrections).
3. Anderson → Anderson once, patience 40.
4. Anderson → Broyden once, patience 40.
5. Anderson → Broyden once, patience 80.

A stall means exactly that many charged calls since the last strict decrease
in the all-time minimum Frobenius gap. Count rejected and inaccurate trials.
Check success first. On a stall, restore the best evaluated **input Z**,
not the dispatch, projection or latest iterate. Clear acceleration history
and re-evaluate Z on the same cached proximal problem, charging the call.
Both second phases begin with a plain relaxed step (1.6); Broyden initializes
its inverse with −1.6 I. No second switch, new seed, or resetting the best
candidate. Each arm has one seed solve and **1,000 total** proximal calls.
Require gap < 1e-7, exact projected-product recovery and complete passing AC
audit with unchanged dispatch. No IPOPT polishing. Count calls to first joint
pass; report physical checks separately, plus descriptive elapsed time
including initialization, excluding imports and writing results.

Based on the previous traces we expect no base switch, and stress switches
after 166 and 392, from calls 126 and 312. These are predictions, not
hard-coded decisions. Check prefix agreement against fresh controls and
validate the actual state transfers. Compare the two 40-call interventions
to isolate the update rule. There is no matched 80-call restart control.

### Running and checking

From the CVXOPF root (az-study, 597057cf939d7d01817485b625985f92f171f1e6,
local experiment sources recorded separately), with the project dependencies:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --extra dev python -m pytest -q experiments/opf_splitting/hybrid
uv run --extra dev python -m experiments.opf_splitting.hybrid.run hybrid_001
uv run --extra dev python -m experiments.opf_splitting.hybrid.report hybrid_001
```

Each arm takes seconds. The runner prints progress and retains raw evidence
under `experiments/opf_splitting/results/hybrid_001/`. Ctrl-C stops the serial
process. Append `--resume` to the run command to skip finished arms and run
only unstarted arms under the same setup. No automatic retry of an interrupted
or failed arm; review those separately. No mid-iteration checkpoints. Use a
new name for an independent repeat. Reporting does not solve.

## 2026-12-11 — results, hybrid_001

All ten arms finished: 5,364 charged proximal calls plus ten seed solves.
Seven joint passes and three budget stops. Both controls reproduced their
original gap, cost and status traces. All three Anderson-first variants
matched the uninterrupted Anderson inputs and results through the end of
their first phase. On base there was **no switch**: each finished on call 142.

| Method | Base calls / seconds | Stress calls / seconds | Stress best gap | Stress outcome |
|---|---:|---:|---:|---|
| Anderson | 142 / 0.90 | 1,000 / 4.75 | 1.461e-7 | Budget |
| Broyden | 528 / 2.29 | 589 / 2.68 | 7.877e-8 | Pass |
| Restart Anderson, 40 | 142 / 0.80 | 1,000 / 4.68 | 2.106e-7 | Budget |
| Anderson → Broyden, 40 | 142 / 0.82 | 679 / 3.27 | 9.776e-8 | Pass |
| Anderson → Broyden, 80 | 142 / 0.80 | 1,000 / 4.81 | 1.363e-7 | Budget |

The 40-call hybrid saved 386 calls on base and spent 90 more on stress
than standalone Broyden. Counting each case once gives **821 vs 1,117**
calls (26.5% fewer), 4.10 vs 4.97 wall seconds. This is an illustrative
two-case mix, not an expected speedup. On stress, the hybrid needed 513
post-switch calls instead of Broyden's 589 from initialization, but the
166-call Anderson phase cost more than it saved. Its selected dispatch cost
460,478.600961, with 44.222534 MWh unserved and maximum P/Q imbalances
2.56e-5 MW / 3.03e-5 MVAr. The two joint passes differed in cost by
less than 0.001; there is no evidence of a material economic advantage.

### Handoffs and limitations

- Both 40-call arms restored call 126 after call 166. Re-evaluation on 167
  reproduced gap 2.343e-6. Both tried the same plain step on 168 (9.706e-6).
  The Anderson safeguard rejected it and repeated that input on 169.
  Broyden had empty memory, retained the step and used the secant. Restart
  alone did not get a joint pass. This compares the **safeguarded policies**,
  not just the two extrapolation formulas.
- The 80-call arm restored call 312 after 392. Re-evaluation on 393
  reproduced gap 2.619e-7. A closer starting point did not yield a joint
  pass within the remaining 608 calls. Uninterrupted Anderson subsequently
  improved at call 405, so the stall rule can interrupt productive work.
- Each stress run had at least one passing AC audit. Restart40 and hybrid80
  first recorded passes at 227 and 312, respectively, yet their minimum-gap
  candidates (784 and 841) missed only reactive balance: 1.200e-4 and
  1.334e-4 MVAr against 1e-4. The original harness keeps complete pairs at
  the best gap, not all AC passes. Earlier audit flags cannot be independently
  rechecked from the scalar trace. A future comparison should retain the best
  physically feasible candidate separately, without changing this stop rule.

The [compact evidence](hybrid_001.csv) includes selected and final gaps,
physical checks, ENS, cost, phases, timings and inaccurate-solve counts.
The non-solving report replayed trigger timing, verified full Z hashes
against the selected calls and next inputs, checked identical first plain
steps for the 40-call arms, and reconstructed the ten selected pairs and
their engineering-unit costs. The comparison used the 40/80 settings
suggested by the original traces. The 40-call policy merits a test on
unseen conditions before treating it as a default.
