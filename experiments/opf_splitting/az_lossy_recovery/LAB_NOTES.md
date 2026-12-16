# Arizona lossy battery certificates — lab notes

## 2026-12-14 · Before recovery

Test the Week003 graph-only inventory method on Week004 (fixed half-full)
first. Proceed to Week005 (free cyclic) only on success. Same short-arm
historical AC studies, no new AC dispatch or price fit. Freeze the
hour-160 refined nodal prices within each study. Recheck the existing
upper and network proofs; change only the battery support term in the
lower bound. Compare archived prices and fresh analytical HiGHS prices
to a rational witness inferred solely from each device's sparse graph.
Require exact primal and dual equality in both graph and physical models,
including after index permutation. Never prescribe cyclic initial energy.

Use the original throughput model: a reversible change of coordinates
from net P and gross discharge in pu to explicit MW charge and discharge
with a net link. Keep overlap allowed, the actual standing and conversion
factors, original power boxes and rectangular Q. No new gross power boxes.
An empty cyclic cut can propose a schedule but only a free-seam witness
can prove its value. Stop on any inconsistency. Preserve one receipt per
hour and per device, and replay without running the LP again.

Baseline: 25 lab tests passed. Original summary/refit digest pairs
verified; exact pins in archive.py. Source inventory differences from
the historical snapshot are restricted to Arizona study driver/tests
and added profile helpers as in Week003; compare everything else.

Week004: 168/168 archived AC existence and lower proofs matched, including
the original and revised hour 160. Replay checks took 29.94 seconds summed
over hourly receipts, not original proof construction time. Reproduced
width $0.001770. The 12 device price paths range from $27.63 to $42.30/MWh.

Ten focused gates passed (fixed/free synthetic cases, including optimal
full and interior seams for which the empty trial must fail; row/column
permutations, corrupted receipts or duals, two interruptions and resume).
Week004 batch 001 passed 12/12 exact device checks twice (run + separate
verify). Automatic gain over archived: $1.2220966854e-6. Width rounds up
to $0.001769. No gap left in the active device terms at these prices.
Summary SHA-256 2c130cb0bf01fa82685aca85199a47a86ae84716b47d1dc0cd20d5bceaf637ae.
Proceed to Week005 with the identical recovery source and free seam gate.

Week005: 168/168 hourly proofs matched in 30.03 s of receipt time;
$0.001445 archived refined width. Batch 001 verified 12/12 with the
unrestricted seam including after permutation, and passed fresh-process
verify. All 12 proposed cycles closed at zero on their first trial.
Automatic gain $1.2780210927e-6; width rounds up to $0.001444.
Summary SHA-256 6999172b3a25a39ecd068ab33aebf475ed3f6c285575650325c360830bdb6078.
The Week004/005 exact difference interval is $2730.366026–2730.369239
outward. Next: standalone check including price multiplicity and
distinguish device schedules from the original AC incumbent.

## Independent replay and interpretation

Standalone standard-library replay (no CVXPY or LP) matched every device
support and all three AC totals given the retained network terms. Across
each week, all 2,028 energy coordinates are pinned. A second exact price
witness differs in 717 and 849 entries, respectively. All 12 automatic
Week005 wrap coefficients are exactly zero despite E0 = ET = 0.
The automatic and fresh LP prices are close (max difference < 4.52e-9
$/MWh for both weeks); archived vs fresh changed 12 and 4 binary64 entries.
Restoring the old binary64 interface for the automatic prices would cost
less than $2.75e-10 in each lower bound.

The first portable corruption test was ill-posed: changing an idle price
by $1 left the physical optimum and support unchanged in both books. Split
the tests: graph fingerprint rejects a changed price, and independent
physical verification rejects a negative inventory multiplier. Book
file SHA is checked on read. Both corrected tests pass.

The priced schedule is *not* the AC upper's battery schedule. Matched
physical inputs across weeks and compared the exact contracted schedules
using evidence/dispatch.py. For #65 (bus 710), the max power separation
occurs at interval 57 (2024-07-17 16:00Z), the max state separation at
boundary 154 (2024-07-21 17:00Z). Separate raw point/price/UTC/ID checks
confirm the alignment and magnitudes. The contracted upper's aggregate
priced regret is $0.00013222/$0.00013242, not zero. The reported proof
uses the contracted upper; using the raw AC point instead would measure a
different quantity. See REPORT.md for the scope of the near-indifference.

## Retained evidence and closeout

- az-study, HEAD 597057cf939d7d01817485b625985f92f171f1e6 plus local
  experiment sources. No production edits. Python 3.11.15, CVXPY 1.9.4,
  NumPy 2.4.6, SciPy 1.17.1. Single-thread environment per REPORT.md.
  Existing CVXOPT/cyipopt OpenMP import warning; neither used to solve.
