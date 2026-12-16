# Arizona Week004 and Week005: recovering duals for lossy storage

**All 24 priced battery problems have exact primal–dual matches.** The
recovery took each battery's unlabeled CVXPY support graph as input.
It did not need the AC battery schedule, inventory prices, or a solver.
It worked for fixed half-full endpoints (Week004) and free cyclic
endpoints (Week005). Both studies cover the same July 15–21, 2024
operating week on the 730-bus Arizona model.

The [earlier certificates](../az_certificate/REPORT.md) were already tight.
The practical gain is a way to replace the hand-written storage LP with
a checkable witness, not materially better AC costs. This is still a
specialized graph recognizer for this device family.

## Matched bounds

| Proposal for the inventory prices | Week004 AC width ($) | Week005 AC width ($) |
|---|---:|---:|
| Archived | 0.001769324027 | 0.001444668215 |
| Fresh analytical LP | 0.001769310443 | 0.001444668047 |
| Automatic | 0.001768101930 | 0.001443390194 |

The table shows rounded differences. The following **outward** bounds
on the global AC minima use the exact automatic support:

| Endpoints | Lower ($) | Feasible upper ($) | Width at most ($) |
|---|---:|---:|---:|
| Fixed | 21,865,161.039489 | 21,865,161.041259 | 0.001769 |
| Free cyclic | 21,862,430.672019 | 21,862,430.673464 | 0.001444 |

Subtracting opposite endpoints before rounding gives **$2,730.366026 to
$2,730.369239** for the modeled cost reduction from freeing the common
initial/final energy of each battery. The earlier interval was
$2,730.366025 to $2,730.369240. These are differences of global minima
for two deterministic models, not observed market savings.

The [archive checks](archive.py) repeated all 336 hourly AC existence,
voltage Gram and conventional support checks, including both versions of
hour 160. Within each week, all proposals share the same **refined**
nodal prices, remaining lower-bound terms and feasible upper. The archived
inventory prices predate the hour-160 refit. The comparison LP recomputes
them with HiGHS at the refined prices. Both float proposals are evaluated
as exact rationals; no solver-reported objective or status is a proof.
The automatic lower bound gains $1.2221e−6 and $1.2780e−6 over archived.
Nothing else in either AC certificate changes.

## A cost certificate is not a dispatch instruction

In both weeks, battery #65 (bus 710, 260 MW / 1,040 MWh) **charges at
220.80 MW** in the feasible AC upper schedule at interval 57, while the
independent price response is **idle**. At boundary 154 their inventories
are 586.59 and 299.05 MWh respectively. Indices are zero-based.

| Independent price response vs feasible AC upper | Week004 | Week005 |
|---|---:|---:|
| Mean absolute MW change over 2,016 unit-hours | 10.034 | 9.812 |
| Unit-hours differing by more than 1 MW | 734 | 748 |
| Maximum absolute fleet net MW change | 507.76 | 488.81 |
| Weekly fleet priced-cost difference ($) | 0.000132222 | 0.000132420 |

The [comparison](evidence/dispatch.py) checks matching physical inputs,
unit/price bindings and the **contracted feasible upper** battery schedules,
not rounded solver outputs. The last row is throughput cost minus nodal
revenue for the AC batteries, less that same quantity minimized independently
by the devices. It is one contribution to the AC gap, not the total gap
or a realizable AC saving. Independent devices do not clear the network:
substituting their schedules while holding the other injections and voltages
fixed would break balance. These prices are useful for bounding cost even
when the active schedule is extremely sensitive.

At these exact binary64 inputs and frozen nodal prices, the independent
active schedule is unique for every device. A nonzero inventory coefficient
pins an energy box face. Where the priced power minimizer is unique, its
recurrence then propagates a known state forward or backward. This pins
all 2,028 boundary coordinates per week, counting the final endpoint.
Week005 selects zero initial/final energy in all 12 cases. The automatic
wrap coefficient is *zero* on each; it is propagation from elsewhere on
the cycle that establishes the endpoint, not a strict price there.

Inventory prices are **not unique**. A second exact supporting witness for
each device differs from the first at 717/2,016 and 849/2,016 coordinates
respectively, with 486 and 579 differences of at least $0.01/MWh. These
are witnessed separations, not claimed full ranges. Neither observation
establishes uniqueness of AC dispatch, voltages, reactive power or prices.

## What is automatic, and what is checked

The [adapter](physical.py) supplies a single-device representation of the
[historical Arizona graph](../../gridsfm_arizona/day_model.py), not the
entire AC graph. For one-hour steps, write $C,D\geq 0$ for gross charging
and discharging in MW, $P=D-C$ for net export, $R$ for the net rating,
and $K$ for capacity. The coordinate change is reversible:
$D=100D_{\rm pu}$ and $C=100(D_{\rm pu}-P_{\rm pu})$. Keep
$|P|\le R$, $0\le E\le K$ and

$$
E_{t+1}=\rho E_t+\alpha C_t-\beta D_t,\qquad
f_t=w(C_t+D_t)-p_t P_t .
$$

