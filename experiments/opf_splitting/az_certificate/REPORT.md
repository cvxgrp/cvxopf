# How close are the Arizona dispatches to the global minimum?

Study date: 2026-12-12. Existing [day](../../gridsfm_arizona/DAY_RESULTS.md)
and [week](../../gridsfm_arizona/WEEK_RESULTS.md) IPOPT runs, July 15 and
July 15–21, 2024. All processing here is after the fact. No new OPF solve,
no dependence on IPOPT's local optimality claim, and no splitting warm start.

**All ten problems admit two-sided global objective bounds.** The largest
width using the best verified prices is under five cents. The 730-bus
weekly certificates cover the joint problem, not seven daily problems.
Across 1,248 hourly witnesses, the maximum change from the archived
solution is below 0.000001 MW per real power setpoint, 0.000044 MVAr
per reactive setpoint and 3.7e-8 pu per rectangular voltage coordinate.

| Model | Global lower ($) | Feasible upper ($) | Width at most ($) |
|---|---:|---:|---:|
| Day, batteries as generators | 2,639,116.781145 | 2,639,116.823930 | 0.042784 |
| Day, short | 2,948,535.305089 | 2,948,535.329715 | 0.024625 |
| Day, long | 2,948,535.304140 | 2,948,535.329716 | 0.025575 |
| Week 001, short | 22,031,339.589303 | 22,031,339.596845 | 0.007542 |
| Week 001, long | 22,031,006.527781 | 22,031,006.535352 | 0.007570 |
| Week 002, revised short | 22,031,410.156964 | 22,031,410.168370 | 0.011406 |
| Week 002, revised long | 22,031,304.573477 | 22,031,304.578919 | 0.005442 |
| Week 003, ideal throughput | 21,799,059.821202 | 21,799,059.865835 | 0.044633 |
| Week 004, lossy throughput, fixed | 21,865,161.039488 | 21,865,161.041259 | 0.001770 |
| Week 005, lossy throughput, cyclic | 21,862,430.672018 | 21,862,430.673464 | 0.001445 |

Lower endpoints round down, upper endpoints and widths round up from
exact fractions separately. The last three rows use the additional
price check described below. The [first-pass table](bounds.csv) keeps
the original proposals.

## What the bounds mean

For the specified deterministic AC model, let $p^\star$ be the global
minimum in dollars. Our witnesses give $L\le p^\star\le U$; there is
a feasible point near the saved solution with cost at most $U$.
The relative width is $10^6(U-L)/L$ ppm, using the positive lower
bound. No claim of exact equality or uniqueness. A different nearly optimal
dispatch, or a materially different battery schedule, is possible.
Prices are inferred Lagrange multipliers, not verified marginal prices.

The model here uses GridSFM generator polynomials on per-unit output,
engineering demand profiles, solar caps, source limits, six modeled reactors,
and CVXOPF's prepared Ybus and branch terminal admittances. Binary64 input
coefficients are treated as exact numbers. This addresses the continuous
physical equations under those conventions, not every floating-point
conversion in a canonicalized graph, an exact-decimal reconstruction,
forecast error, or accuracy of the grid data. These are not actual Arizona
market savings.

### What the differences resolve

Subtract intervals as $[L_A-U_B,U_A-L_B]$. Unlike comparing two local
costs, these intervals cover the differences **between global minima**.

