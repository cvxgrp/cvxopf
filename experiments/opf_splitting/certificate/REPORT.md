# Bounding the cost of a feasible AC dispatch

For all eight synthetic three-hour examples we can **enclose the global
minimum of the unrelaxed AC objective**. The most conservative of the
eight relative bounds is below 0.272 parts per million. These are
post-hoc results from several price searches, not a guarantee for an
arbitrary OPF or one fixed search rule.

The lower endpoints L are dual bounds. The upper endpoints U bound the
cost of an AC-feasible point in a verified neighborhood of a lightly
refined dispatch. Thus L ≤ f⋆ ≤ f(feasible) ≤ U. The last column rounds
up 10⁶(U−L)/L from the exact values. The two displayed endpoints are
separately rounded outward. A nonzero width is not a measured loss
of optimality. The result does not establish exact feasibility of
the numerical iterate, uniqueness of the dispatch or exact attainment
of the lower endpoint.

| Network / profile | Lower | Upper | Max relative suboptimality (ppm) |
|---|---:|---:|---:|
| Case9 ramp | 14977.47775311 | 14977.47775423 | 0.000074 |
| Case9 valley | 14989.03767701 | 14989.03767870 | 0.000113 |
| Tree9 ramp | 15206.33189296 | 15206.33189406 | 0.000073 |
| Tree9 valley | 15212.27955742 | 15212.27955928 | 0.000122 |
| Case14 ramp | 21937.02214978 | 21937.02500753 | 0.130270 |
| Case14 valley | 22005.06169281 | 22005.06402470 | 0.105971 |
| Case30 ramp | 1520.73439627 | 1520.73480863 | 0.271151 |
| Case30 valley | 1509.78927879 | 1509.78939494 | 0.076925 |

## What changed the bound?

1. [Capture](search.py) of restored final convex-subproblem multipliers.
   Replaying just the last priced tangent exactly reproduced every archived
   coordinate in all eight cases (six Solved and two AlmostSolved).
   The prices alone achieved 0.272 and 0.215 ppm or better on Case30, but
   left Case14 around 1.5–1.8%. Never use the tangent objective as a bound.
2. [Constrained inference](witness.py) on the original AC Jacobian. Fit
   nonnegative inequality multipliers on near-active faces and unrestricted
   equality multipliers by least squares on stationarity and multiplier
   times slack. The median relative stationarity residual improved from
   9.21e−5 with SVD and clipping to 1.32e−6. Only 3/8 main-width bounds
   improved; none was best. Changing the 1e−4 activity band tenfold in
   either direction did not resolve Case14.
3. [Spectral verification](verify.py) and [price optimization](spectral.py).
   A chordal voltage SDP recovered useful prices even when the solver
   status was inaccurate; the returned SDP primal is not a lower bound.
   An alternative search imposed PSD on growing subspaces, testing the
   entire matrix after each proposal. Case30 ramp favors the raw
   multipliers, valley the subspace search. The best small-case prices
   used a final [rotated full-basis search](polish.py). No full dense
   extension was attempted on Case30 or Arizona.

See [method comparison](bounds.csv) and [lab notes](LAB_NOTES.md).
Blank entries mean not attempted or no returned prices. Seven initial
SDP searches returned optimal_inaccurate, Case30 valley failed; all
ten rescaled primal searches failed. Of 46 subspace searches 8 were
optimal, 37 optimal_inaccurate and 1 failed (Case9 valley). These
outcomes are retained; a solver's return alone establishes neither
feasibility nor a bound.

## Why Case14 was different

The main loss was the price paid for negative curvature in voltage
directions that the physical network severely restricts. For ramp,
the most negative raw mode in hour one had its largest coordinate at
bus 7. At bus 7 there is no injection device or load, so positive
minimum voltage and zero complex injection imply \(Y_{7,:}v=0\).
Eliminate that coordinate exactly. On the remaining subspace the
most negative direction is now concentrated at bus 8 relative to
the reference voltage. Bus 8 has just one uncharged line to 7 and
one generator. With \(M=\mathrm{baseMVA}\),

\[
 |v_8-v_7|^2 =
 \frac{P_8^2+Q_8^2}{M^2 |Y_{88}|^2 |v_8|^2}
 \leq \frac{P_8^2+Q_8^2}{M^2 |Y_{88}|^2 \underline V_8^2}.
\]