- Raw batch 001, proof summary SHA-256:
  4 d8f0c247c6f24fd0f579e70d621206fad5e44e70eedc77c1217b97ba19f5d525;
  5 5ae3d7fa7ccf1fd431e3d7dec48a44fb8f32d96618367f9a6a91b13a16dbb059.
  Device summary hashes above; compressed book digests in evidence/replay.py.
- 13 focused tests passed; 256 passed including the focused tests across
  17 certificate/device lab directories. Standalone replay, Ruff lint
  and format, git diff --check and untracked whitespace scan clean.
  No new network solve or source migration. Raw receipts remain ignored.

## 2026-12-15 Price sensitivity and decentralized dispatch

**A price that certifies the cost need not tell a battery what to do.**
At hour 57 (zero-based, 2024-07-17 16:00 UTC), the verified AC schedule
charges battery #65 at bus 710 at 220.80 MW. At the recovered nodal
prices, the battery's unique independent optimum is to idle. Lowering
that one price by $10⁻¹¹/MWh makes full charging optimal in both studies.

### One-price perturbation

Use the [Week004](evidence/week004.json.gz) and [Week005](evidence/week005.json.gz)
witnesses for the same 260 MW / 1,040 MWh unit. Keep all 167 other prices,
device constraints and endpoint rules unchanged. Positive numbers below
mean **charging**, i.e., negative real power injection. Price decreases
are relative to the original price, not cumulative.

| Case | Original price (USD/MWh) | Original charge (MW) | Decrease to tie (USD/MWh) | Charge at tie (MW) | Charge after 10⁻¹¹ USD/MWh decrease (MW) |
|---|---:|---:|---:|---:|---:|
| Week004, fixed | 28.83752713803314 | 0 | 5.426126 × 10⁻¹² | 54.7974–260 | 260 |
| Week005, free cyclic | 28.837527138034698 | 0 | 5.635699 × 10⁻¹² | 54.7974–260 | 260 |

The tie is a relative change of about $2\times10^{-13}$. Table entries
are rounded; use the expression below to reproduce the exact tie. This
is the tie that includes the AC action, not the first change from idle.

### Why this works

Write $p_t$ for the electricity price, $w$ for the throughput fee
(0.01 USD/MWh), and $\rho$ for hourly retention. One MW of charging at
hour 56 leaves the same energy at boundary 58 as $\rho$ MW at hour 57.
The charging efficiency cancels. Including the fee, the tie price is

$$
p_{57}^{\rm tie}=(p_{56}+w)/\rho-w.
$$

To reconstruct the test from [the saved proof](evidence/replay.py), take
the original charge $C_{54}$ and move it to hour 57. This gives
$q_0=\rho^3 C_{54}=54.79743634$ MW there. For any desired charge $q$
between $q_0$ and the rating, reduce charging at hour 56 by
$(q-q_0)/\rho$. Leave hour 55 unchanged. The state rejoins the original
path exactly at boundary 58. At the **original** prices, this local
rescheduling to 220.7993622251 MW costs just 9.90 × 10⁻¹⁰ USD and
1.12 × 10⁻⁹ USD respectively. This matches one AC action, not the full AC
schedule; the fleet-wide regret above compares entire schedules.

Checked with exact rational arithmetic on the stored binary64 inputs.
For the tie and full-charge tests, replace inventory multipliers at
$t=55,\ldots,59$ by $\gamma_t=\rho^{56-t}(p_{56}+w)/\alpha$, where
$\alpha$ is charging efficiency. Retain all other multipliers. Verified
the recurrence, power and energy boxes, endpoint conditions and zero
primal–dual gap against the [physical support](physical.py) at the
original price, both tie endpoints, the AC-sized action at the tie and
the full-charge perturbation. Convexity certifies the entire interval
between the tied schedules. No AC reoptimization or network repricing.

### Implication for decentralized dispatch

The battery is solving a linear program. Its optimal cost varies
continuously with price, but its preferred schedule can jump. Uniqueness
at the stored price says nothing about how close that price is to a tie.
Here the near-indifference is between **when** to charge. A negligible
private cost difference can correspond to hundreds of MW of imbalance
if the battery switches schedules while other injections stay fixed.

Even a price that supports the desired action need not select it.
At the tie, the battery has no economic reason to choose 220.8 MW over
the other equally profitable actions. A decentralized implementation
would need a way to coordinate that choice, such as a cleared quantity
alongside the price or a tie-break tied to the network-feasible schedule.
An arbitrary private tie-break would not guarantee balance.

This establishes sensitivity, not an error in the recovered prices or
proof that a price error caused the original discrepancy. The perturbed
prices are not claimed to clear the AC network. The certificate bounds
the system objective; it does not guarantee that independent responses
to its multipliers reproduce the system dispatch.
