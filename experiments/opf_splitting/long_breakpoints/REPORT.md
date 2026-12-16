# When does a battery price breakpoint need to be released?

**The finite-step search sometimes needs to undo an earlier split.**
All 403 insertions on the two synthetic profile families, from 6 to 168
hours, survived. A four-hour counterexample broke the rule. Reflection
around half capacity and extension to a day reproduced the same failure.
Releasing the invalid split recovered a certified solution in each case.

There is a useful distinction here. For this ideal battery, choosing
the exact largest energy violation of either sign guarantees contact.
Testing a finite price change is a way to *estimate* that choice. It can
rank two violations in the wrong order.

## What ran

Same priced ideal battery as the [short study](../breakpoint_recovery/REPORT.md):
one-hour steps, 10 MVA, 8 MWh capacity, 4 MWh at both endpoints,
cycling cost 0.01 per MWh, nonzero reactive prices. The [inputs](cases.py)
are synthetic. Each family uses nested prefixes, with the terminal
constraint applied at the end of the current horizon. No intermediate
reset or supplied inventory prices. These are device results, not
whole-network AC certificates.

| Hours | Daily: splits | Irregular: splits | Daily recovery (s) | Irregular recovery (s) |
|---:|---:|---:|---:|---:|
| 6 | 3 | 4 | 0.073 | 0.084 |
| 12 | 8 | 10 | 0.184 | 0.212 |
| 24 | 17 | 19 | 0.466 | 0.500 |
| 48 | 35 | 39 | 1.282 | 1.329 |
| 168 | 126 | 142 | 11.305 | 10.017 |

The two weeks had 49 upper and 77 lower splits, and 72 upper and
70 lower, respectively. The flat 24-hour control had none. Timings
cover recovery on the assembled original graph through restoration of
the complete dual. They exclude CVXPY assembly, shuffled controls,
physical feasibility checks and archiving. Two profiles do not
establish scaling or the frequency of releases in practice.

Across 17 tests (11 ordinary/control and 6 stress arms), the largest
absolute primal–dual gap was below \(1.23\times10^{-27}\) objective
units. All 11 shuffled-layout checks agreed after mapping back.
The first invalid refit marks where the previous no-release procedure
would have stopped; the two procedures share all calculations before
that decision. No-release would finish 14/17. The three failures are
variants of **one engineered mechanism**.

## What went wrong

Let \(h=2^{-40}\) be the previous probe size and \(a=0.01\).
The four-hour stress example uses
\[
p=(-a-3/\sqrt7,\ a+0.3/\sqrt{100-0.3^2},\
   -a+0.8h,\ a+0.55h),\qquad
q=(1,1,0.01h,0.53h).
\]
These inputs are fixed even when the trial step changes. Two hours
are very close to the cycling-cost kink with small reactive prices.
At the common price, the energy path ignoring interior boxes
reaches about 11.5 MWh at hour 1 and 11.2 at hour 3. Both exceed 8.
The larger trial step crosses a kink and favors the smaller violation.

| Step | Actions on the four-hour upper example | Final energy path (MWh) |
|---|---|---|
| \(h\) | Add 3, add 1, release 3 | 4 → 8 → 7.7 → 7.7 → 4 |
| \(h/16\) | Add 1 | 4 → 8 → 7.7 → 7.7 → 4 |

After the second insertion the implied upper multiplier at hour 3
was \(-0.48161h\). Negative is inadmissible, however small. Merging the
two spans there and refitting the price gives the same **complete
witness** as the smaller-step run. Reversing real prices produces the
empty-side version (energy 0.3 instead of 7.7). Padding the original
case with 20 hours of zero real price also preserves the effect.

A release here is necessary to attain the optimum, not just to pick
a convenient representative of nonunique multipliers. In all three
cases the verified objective gap gives a lower bound of 0.2999997 MWh
on the distance of the optimal hour-3 energy from either limit.
For a feasible path with gap \(\epsilon\), the stage curvature
\(|q_t|/S\) and weighted Cauchy–Schwarz give
\[
 |E_j-E_j^\star|^2\le 2\epsilon
 \min\left\{\sum_{t<j} S/|q_t|,\ \sum_{t\ge j} S/|q_t|\right\}.
\]
Both endpoints are fixed. A separate [rational test](test_stress_math.py)
brackets the exact four-hour prices and both probe choices without
any conic graph or numerical optimizer. The mistake persists without
rounding. Reducing the step cured this example only.

