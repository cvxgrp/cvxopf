# Projected augmented Lagrangian

## Before the comparison

Does a second primal step at a fixed multiplier improve consensus enough to
justify its additional SOCP solve? Use the same recovered SOCP seed, zero
initial multiplier and fixed $\rho=1$ in both three-hour cases. Two steps
are the smallest departure from unrelaxed, convex-block-first ADMM. This
allows 500 multiplier updates in 1,000 proximal calls. It might reduce
oscillation in the voltages, but leaves fewer updates to correct a persistent
consensus error. The relaxed Douglas–Rachford controls differ in other
respects too, so this comparison cannot isolate the effect of step count.

Let $f(W)$ be the minimum operating cost divided by $10^4$ over dispatches
feasible for the joint SOCP with the specified voltage products, or
$+\infty$ if none exists. Let $\mathcal R$ consist of stacks of matrices
$R_t=v_tv_t^H$, one per hour. With scaled multiplier $U$ for $W-R=0$,
eliminating $W$ from the augmented Lagrangian gives the Moreau envelope

$$
\phi_U(R) = \min_W \left(f(W)+\frac{\rho}{2}\|W-(R-U)\|_F^2\right)
             -\frac{\rho}{2}\|U\|_F^2,\qquad R\in\mathcal R.
$$

The Frobenius norm includes every entry and hour. Unconstrained off-network
entries of $W$ copy $R-U$. For an exact proximal minimizer $W=F_\rho(R-U)$,
the ambient gradient under the real Frobenius inner product is
$\nabla\phi_U(R)=\rho(R-U-W)$. A step of length $1/\rho$ followed by the
hourly positive rank-at-most-one projection $P$ therefore gives

$$
R^+=P\left(R-\rho^{-1}\nabla\phi_U(R)\right)=P(W+U).
$$

Take this step twice with the same $U$, passing the first $R^+$ into the
second prox. After each call, submit the current $W$ and its new $R^+$
to the shared recorder with that call's dispatch. After the second step update
$U\gets U+W-R^+$ using that second pair. This is an inexact inner
minimization. There is no acceleration or penalty adaptation.

Compare proximal calls to the first joint pass (complete unchanged-dispatch
AC audit and $\|W-R^+\|_F<10^{-7}$), or the best gap and audit on exhaustion.
Track $\|R^+-R\|_F$ separately: the copies can agree even when the projected
iterate is moving. Neither a pass nor close objective agreement establishes
stationarity or global optimality. Nonconvex projection and approximate
proximal solves can also prevent convergence.

## Analytic check

For $f(W)=(\operatorname{tr} W-4)^2/2$ on two-by-two Hermitian matrices,
start from an orthogonal projector $P_0$ of rank one. The first two consensus
errors are $I-P_0$ and $2(I-P_0)/3$. Using only the second for the multiplier
update produces exact consensus on call three while $R$ still moves by
$2/3$. The synthetic test checks the projected inputs, matching of the two
copies, and termination with call limits 0, 1, 2 and 7.

## 2026-12-11 — screen_001

Projected ALM passed the base case on call 491, the first inner step after
245 multiplier updates. Anderson DR needed 142 calls; plain relaxed DR
exhausted 1,000 despite passing the AC audit at its best gap (3.98e-7).
Under stress, all three exhausted the budget. Both controls passed the AC
audit at their best gaps (DR 2.03e-7, Anderson 1.46e-7); projected ALM
failed both consensus and AC balance. None of its 906 audited stress
iterates passed the physical checks.

| Projected ALM | Base | Stress |
|---|---:|---:|
| SOCP solves (seed + proximal) | 1 + 491 | 1 + 1,000 |
| Proximal solves flagged inaccurate | 5 | 3 |
| Wall time including initialization (s) | 2.028 | 5.458 |
| Initialization (s) | 0.037 | 0.039 |
| Native proximal solve time (s) | 1.591 | 3.681 |
| Best and terminal gap | 9.106e-8 | 5.760e-4 |
| Terminal projected step norm | 1.244e-5 | 2.307e-6 |
| Maximum active imbalance (MW) | 1.940e-5 | 0.12365 |
| Maximum reactive imbalance (MVAr) | 6.025e-5 | 0.02910 |
| Unpenalized cost (USD) | 25,024.81442 | 460,461.50492 |
| Energy not served (MWh) | 1.01e-12 | 44.22082 |

The base projected step was 137 times the consensus gap at acceptance.
The result meets the stated feasibility test; convergence of the iterates
remains unverified. Under stress both peak imbalances were in hour two.
The stress cost and energy not served describe an infeasible candidate.
Each wall time is a single observation and includes AC audits of the
proximal candidates (46 base, 906 stress).

A post hoc check suggests why the second step deserves scrutiny. Between
stress calls 500 and 1,000 the gap fell from 3.560e-3 to 5.760e-4. Writing
$g_k$ for the gap at call $k$, the 250 second steps contributed
$\sum_{j=251}^{500}(g_{2j-1}-g_{2j})=2.4493\times10^{-6}$, only 0.082%
of the net decrease. This measures immediate changes along this trajectory.
Skipping those steps would also change future iterates; only a matched
one-step control could test whether they help overall.

Checks on the saved records: the source hashes matched the run manifest,
and inputs and seed matrices matched the two controls in each case.
Recomputing both final gaps from the stored complex matrices reproduced
the trace values. The traces alternate inner steps 1 and 2 at unit penalty.
The step norms are the scalars logged by the tested update. The preceding
matrices were not retained for independent replay of those norms.
