# From CVXPY device duals to physical lower bounds

**12 December 2026 · batch 001.** All 16 fixed-price examples passed.
For a 168-hour lossy battery the lower bound was 0.00024641 objective
units below the independently derived optimum (0.0221 ppm of its absolute
value). Building the physical correspondence and checking that proposal
took 50.9 ms, excluding graph construction, optimization and reference
calculation. The ten original examples and six new ones are synthetic,
not archived Arizona schedules. This is a test of the device contribution,
not a network solve or an AC certificate.

The [first study](../device_dual/REPORT.md) checked the emitted cone
program with dense rational elimination. Here we bound the physical
objective directly, paying for imperfect stationarity and coefficient
rounding rather than requiring an exact stationarity solve. The same
checker handles the combined generator and two batteries. It needs a
verified mapping of physical variables to lifted coordinates, but no
device-specific conjugates. The analytical controls are separate.

## Accuracy

Shortfalls are analytical minimum minus verified lower bound in objective
units, rounded for display. Each row uses one common dual proposal.
Both columns include physical transfer. Dense repair was limited in
advance to 100 columns. No negative shortfall is acceptable. The
[predeclared test](LAB_NOTES.md) allows $10^{-4}$ per short problem or
$10^{-4}$ per hour on the long tests; this is a tightness criterion,
not a tolerance on any certificate equation.

| Probe | Analytical minimum | Sparse shortfall | Dense shortfall |
|---|---:|---:|---:|
| Generator minimum | 6 | 5.27412e-7 | 5.27412e-7 |
| Generator interior | −6.75 | 2.61504e-6 | 2.61508e-6 |
| Generator maximum | −80.5 | 7.56292e-6 | 7.56292e-6 |
| Ideal fixed | −24 | 6.94175e-6 | 6.94152e-6 |
| Lossy fixed | −43 | 6.75665e-6 | 6.75130e-6 |
| Ideal free | −25 | 1.52561e-5 | 1.52552e-5 |
| Lossy free | −25 | 1.47995e-5 | 1.47994e-5 |
| Mixed, 64 MVA | −171 | 2.34259e-5 | 2.33218e-5 |
| Hourly ideal | −174.9 | 8.88951e-6 | 8.88950e-6 |
| Hourly lossy | −155.378854 | 6.62758e-6 | 6.62473e-6 |
| Generator, 100 MVA | −52.964678 | 1.28804e-5 | 1.28821e-5 |
| Ideal, 100 MVA | −44.0334 | 9.49619e-6 | 9.49650e-6 |
| Lossy, 100 MVA | −44.0334 | 8.60427e-6 | 8.60404e-6 |
| Mixed, 100 MVA | −462.814998 | 5.52190e-5 | 5.52486e-5 |
| Lossy, 24 h | −1531.897549 | 9.55532e-5 | — |
| Lossy, 168 h | −11151.096539 | 2.46408e-4 | — |

All 14 dense controls passed. The largest absolute difference between
methods was $1.041\times10^{-7}$ or less. Neither method has to dominate:
repair changes the dual objective too. Of 16 CLARABEL margin solves,
four returned `optimal` and twelve `optimal_inaccurate`. Both long cases
required corrections to dual cone membership, with maximum changes
$5.91\times10^{-7}$ and $1.35\times10^{-7}$ or less, respectively.
The check uses the corrected vectors, not solver objectives or statuses.

| Lossy horizon | Rows × columns | Nonzeros | Stationarity charge | Shortfall/hour | Limit on total |
|---|---:|---:|---:|---:|---:|
| 24 h | 339 × 194 | 579 | 1.682e-5 | 3.981e-6 | 0.0024 |
| 168 h | 2355 × 1346 | 4035 | 1.593e-5 | 1.467e-6 | 0.0168 |