## Why the exact maximum persists

Eliminate reactive power. With discharge \(P_t=E_t-E_{t+1}\), each
period has convex cost
\[
 f_t(P_t)=a|P_t|-p_tP_t-|q_t|\sqrt{S^2-P_t^2},\quad |P_t|\le S .
\]
Nonzero \(q_t\) makes this strictly convex. Consider any span with
fixed, feasible endpoints. Ignore its internal energy bounds and write
\(E^0,P^0\) for the optimum. Its powers have a common supporting slope
\(-\gamma\). For a feasible constrained path put \(x=E-E^0\). Then
\(P_t=P^0_t+x_t-x_{t+1}\), and both endpoint corrections vanish.
Subtract the common supporting affine functions from the stage costs.
The linear differences telescope. Each remaining cost, as a function
of the adjacent difference in \(x\), is convex and minimized at zero.

Clip all \(x_t\) to the same interval
\[
 [m,M]=[\min(0,\min_t(K-E^0_t)),\ \max(0,\max_t(-E^0_t))].
\]
Every allowed correction interval \([-E^0_t,K-E^0_t]\) intersects
this interval, so clipping preserves feasibility. Each adjacent
difference contracts toward zero without changing sign. This also
keeps power in its domain and cannot increase cost. By uniqueness,
the optimal correction is already clipped. At the worst overfill it
must equal \(m<0\), forcing \(E_t=K\); at the worst underfill it must
equal \(M>0\), forcing \(E_t=0\). Either choice splits the problem
into independent spans where the argument repeats. Ties imply
contact but need not imply a nonzero multiplier.

The [post-run diagnostic](evidence/replay.py) tests that premise
without trusting the search price to be exact. On a span from
\(i\) to \(j\), every disk's real response decreases weakly with
inventory price. Therefore, at *any* proposed price, forward energy
\(E_i-\sum_{t=i}^{k-1} P_t\) and backward energy
\(E_j+\sum_{t=k}^{j-1} P_t\) bracket the exact relaxed \(E^0_k\):
the former is nondecreasing and the latter nonincreasing in price,
and they agree at a clearing price. Outward rounding gives rigorous
intervals. All 403 ordinary insertions were strictly greatest on
their selected side within their own span. Only the three released
choices failed this test. The second choice in each stress case is
evaluated conditional on the then-active set.

**Recommendation:** use the energy enclosure to admit splits directly
when one violation is unambiguously maximal, and refine ambiguous
cases. Keep a sign check on refit. The enclosure is currently an
independent diagnostic, not a search input. This argument assumes
ideal storage, fixed endpoints and separable stage costs. It does
not establish persistence for lossy batteries, coupled devices or
nonconvex network constraints.

## Implementation and reproduction

The [graph reader](chain.py) recognizes a path and local square cones
by signed incidence. The [search](search.py) uses the same Fibonacci
price search, dyadic local scores and earlier-boundary tie break.
It reuses unchanged span results and ranks all signed probes via
prefix sums. A refit with a nonpositive signed multiplier removes
the worst one before considering another insertion. Invalid refits
never provide certified bounds. Final multipliers come from the
generic canonical recovery. [Verification](physical.py) checks the
original graph and a feasible battery path with rational arithmetic,
including the terminal equality, cone inequalities, exact stationarity,
intermediate energy boxes and physical objective bounds.

Use this checkout with the local splitting lab. The batch uses
generated inputs; replay uses the [included evidence](evidence/witnesses.json.gz).
Only the short regression additionally needs the previous local labs
and their reference books. See [notes](LAB_NOTES.md) for identities.

```sh
uv sync --locked --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.long_breakpoints.evidence.replay
uv run --no-sync --extra dev python -B -m pytest -q experiments/opf_splitting/long_breakpoints
```

Recompute with a fresh batch number:

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.long_breakpoints.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.long_breakpoints.run verify 2
```

Stop with Ctrl-C. Use `resume 2` instead of `run 2` to recheck and
reuse published receipts under the same configuration. Only the
unfinished case needs to be repeated. Progress prints per case;
inspect `experiments/opf_splitting/results/long_breakpoints_002/` for
the immutable records. An unverified outcome is reported separately;
an unexpected audit error halts the run. `verify` does not rerun the
search. The portable book was exported once using
`evidence.replay --export-batch 1`.