Here $\rho$ is the hourly retention for 2% monthly standing loss,
$\alpha=0.95$, $\beta=1/0.95$, and $w=0.01$. Use the original
binary64 coefficients individually as exact numbers, including
$R=100\,R_{\rm pu}$ before rounding. Battery Q is already priced with
the other rectangular Q boxes. The model permits overlap; the proof
does not impose separate gross caps or complementarity.

[Recovery](recovery.py) uses the sparse cone data and direction from
CVXPY, without variable names or a prescribed row or column order.
After eliminating the export and throughput multipliers it recognizes
the net links, directed energy chain, boxes and endpoint equalities.
Each device is recovered twice, with and without a seeded row/column
permutation. The lifted multipliers, energies, inventory prices and
decisions match after undoing the permutation.

For a fixed span ending at $b$, write $x_t=\beta D_t-\alpha C_t$.
The discounted withdrawals sum to $\rho^{b-a}E_a-E_b$. Starting from
full charge power, allocate withdrawals in descending order of marginal
benefit: $(p_t+w)/\alpha$ then $(p_t-w)/\beta$, each divided by
$\rho^{b-1-t}$. These trials use nonoverlapping power. Split at the
largest violation of the energy boxes in discounted coordinates, and
repeat. Cyclic trials cut at an empty state. With positive charging
cost, some empty contact must exist: if all states were positive,
standing losses would require some charging. Reduce the state just
after a charge by a small amount and propagate that reduction around
the cycle by $\rho$. This reduces the required charge and strictly
improves cost. Other cut locations are tried if needed. Both the split
and cut are proposals; neither supplies the proof.

For each proposed path, intersect hourly supporting-price intervals
with the box conditions on $s_t=\gamma_{t-1}-\rho\gamma_t$:
$s_t\ge0$ at empty, $s_t\le0$ at full and $s_t=0$ in between.
Include $t=0$ for cyclic endpoints. Propagate lower bounds on $\gamma$
in both directions and restore the entire conic dual. At fixed net
power the priced cost of one extra simultaneous MW is
$2w+(\beta-\alpha)\gamma_t>0$ for these nonnegative prices. Hence the
hourly infimum over the original power domain is exactly

$$
R\min\{0,w+p_t-\alpha\gamma_t,w-p_t+\beta\gamma_t\}.
$$

Add $K\min(0,s_t)$ for each interior boundary, and either $Ks_0/2$
(fixed) or $K\min(0,s_0)$ (free cyclic, counted **once**). Require
that total to equal both the independent feasible device cost and the
full graph dual with zero stationarity residual, all in rational
arithmetic. This proves the best possible active-device contribution
**conditional on the chosen network prices**. The recognizer assumes
the positive-price, loss and link conventions above, not arbitrary
storage graphs or negative-price operation.

## Timing and reproduction

| Seconds, sum over 12 serial devices | Week004 | Week005 |
|---|---:|---:|
| CVXPY graph creation and canonicalization | 0.057 | 0.055 |
| Exact automatic recovery incl. graph stationarity | 2.436 | 2.263 |
| Fresh analytical LPs | 0.053 | 0.045 |
| Additional permutation control | 2.500 | 2.340 |

The LP is faster here. These are individual observations excluding
imports, independent audits and I/O. Rechecking the archived hourly
proofs separately took 29.94 and 30.03 seconds of summed receipt time.
None of these measurements is a new AC solve or the cost of generating
the original certificates.

From the repository root, the two [Week004](evidence/week004.json.gz)
and [Week005](evidence/week005.json.gz) books and [replay](evidence/replay.py)
suffice to verify physical supports, price alternatives and interval
arithmetic using Python's standard library. The common network terms
and feasible upper are **inputs** at this tier. The focused suite also
rebuilds the CVXPY graphs and checks every saved dual without calling
the LP. Use the locked dev environment for the suite and full work.

```sh
uv run --no-sync python -I -S experiments/opf_splitting/az_lossy_recovery/evidence/replay.py
uv run --no-sync --extra dev python -B -m pytest -q experiments/opf_splitting/az_lossy_recovery
```

Full replay additionally requires the [original Arizona data and runs](../../gridsfm_arizona/README.md),
the [splitting certificate lab](../az_certificate/REPORT.md), the
historical platform/environment and both pinned az_001_week00N_short
proof trees and sibling _refit160.json.gz files under the splitting
lab's ignored results/. These are not fresh-checkout inputs. Example
using unused batch 2; run 4 first and change the week to 5 only after
verification.

```sh
uv sync --locked --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 MKL_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.az_lossy_recovery.archive run 4 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.az_lossy_recovery.run run 4 2 --proof-batch 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.az_lossy_recovery.run verify 4 2 --proof-batch 2
```

Single operator. Progress prints every 12 hours and after each device.
Ctrl-C to stop; replace the verb run by resume to reuse matching,
complete receipts and revisit unfinished work. Stop on a proof, LP or
identity failure. No automatic retries. Verify reads proof receipts;
a fresh archive batch recomputes the 168 hourly proofs. Raw paths:
results/az_lossy_proof_N_BBB and results/az_lossy_N_BBB where N is
4 or 5 and BBB is the three-digit batch. With the original batch 001,
run the modules ending in evidence.export to compare the books to the
raw receipts and evidence.dispatch to compare against the AC upper.
New runs differ in timing and receipt identities. See the
[lab notes](LAB_NOTES.md) for the historical hashes and verification.