The new short examples had 25, 6, 12 and 37 nonidentical coefficients
(including constants and price-direction entries), respectively.
The largest absolute difference was about $1.01\times10^{-14}$.
Only the free lossy 100 MVA case incurred a positive transfer charge,
$7.86\times10^{-14}$ rounded. A zero charge can mean that all the
combined errors are in a safe direction for this particular multiplier.
The hourly long examples had **no** coefficient discrepancies under the
declared arithmetic. Their horizons stress sparse checking, not growth
of accumulated rounding error.

## Work and storage

Single observations, not a benchmark. Times in milliseconds. Proposal
includes forming and solving the margin problem. Mapping and sparse
checking are additive; neither includes optimization. Peak allocations
in KiB are phase-local `tracemalloc` observations on separate replays,
not process RSS and not additive. Graph time includes earlier graph
identity checks on legacy cases only.

| Probe | Graph | Proposal | Mapping | Sparse check | Dense repair/check | Reference | Peak mapping / sparse / dense |
|---|---:|---:|---:|---:|---:|---:|---:|
| Mixed, 100 MVA | 10.79 | 19.73 | 1.26 | 1.85 | 81.90 | 0.38 | 129 / 42 / 955 |
| Lossy, 24 h | 6.30 | 60.08 | 2.92 | 4.23 | — | 0.82 | 311 / 97 / — |
| Lossy, 168 h | 7.20 | 399.36 | 20.06 | 30.87 | — | 5.57 | 2328 / 662 / — |

On the 14 matched small problems the median ratio of dense to sparse
check time was 8.29, or 5.24 including the common mapping phase.
The dense comparator includes the earlier dense data extraction,
stationarity repair, cone check and physical transfer. In the two long
runs, 7× the horizon took about 7.1× the mapping-plus-check time.
These observations do not establish asymptotic runtime, full-fleet
performance or superiority to analytical formulas.

## Why this gives a physical lower bound

At fixed MW/MVAr prices $p,q$, use the original priced objective
$C-\delta(p^TP+q^TQ)$ with positive exports. Include each physical
dispatch in a lift $x$ whose first entries are $P,Q,C$; choose cost
equal to actual integrated cost. Write $w_*=(\delta p,\delta q,-1,0)$,
padding with zeros. The priced objective is $-w_*^Tx$.

[Physical representatives](physical.py) give $A_*x+b_*\in K$ and
$x\in\mathcal B$ for a box $\mathcal B$. The emitted CVXPY support
transform gives $A,b,w$ in matching coordinates. For a proposed
$\eta\in K^*$ define

$$
r=A^T\eta+w,\quad r_*=A_*^T\eta+w_*.
$$

Since $\eta^T(A_*x+b_*)\ge0$, we have
$w_*^Tx\le b_*^T\eta+r_*^Tx$. Consequently the following is a lower
bound for **every** admissible priced dispatch:

$$
L=-b^T\eta
-\max(0,\sigma_{\mathcal B}(r))
-\max(0,(b_*-b)^T\eta+\sigma_{\mathcal B}(r_*-r)).
$$

Each support is a sum of endpoint maxima. We separate the two charges
for diagnosis and clamp each from below at zero to forgo favorable
corrections. [Replay](evidence/replay.py) uses a different calculation:
it checks $b_*^T\eta+\sigma_{\mathcal B}(r_*)\le-L$ directly from
physical columns. Replay shares the physical mapping and reference
definitions, not the two-charge computation.

All comparisons use rational arithmetic on input binary64 values.
Treat per-step retention and the prepared reciprocal discharge
efficiency as exact binary64 coefficients, following the native
storage model. Subsequent products, price integration, rating squares
and conversions from generator MW limits to per unit are exact in
the physical equations. The proof does not cover another convention
for retention or an exact real reciprocal of the nameplate efficiency.

### Why the box is valid

- Native generator powers are per unit, with cost in MW. Storage
  real and reactive powers are in MW and MVAr, with MWh inventory.
  Reconstruct exports and costs in engineering units. Bound signed
  sums with interval arithmetic. Choose each absolute-value auxiliary
  as $|b_t|$ and square auxiliary as $u=z^2$. Then
  $(u+1,u-1,2z)$ is on the Lorentz cone boundary. Bound squares by
  squared MW or MVAr limits, including $z=M P_g$ for the generator.
  Only one such representative per original dispatch is needed.
