# Proximal distance

## 2026-12-11 — Design before the runs

Can a sequence of quadratic penalties drive the network solution close
enough to a physical voltage product without a dual update? The starting
point $R^0$ is the voltage outer product from the common SOCP recovery. It
need not be feasible with the relaxed dispatch.

Let $\mathcal C$ be the shared multistep SOCP constraints on the Hermitian
matrices $W$ and dispatch variables $x$, with unscaled economic cost $f(x)$.
Let $\mathcal R$ contain products $R_t=v_t v_t^H$ for each hour. The
Frobenius norm below sums squares over all hours and matrix entries before
taking the square root. At a fixed $\rho>0$, the penalized objective is

$$
F_\rho(W,x) = f(x)/10^4 + (\rho/2)\,\operatorname{dist}(W,\mathcal R)^2.
$$

For $R^k$ a nearest point in $\mathcal R$ to $W^k$, replacing the distance
by $\|W-R^k\|_F$ gives an upper bound tight at $W^k$. Minimize that bound
and project again:

$$
\begin{aligned}
(W^{k+1},x^{k+1}) &\in \underset{(W,x)\in\mathcal C}{\operatorname{argmin}}
  \left(f(x)/10^4 + (\rho/2)\|W-R^k\|_F^2\right),\\
R^{k+1} &= P_{\mathcal R}(W^{k+1}).
\end{aligned}
$$

The convex step couples the hours through the devices. Entries outside the
network copy the target; the projection keeps the leading positive
eigenpair per hour (or zero). The shared harness audits new best gaps and
every gap below threshold, using $R^{k+1}$ with $x^{k+1}$ unchanged. Require
both the complete physical pass and $\|W^{k+1}-R^{k+1}\|_F<10^{-7}$.

Use the same schedule for both cases: 100 calls each at
$\rho=1,10^2,10^4,10^6$, then $10^8$ through call 1,000 unless accepted
earlier. Carry the projection across stages. The unit start matches the
reference proximal step. At a residual of $10^{-7}$ the final penalty
gradient has norm 10, allowing it to balance an order-one scaled cost
gradient. This is a scale estimate, not a bound. Five stages limit graph
builds and leave 600 calls to reduce the residual at the last penalty.

Record the penalty, $\|R^{k+1}-R^k\|_F$ and $F_\rho(W^{k+1},x^{k+1})$.
Exact steps should not increase this objective **within** a stage; it
changes definition between stages. A small projection step can coexist
with a persistent gap. Large penalties may suppress economic progress and
reduce cost resolution when the solver divides the objective by $\rho$.
Neither a fixed point nor a finite penalty guarantees feasibility or
optimality.

## 2026-12-11 — Results from `screen_001`

Neither case passed. Each used one SOCP initialization and all 1,000
charged proximal solves. The base gap reached its minimum two calls into
the fourth stage, then worsened. Stress reached its minimum at the cap.
The best gaps were respectively 8.52 and 64.0 times the acceptance limit.

| Calls | $\rho$ | Base best / last gap | Stress best / last gap |
|---|---:|---:|---:|
| 1–100 | 1 | 1.83e−2 / 1.83e−2 | 2.52e−2 / 2.52e−2 |
| 101–200 | 100 | 3.13e−4 / 3.13e−4 | 1.32e−2 / 1.32e−2 |
| 201–300 | $10^4$ | 3.25e−6 / 3.25e−6 | 1.22e−3 / 1.22e−3 |
| 301–400 | $10^6$ | 8.52e−7 / 2.58e−6 | 3.91e−4 / 3.91e−4 |
| 401–1,000 | $10^8$ | 1.70e−6 / 3.16e−6 | 6.40e−6 / 6.40e−6 |

No audited pair passed the physical check (282 checked for base, 978 for
stress). At each best gap the projected products passed the recovery check.
Only active and reactive balance failed, both against a tolerance of 1e−4 in
the units below. The costs and unserved energy describe the convex step,
not a feasible AC dispatch.

| Case | Best call | Cost | Unserved MWh | Max P error (MW) | Max Q error (MVAr) |
|---|---:|---:|---:|---:|---:|
| Base | 302 | 25,024.84823 | 6.12e−11 | 1.71e−4 | 3.59e−4 |
| Stress | 1,000 | 460,745.98557 | 44.24245 | 1.98e−3 | 1.12e−2 |

Wall time including initialization was 3.61 s for base and 4.64 s for
stress (initialization 0.052 / 0.040 s; native proximal solves 2.48 /
2.51 s). CLARABEL reported `optimal_inaccurate` 151 / 160 times, including
the base best. These are single-run costs for unsuccessful attempts.
With matching seeds, plain DR passed the physical audit at its best gap
in both cases but missed consensus. Anderson DR passed both tests in 142
base calls and reached an audited 1.46e−7 gap on stress.

**Numerical check.** The saved schedules and recomputed objectives agreed
with the design across all 2,000 calls. Recomputing the two best gaps from
the saved matrix pairs also reproduced the trace. At $\rho=10^8$ every
proximal solve reported `optimal`, yet $F_\rho$ rose on 254 of 599
within-stage transitions for base and 3 of 599 for stress. The largest
base increase, 8.96e−4, is only 8.96e−12 on the solver's divided objective
scale, below its 1e−10 absolute gap tolerance. The tolerance is not a bound
on successive objective changes, but this comparison illustrates how much
resolution the final stage requires. These traces cannot separate inexact
solves from limitations of the schedule or establish a limiting gap.
