# Limited-memory inverse Broyden

## 2026-12-11 — before the comparison

Question: can a sequence of rank-one inverse updates reach the same
unchanged-dispatch AC check and splitting tolerance in fewer proximal solves
than plain Douglas–Rachford (DR)? Locally, if the active constraints and
leading eigenspaces vary smoothly, a fitted inverse may correct slowly
decaying directions. Compare both cases by calls to first pass, charging
every trial. If a case exhausts 1,000 calls, report the best gap and its AC
audit separately. Neither check establishes optimality.

Use the shared SOCP-recovered start, cost divided by 10,000 and unit penalty.
With $W$ the joint proximal result at $Z$, let $R$ be the per-hour rank-one
PSD projection of $2W-Z$ and $F(Z)=R-W$. Use the real inner product
$\langle X,Y\rangle=\sum_t\operatorname{Re}\operatorname{tr}(X_t^*Y_t)$
on Hermitian stacks, so the induced norm counts both halves of each pair.

Take steps $-HF(Z)$, starting with $H=-1.6I$ (relaxed DR). For consecutive
retained iterates set $s=\Delta Z$, $y=\Delta F$ and $p=Hy$. Broyden's
first update in inverse form acts on any stack $V$ as

$$
H_+ V = HV + (s-p)\frac{\langle s,HV\rangle}{\langle s,p\rangle}.
$$

This enforces $H_+y=s$ for an undamped step. Each update stores a single
outer product using $H^*s$. Older secants need not remain exact; there is no
least-squares fit over the history.

Fixed safeguards for both cases:

- Skip zero steps or zero residual changes. For
  $c=\langle s,p\rangle/\|s\|_F^2$ with $|c|<0.2$, replace $p$ by a convex
  combination of $p$ and $s$ giving $c=0.2$ or $-0.2$, preserving its sign
  (positive at zero). This bounds the denominator away from zero relative
  to the step. Start again from $-1.6I$ before adding a 41st correction.
- Cap step length at $50\|F\|_F$. If an accelerated trial more than doubles
  the gap, record it, clear memory and try the saved plain DR step from
  the previous point. The physical stopping rule still applies to every
  evaluated pair, including a rejected trial.

These are heuristic choices. A change in active constraints, a projection
tie or inner-solve noise can undermine the secants. Damping and restarts
may also erase the benefit on slow modes. The stress case in the earlier
three-hour experiment passed its physical audit but missed the strict
$\|F\|_F<10^{-7}$ target, so this distinction matters.

Five synthetic tests passed before the comparison: the complex secant and
adjoint identities, damping and restart, an affine root reached in three
calls, the step cap on a slow contraction, and a rejected trial with and
without remaining budget for fallback. From the repository root:

    uv run --offline --no-sync --extra dev python -B -m pytest -p no:cacheprovider experiments/opf_splitting/broyden/test_broyden_method.py -q

## 2026-12-11 — results from `screen_001`

Broyden passed both cases within budget. Plain DR used all 1,000 proximal
solves on each case. Its best candidates passed the physical audit but
missed the gap target (3.98e-7 base, 2.03e-7 stress). Anderson passed base
sooner (142 solves, 0.81 s). Its best stress candidate passed the physical
audit on call 405 with gap 1.46e-7. Anderson exhausted 1,000 stress calls
without a joint pass.

| Broyden | Base | Stress |
|---|---:|---:|
| First recorded passing AC audit (call) | 517 | 376 |
| First joint pass (all charged proximal solves) | 528 | 589 |
| Rejected trials included in those solves | 53 | 101 |
| `optimal_inaccurate` proximal solves | 12 | 13 |
| Wall time including initialization (s) | 2.220 | 2.690 |
| Initialization alone (s) | 0.037 | 0.038 |
| Native proximal solver time (s) | 1.721 | 2.138 |
| Final and best gap | 6.02e-8 | 7.88e-8 |
| Maximum P / Q mismatch (MW / MVAr) | 1.08e-5 / 1.28e-5 | 2.47e-5 / 4.71e-5 |
| Economic cost ($) | 25,024.81416 | 460,478.60157 |
| Energy not served (MWh) | 1.23e-13 | 44.22253 |

Each run also used one SOCP solve for initialization. Both final proximal
statuses were `optimal`. The first recorded AC pass need not be the first
feasible pair because the harness audits selected iterates.

The stress trace illustrates why the solve budget includes rejected trials.
The gap rose from 1.31e-7 on call 585 to 6.90e-7 on rejected call 586.
The fallback gave 4.00e-7, and two more updates reached the stopping
threshold. This is evidence of a first crossing, not sustained convergence.
The comparison gives no estimate of run-to-run variability or performance
on other networks, and does not isolate the effect of each safeguard.

Checks on the saved records in `../results/screen_001/`: input and start
hashes matched the two controls per case. Both Broyden traces had consecutive
call numbers, with a zero-memory step after each rejection. Recomputing the
gaps from the saved complex matrices reproduced both values to roundoff.
Both projected products passed exact recovery and all 14 recorded physical
residual categories passed.