- For the lossy unit, let $n=D-C$ be net discharge, $S$ the rating,
  $H$ capacity and $s=(E_{t+1}-\rho E_t)/\delta=\alpha C-\beta D$.
  The disk gives $|n|\le S$ and $s\ge-\rho H/\delta$. Since
  $\beta>\alpha>0$, substitution gives

$$
0\le C\le\frac{\rho H/\delta+\beta S}{\beta-\alpha},\qquad
0\le D\le\frac{\rho H/\delta+\alpha S}{\beta-\alpha}.
$$

These are consequences of the model, not additional optimization
constraints. There is no separate nameplate cap on the gross powers
and no exclusion of simultaneous operation. Equal-efficiency neutral
split coordinates are not covered; the ideal model uses signed power.

[Transfer](transfer.py) matches all scalar rows and whole Lorentz
blocks by signed sparsity within each cone family, rejecting unknown
layouts, ambiguity and coefficient drift above $10^{-10}$. The latter
is a diagnostic guard only; smaller differences still enter the proof.
Clamp negative orthant multipliers to zero. For a deficient cone head,
replace it by an upper bound on the tail norm on a $2^{-80}$ grid,
then check membership exactly by squaring. Equality multipliers are free.

### Controls and scope

[Fixtures](fixtures.py) reuse the ten original analytical controls and
check their original lift hashes. The new free batteries charge then
discharge at 5.1 MW, with slack inventory and zero reactive prices.
The mixed and long probes alternate prices 5.1/40.3, starting and ending
at half capacity, full after low prices and empty after all but the last
high price. Every low interval after the first pays a reactive price of
3; the charging point $(-4,3)$ saturates the 5 MVA disk. The alternating
lossy battery uses 0.9375/0.96 charge/discharge efficiencies and 2%
monthly self-discharge. The reference proves feasibility and equality
to an independently constructed energy-price bound using exact arithmetic
on each disk and energy box. Endpoints are fixed, not free cyclic.

The proof relies on the explicitly admitted physical lift rules;
canonicalization supplies dual proposals but does not prove itself
correct. New device expressions need their own verified correspondence
or a verified rule for every primitive they use. This experiment does
not implement a general DCP verifier. Neither network prices nor the
AC voltage bound were tested. A useful next comparison would hold
the network witness fixed and swap in these device bounds on a native
case whose **entire** device model is covered.

## Reproduction

Checkout `az-study` at `597057cf939d7d01817485b625985f92f171f1e6` plus
the local splitting lab (including sibling `device_dual` and its compact
witnesses, and `az_certificate` utilities). The base commit alone does
not contain this lab. No archived network run is required. Python
3.11.15, CVXPY 1.9.3, Clarabel 0.11.1, SCS 3.2.11 for cone data only,
NumPy 2.4.6, SciPy 1.17.1. Use the prepared project environment and
assertions enabled. From the root, check the [compact witnesses](evidence/witnesses.json)
without solving:

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --offline --no-sync --extra dev --cache-dir experiments/opf_splitting/results/uv-cache python -B -m experiments.opf_splitting.device_transfer.evidence.replay
```

Append `--compare-batch 1` to compare to the original ignored archive.
For a fresh batch, use the same prefix through `-m` with
`experiments.opf_splitting.device_transfer.run run 2` (choose an unused
positive index). Progress prints per case. `Ctrl-C` stops the serial
process; `resume 2` rechecks saved work, including publication before
interruption, without retrying rejected solves. A probe not yet published
is recomputed. Changed execution sources, environment or inputs require a
new batch. `verify 2` recomputes checks without solving; missing evidence
is an error. Look under `../results/device_transfer_002/` for setup,
per-probe proposals, checks and timings, and summary. Never overwrite
the distributed witnesses with a different run. See [notes](LAB_NOTES.md).