Price this inequality at a nonnegative rate per hour. This adds a
positive semidefinite rank-one term to the voltage block. We must pay
for it: subtract the corresponding multiple of \(P_8^2+Q_8^2\)
in the generator minimization. The P coefficient remains positive;
the concave Q term takes its minimum at a box endpoint. Search prices
0 through 10 by ones, holding the common terminal multiplier fixed.
The best choices were (5,4,0) for ramp and (2,5,2) for valley.

| Case14 bound (ppm, rounded up) | Ramp | Valley |
|---|---:|---:|
| Final tangent prices, unrestricted voltage test | 15050 | 18192 |
| Same, use zero-injection current | 2148 | 2311 |
| Same, also price the leaf inequality | 0.538 | 1.044 |
| Reoptimize prices in the strengthened basis | 0.131 | 0.106 |

For comparison, the initial SDP price search alone achieved 10.282
and 10.556 ppm. The leaf result does not require solving that SDP.
These improvements tighten our knowledge of the same objective,
not the dispatch itself. They are not evidence that every meshed
network has a comparably useful leaf.

## Independent verification

Scope is the physical problem specified by the [eight fixtures](../networks/cases.py)
with device data, profiles, generator costs and the **computed binary64**
Ybus and terminal admittance entries treated as exact numbers. This does
not enclose uncertainty in those inputs or certify individual rounding
operations in CVXPY's canonical forms. The ideal battery has an 18 MWh
terminal equality, 20 MWh initial energy and one-hour steps. The AC
upper witness serves all load. The lower bound allows shedding at the
declared cost. [Upper proof](UPPER.md) gives the contraction argument
and original-unit inequality checks.

For the lower bound take the balance convention network injection
minus device injection, in MW and MVAr. For prices \(p_t,q_t\) the
voltage contribution is

\[
 H_t=M\,\mathrm{Herm}(\mathrm{diag}(p_t+iq_t)Y)
      + H_{\mathrm{thermal},t}+\mathrm{diag}(d_t).
\]

Thermal terms price both complex terminal powers and subtract rating
times the norm of each price. Signed diagonal terms subtract the
support of the squared-voltage box. Add a shared multiplier on
\(\sum_t b_t+E_T-E_0=0\). Minimize the resulting device terms over
the generator boxes, renewable disks intersected with availability,
ideal battery disk with absolute cycling cost, and load service boxes.
Dropping intermediate energy limits only weakens this lower bound.
No dual stationarity assumption, tangent penalty or artificial
trust-box constraint enters it.

To lower-bound the voltage contribution let \(A\) be the checked
block, after elimination and leaf pricing if applicable. Propose
\(\delta\ge0\) and a rounded Cholesky factor \(B\). The exact row
sums of absolute real plus absolute imaginary entries bound the norm
of \(R=A+\delta I-BB^H\) by \(\epsilon\). Hence the contribution is
at least \(-(\delta+\epsilon)\sum_i\overline V_i^2\) over the retained
coordinates. All components of this check are rational; square roots
in support costs are bounded upward on a dyadic grid and each hourly
lower value rounded down to units of 1e−10. The numerical eigensystem
and factor are proposals only. The bound is valid even for poor prices.

## Scaling and replay

[Arizona timing](ARIZONA.md): for 168 separate 730-bus blocks,
numerical assembly and shift search took 3.122 s. A separate exact
sparse Gram replay using those shifts took 4.338 s. Real topology,
illustrative prices, no Arizona OPF. This supports sparse voltage
verification only. Dense all-hour Jacobian formation and right-inverse
construction here are inappropriate for that week. An Arizona extension
would need actual prices, its battery bids and time coupling, and sparse
checks of a feasible upper point. The special Case14 reductions are not
automatic in other cases.

From the repository root with the dev environment installed:

```sh
uv run --offline --no-sync --extra dev --cache-dir experiments/opf_splitting/results/uv-cache \
  env OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 \
  python -B -m experiments.opf_splitting.certificate.evidence
```

The replay uses [witnesses.json](witnesses.json) and [bounds.csv](bounds.csv)
and no historical solver output. The experiment code and fixture definitions
must be present. It reconstructs an approximate right inverse and verifies
it, rather than trusting a stored proof result. Changed input coefficients
are rejected. Original environment: az-study at 597057cf9 plus local lab
code; arm64, Python 3.11.15, NumPy 2.4.6, CVXPY 1.9.3, Clarabel 0.11.1.
The compact evidence is for checking final bounds; reconstructing the
different searches additionally requires the local archives listed in
[LAB_NOTES.md](LAB_NOTES.md).
