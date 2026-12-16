# Adaptive inventory price breakpoints · 2026-12-14

## Before the search

Can we recover the necessary changes in inventory price from the
sparse support graph, starting with a single price and without
enumerating all combinations of active bounds? Test **only** the
18 three-hour ideal battery examples and both layouts from
[the exhaustive reference](../inventory_changes/REPORT.md).
Same hard endpoints, one-hour steps, real/reactive disk, cycling rate,
physical audit, scalar search and shuffled graph seeds. No new AC
cases, general-purpose solver, or supplied inventory prices.

Baseline: `az-study` at `597057cf939d7d01817485b625985f92f171f1e6`
plus local lab. Python 3.11.15, CVXPY 1.9.4 (lockfile and local import
checked). Previous 13 tests passed. Reference `evidence/witnesses.json`
in `inventory_changes` has SHA-256
`d020533d72d71f6b75c7015215236d89dca9280e28df62fc60f6e3199283ac31`.
Use it only for comparison. New experiment and batch 001 absent.

## Decision rule and controls

1. Extract equality links and independent local pieces as before.
   Optimize one scalar per span. Begin with no cuts.
2. For each uncut intermediate private column test both bound rows.
   Move the two parts of its span in opposite directions by
   \(h=2^{-40}\) each, oriented for a positive new multiplier.
   Reassemble all rows and check stationarity and cones exactly.
   Compare the actual finite changes in the lower bound, in rational
   arithmetic. Reuse common local evaluations. The step is a proposal
   device, not a stationarity tolerance.
3. Select only the largest strictly positive gain. Break exact ties by
   earlier boundary (from the signed incidence), then lower bound.
   Fix that face, reoptimize the two new spans, and test again.
   Retain unchanged spans. No backtracking or exhaustive fallback:
   a wrong-sign reoptimization, non-improvement or unavailable
   positive step on an existing cut stops the test for review.
   At most two insertions. This is a short-chain hypothesis, not a
   theorem that the greedy choice always works.
4. Verify the original uncut dual exactly, construct and verify a
   physical path within \(10^{-12}\) objective units, and independently
   enclose the physical finite-step bounds. Check all discovered
   jumps against the curvature-based classification. Require no
   cuts on the two controls including the weak upper contact, matching
   certified intervals (overlap) and the same necessary jumps as the
   exhaustive reference. Record exact witness agreement separately.
   Test original and permuted inputs with no access to the reference
   in the proposal code. No claim of unique prices.
5. Compare distinct optimized spans, scalar samples, all local
   recovery calls **including probes**, and original-layout recovery
   time with the previous book. Historical timings are descriptive.
   One serial process, immutable receipts per complete case, stop on
   failure, resume unfinished work from matching inputs and settings.
   No new long-running workers or network solves.

## First checks

Single-layout development checks on weak, IU, UL and Case14 ramp
passed physical verification. Weak: upper probe at boundary 1
lost 1.059e−24 objective units at price 10. IU: both upper probes
improved the starting bound (1.737e−12 and 1.075e−11); after cutting
the second, neither probe at the first improved it. UL selected
upper then lower. Case14 ramp selected upper twice, including the
interval with reactive price about 6e−11. Independent sign review
agrees. At tiny reactive prices a finite change need not closely
approximate a derivative. Check physical intervals for the actual
probes instead: require correct gain signs and no more than 1e−27
absolute downward error in each sampled bound (separate from the
final gap gate).

## Preflight and lifecycle

The physical finite-step audit also passed weak, UU and Case14 ramp.
First rehearsal: the search control passed with enumeration and
solves forbidden; fake resume result lacked the new trace field.
Corrected the fixture only. Two preflight tests now pass including
two simulated interruptions, reuse of the first receipt, detection of
a source change and re-verification. Ruff clean. Single short local
process; no workers to reap or thermal limits. Preflight host load was
variable (an unusually high load average followed a slow test), so
prioritize algorithmic counts over historical time ratios. Starting
batch 001.

## Batch 001 · first ten cases

All nine designed patterns plus the weak-contact control passed in
both layouts. Only 1, 3 or 5 distinct optimized spans per example,
depending on whether there were 0, 1 or 2 necessary jumps.
Both initially violated boxes did not force two cuts on the four
one-jump cases. No case required a release.

## Batch 001 · all 18 passed

Each layout required 46 optimized faces, 74 span searches, 10,994
scalar samples and 17,171 uncached local recoveries including the
104 signed probes. All 28 jumps agreed with the independent physical
classification. Full witnesses exactly match enumeration. Original
recovery: 22.998 s (historical exhaustive 59.335 s); shuffled: 22.585 s.
Physical checks, fresh process verification, resume with all receipts
and portable replay passed. No additional case execution on resume.

- Setup `fa184913ef7390f43b79a612ea462fc3c51329f86fc5b828280072e5a54d54cd`
- Summary `6fb2333f11903763b35c642986d69667e64928239e7f31bd4e6b653699ca9315`
- Portable [book](evidence/witnesses.json) `e1c36d684ca06b0c58ed6fe18ba6ee94b0b63b977724375ae9319e22b192a0b7`

The cross-lab suite initially failed during collection: duplicate
`test_replay.py` basename with another lab directory. Gave both new
tests breakpoint-specific filenames and restarted the suite. No
change to the search or audit.

## Verification and closeout

213 cross-lab tests passed in 65.86 s. Independent read-only audit
reconstructed all 104 scores exactly from the original prices and
the local square-cone quantization; 44 positive, 60 negative. Four
exact first-choice ties (UU, UL, LU, LL) chose boundary 1.
Added that closed-form check as a regression after the broad suite
started; 14 focused tests including it passed. Ruff and formatting
clean. The existing CVXPY OpenMP import warning appeared; no external
optimizer was invoked. [Report and reproduction commands](REPORT.md).
No prior experiment source or evidence changed. Longer horizons and
the possibility of having to release an earlier cut remain open.
