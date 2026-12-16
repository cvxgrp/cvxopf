# Inventory price changes at capacity limits · 2026-12-14

## Before recovery

Question: can the canonical graph alone identify the positions, signs
and magnitudes of changes in inventory value, without being supplied
a price or a full/empty schedule? Device-only experiment. Original AC
prices can be used as *inputs* but changed batteries do not inherit AC
feasibility or the earlier AC certificates. No external optimizer calls.

Existing az-study checkout `597057cf939d7d01817485b625985f92f171f1e6`
plus local lab, Python 3.11.15 / CVXPY 1.9.4 as locked. The previous
12 [inventory tests](../inventory_recovery/REPORT.md) pass. New
directory and results absent at preflight.

## Frozen examples

Three one-hour periods, ideal 10 MVA battery, 8 MWh capacity, hard
initial and final energies, signed discharge, native real/reactive
disk and throughput cost. Keep every state bound. Use both the
canonical layout and a scrambled layout (seed 20261214 + case index).

1. Cross interior (I), upper (U) and lower (L) at both intermediate
   states: nine patterns. Start and finish at 4 MWh. Real price starts
   at 20 and changes by 0, +8, −8 at I, U, L respectively. Reactive
   prices (1,−1,1); cycling rate .01. Equal power within each free span
   gives the independent reference, with linear energy interpolation.
   Compare price *intervals* for zero-power spans, not a unique dual.
2. Weak contact: start and finish at 2, real prices (6.875,13.125,10),
   reactive prices (4,4,4), rate .125. The exact path (2,8,2,2)
   is supported at constant price 10. A full battery need not imply a
   nonzero price jump.
3. Apply the eight previous battery-bus P/Q price traces to an 8 MWh
   variant with initial 5 and final 3 MWh, retaining the net 2 MWh
   discharge, native rating and cost. No prior inventory prices given.

## Test design

Discover private state columns and potential cuts from incidence and
cone data. Enumerate bound faces, separate free spans, use the prior
scalar search on each and reject wrong-sign proposals. Always compare
with the all-free (constant price) proposal. Reassemble and check every
row, including both endpoints, with exact rationals. Check a feasible
physical battery path separately; target absolute primal–dual width
below 1e−12 objective units. Verify jump directions, reference prices
and states within 1e−8 for designed cases. Do not require exact
complementarity of approximate proposals. A posteriori gaps, not
proposal search accuracy, certify the battery result. Serial case
receipts, stop on failed verification and resume only with matching
configuration. Full candidate enumeration is for this short horizon.

## First graph check

For (20,28,20) the canonical graph selected both cuts and recovered
(20.44643578,26.65666667,20.44643578) with a 9.62227516 improvement
on the all-free bound. Nine faces tried, five rejected for negative
multipliers, twelve distinct scalar span searches, about 3.1 s.
This is a proposal until the physical path and gap are checked.

## Comparator and checks before the batch

Also build a feasible witness with only the two intermediate state
bounds relaxed, keeping the disks, cycling cost and exact net energy.
A constant inventory price gives a lower bound even on this relaxed
problem. The full lower bound minus this relaxed feasible cost measures
a guaranteed advantage over *any* common price, independent of search
quality. Check both primal–dual widths, verify full capacity and
endpoint signs separately, and reconstruct the gap as a sum of local
disk and bound slacks. Use one serial case receipt with both layouts;
time only the original graph recovery including both proposals.

## Preflight

Physical checks passed for consecutive upper contacts, the weak
control and Case14 ramp with reduced capacity. The weak control has
an exact 10-price supporting solution. Independent mathematical review
confirmed signs, endpoint/upper-bound accounting and use of the relaxed
feasible cost. Two preflight tests including repeated interruption,
source mismatch and resume, plus Ruff, passed. Starting batch 001
serially: 18 examples × 2 layouts, all nine faces in each.

## First ten receipts

The nine designed patterns all match. Full then empty and the reverse
give 9.6223 objective units over the relaxed bound; a single active
boundary gives 37.1115 and two consecutive upper or lower bindings
give 78.7964. II and the weak contact show no resolved improvement.

Added a separate replay diagnostic for true activity (no change to
the runner). Strict convexity after optimizing reactive power bounds
the error in each real power by \((2S\,\mathrm{gap}/|q_t|)^{1/2}\).
Use this to enclose all optimal prices and classify jumps or certify
interior energy from either endpoint. Report unknowns, never infer
strict activity from numerical contact alone. The weak example has
its own exact zero-jump control.

## Batch 001 · complete

Both layouts verified on 18/18 examples. Original layouts: 162 faces
tried, 99 rejected for a negative multiplier, 216 distinct span
searches, 32,092 scalar samples, 42,233 local recoveries, 59.335 s.
The mapped primal and dual vectors and bounds agreed exactly; cache
work counts varied with permutation. Worst absolute gaps: full
3.789e−28, relaxed 8.049e−25. All four ramp variants certified two
strict upper contacts; valleys certified lower then upper. Sixteen
of eighteen cases prove a strict benefit over any common price.

An independent rational audit of the 72 witnesses confirmed 18
strict upper and 10 strict lower contacts, seven interior states and
one weak upper contact. The rounded weak witness is just below full;
the exact control, not that rounded state, proves weak activity.
Strengthened direct replay after export to check each squared disk
ceiling and the complete physical intercept in addition to exact
cone and transpose tests. Replayed the same unmodified book.

- Setup `211f9fe129c4b568fa089a86dca11c43934b17eda9c0162a311ce4c22a626727`
- Summary `86bec2434802037e2c633b29f57065e86d68a7f1982e37f631c2290234878328`
- [Witnesses](evidence/witnesses.json) `d020533d72d71f6b75c7015215236d89dca9280e28df62fc60f6e3199283ac31`

## Regression pass

Initial suite: 199 passed, one test assertion on exception type
failed. The negative upper multiplier was correctly rejected by the
existing cone check with ValueError before the later assertion could
run. Corrected only that test's expected exception type. Repeating the
cross-lab suite with strengthened replay.

## Closeout

200 tests passed in 63.69 s, including 13 new tests. Ruff lint and
formatting clean. Portable replay disables proposal/solver calls in
tests; corrupted signs, physical trajectories, costs, input identity
and relaxed-domain claims are rejected. The UL control also repeated
the search from scratch. Existing CVXPY OpenMP import warning.
[Report and commands](REPORT.md). No prior artifacts or production
source changed. Future work: avoid exponential enumeration before
considering longer horizons.