| Within-model comparison | Difference ($) |
|---|---:|
| Larger energy capacity, day | 0 to 0.025574 |
| Larger energy capacity, week 001 (#51, #60, #75) | 333.053951 to 333.069063 |
| Larger energy capacity, week 002 (#75 only) | 105.578045 to 105.594893 |
| Extra cost including losses, week 004 minus 003 | 66,101.173653 to 66,101.220056 |
| Savings with a free cyclic endpoint, week 004 minus 005 | 2,730.366025 to 2,730.369240 |

For ideal fixed endpoints, a short-fleet path embeds in the larger
fleet by translating each inventory by half of its capacity increment,
with identical injections. Hence the day's interval lower endpoint
can be raised from −0.024626 to zero. The weekly value is positive
despite being tiny relative to total costs. Do not subtract the
discharge-bid and throughput objectives as a pure dispatch benefit:
they assign different prices to the same physical schedule.

## Method

1. [Admit](inputs.py) only normally completed, audited trajectories with
   matching point, request, solver and start digests. Check the chronological
   profiles, ordered device IDs, reactor settings, fleet and model
   variants against the historical requests. The first day case allows
   batteries to generate without replacing energy; the later storage
   cases do not. They are not interchangeable controls.
2. [Estimate prices](prices.py) from rectangular power-flow stationarity,
   using ordinary interior active marginal bids, zero interior reactive
   marginal costs and near-binding voltage faces. The candidate active
   set, price fit, sparse LU and all LP solver decisions need not be right:
   the lower witness is checked for the returned numbers themselves.
3. For each hour, price the balance in the orientation network plus load
   minus generation. The voltage term is
   $V^H H_0 V$, $H_0=100\,\mathrm{Herm}(\mathrm{diag}(p+iq)Y)$, with
   active and reactive prices per MW and MVAr. The [sparse Gram
   check](VOLTAGE.md) proves $H_0+\mathrm{diag}(d)\succeq 0$ after
   outward diagonal repair. Subtract the support of $d$ over the squared
   voltage bounds. Terminal-flow, angle and interface multipliers are
   zero; dropping these constraints here weakens but cannot invalidate
   the lower bound. They are enforced in the upper proof.
4. [Sum](support.py) the demand terms, exact infima of each adjusted
   quadratic over the active box, and support of every reactive box,
   including storage. For energy-coupled batteries, use the horizon-wide
   calculation below instead of the ordinary active term.
5. [Verify feasibility](UPPER.md) for one exact storage schedule. Clip
   the archived inventories to their boxes, contract about half-full by
   a factor of $1-10^{-9}$, impose the correct endpoints and solve the
   recurrence for each net power. Check ratings and price the resulting
   non-overlapping schedule. For each hour construct a nearby rectangular
   power-flow solution using free balancing controls; an integer/rational
   contraction check proves existence inside a box. Enclose generator
   costs on that box and check all limits, including both branch ends,
   raw angle differences, and the signed interface. Joining the witnesses
   is valid because the fixed inventories carry all intertemporal coupling.

### Storage support

For each individual device, $C,D$ denote nonnegative charge and discharge
in MW, net export $D-C\in[-P,P]$, inventory $E\in[0,K]$ in MWh. For
one-hour intervals add to the Lagrangian

$$
\sum_{t=0}^{T-1}\gamma_t
(E_{t+1}-\rho E_t+\beta D_t-\alpha C_t).
$$

Ideal: $(\rho,\alpha,\beta)=(1,1,1)$. Lossy: the stored binary64
coefficients for $0.98^{1/730}$, $0.95$, $1/0.95$ respectively.
With $\gamma\ge0$ the adjusted cost cannot decrease when both gross
powers increase at fixed net export: the extra coefficient is
$(\beta-\alpha)\gamma$ plus nonnegative bid/throughput increments.
Thus exact minimization needs only the two single-direction segments
even where the original model permits overlap. On those segments add
$(p-\alpha\gamma)C+(\beta\gamma-p)D$ to the original battery cost:
a discharge bid on $D/100$, or $0.01(C+D)$ in the throughput studies.
A small per-device tangent LP proposes $\gamma$; its objective is never
used as a bound.

Inventory contributes
$K\sum_{t=1}^{T-1}\min(0,\gamma_{t-1}-\rho\gamma_t)$ plus either
$(K/2)(\gamma_{T-1}-\rho\gamma_0)$ for fixed half-full endpoints, or
$K\min(0,\gamma_{T-1}-\rho\gamma_0)$ when the common endpoint is free.
There is no midnight reset inside the week. This term is essential:
168 independently certified one-hour myopic minima would not establish
near-optimality of the coupled dispatch.

## Reproduction

Use this checkout with the original Arizona archives and prepared source
inputs retained. From the repository root, run one trajectory at a time.
For example, to reproduce the short day in a fresh batch:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --offline --no-sync --extra dev --cache-dir experiments/opf_splitting/results/uv-cache python -B -m experiments.opf_splitting.az_certificate.run replay day001 short
```

Batch `001` was executed in order day001 short, long, generator, then
week001 short and long, week002 short and long, and week003, week004,
week005 short. Replace the three final arguments accordingly. Each run
writes its own `experiments/opf_splitting/results/az_<batch>_<study>_<arm>/`.
The setup binds archived requests/points, inputs and analysis environment
separately. A start marker is not a result. On interruption, rerun the same
command with `--resume` to skip completed hourly receipts under the matching
setup. A recorded but inconclusive upper proof does not authorize a gap.
Do not launch two writers for one directory.

With existing complete receipts, append `--verify` to replay one case:
check every saved Gram factor and support directly and recompute the upper
proof from the retained point, without storing a dense inverse per hour.
To check the lower witnesses for the whole batch and recompute the table
from those plus the saved upper receipts:

```sh
uv run --offline --no-sync --extra dev --cache-dir experiments/opf_splitting/results/uv-cache python -B -m experiments.opf_splitting.az_certificate.overview --batch 001 --verify-lower
```

The [compact index](bounds.csv) records bounds and SHA-256 identities.
It is not itself a standalone proof: the raw hour files, prices, factors,
rational values, and source dispatches are retained locally, not committed.
The original index was created with `--write-csv`, which requires lower
replay and refuses to overwrite the file.

### Optional post-hoc price improvement

[Diagnostic slack](slack.py) at the saved solutions pointed to hour
160 (Sunday 16:00 Arizona) in weeks 003 and 004. Including a voltage
within 1e-6 pu of its bound in the fit can change prices at other
buses, even assigning the wrong sign for a binding face. This still
produces a valid lower bound, since the signed support pays for it.
[Refit](refine.py) uses a 1e-7 proposal threshold instead of 1e-6 just
for that hour in each throughput week. Both screens use exactly the
same verification and unchanged inventory prices. The original gaps
of $2.116881, $1.872808 and $2.107368 narrowed to $0.044633,
$0.001770 and $0.001445. This was not a change to solver tolerances
or to the accepted upper witnesses.

After the first-pass replay, run the same Python command with
`-m experiments.opf_splitting.az_certificate.refine --batch 001`.
It saves or verifies separate `_refit160.json.gz` receipts.
SHA-256, in week order:

- 003: `5a64cb2827c2d4a0393a3d6ccb956da3108c3874f555fc71d61bdc2a720d6ad8`
- 004: `6cd908d5b5bd031a134edb9f140fa5b469ea9d9e495adc84d62b547761cfb3d6`
- 005: `caf68d91cd1388a28f3226db7fe53c9d2e1f2907b0ae2659450fc96ddd3fa008`
