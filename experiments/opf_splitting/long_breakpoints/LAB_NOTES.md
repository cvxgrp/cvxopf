# Longer inventory chains and breakpoint release · 2026-12-14

## Prior to running

Can the adaptive search recover long ideal battery chains without
enumerating faces? Is an early split guaranteed to survive? Keep the
[three-hour method](../breakpoint_recovery/REPORT.md) as the short
control. Work on `az-study` at `597057cf939d7d01817485b625985f92f171f1e6`
plus local splitting lab. Python 3.11.15, CVXPY 1.9.4 (lockfile),
local src import, previous 14 tests passed. New folder and batch 001
absent. Process inspection works. No thermal or performance warnings
reported by pmset, no CPU power reading. Single serial experiment,
no production changes, external solver or network dispatch.

## Hypothesis and cases

Fixed initial/final 4 MWh, 8 MWh capacity, 10 MVA disk, one-hour
steps, throughput rate .01, signed discharge. Explicit synthetic
inputs, **not** measured prices or longer AC trajectories. Test
6, 12, 24, 48 and 168 h on a structured daily profile and a seeded
irregular profile, plus a flat control. No intermediate resets.
Recheck graph permutation on representative short, daily and stress
cases. Compare the new implementation to all 18 prior original-layout
receipts as a separate regression.

For the *exact* largest same-side violation, clipping the difference
between the constrained and box-relaxed optimal energy paths to the
range of the extreme required corrections proves persistence (see
report). It guarantees contact, not a strict shadow price. The old
finite-step rule need not pick that maximum. Test a deliberate scale
separation: real prices near the cycling kink and two reactive prices
of order the old step \(h=2^{-40}\). Use a four-hour example, its
sign reversal and a 24-hour padded version, each at h and h/16
with **identical** price data within each pair. Prediction: the larger
step picks boundary 3 before 1; after splitting at 1 the old multiplier
has the wrong sign. Verify that 3 is actually interior at the optimum.
Record any counterevidence. This is a stress test, not a prevalence
estimate.

## Test and acceptance rules

Extract the ordered path from the sparse support graph. Compile its
repeated two-square/absolute-value local score on the previous dyadic
grid. Validate against the generic local conic recovery, which still
supplies the final multipliers. Cache span searches. Use the previous
rational Fibonacci search and largest strictly positive finite probe
with the same tie breaks. Stop the no-release arm at the first invalid
refit. For the release arm share its prefix, remove the most negative
(or zero) signed multiplier, then refit. Stop on cycles or more than
4T active sets. Never count an invalid refit as a dual bound. Keep
the same step throughout each arm. Flag an adjacent multiplier too
small for a probe rather than crossing its sign. No automatic rescue.

Require exact cone, stationarity and engineering-unit checks on the
original CVXPY graph, a feasible full trajectory and absolute gap at
most 1e−12. Use the gap and physical curvature to assess a released
boundary, including an explicit interior margin. Check sampled
directions and the sequence independently. Report inconclusive
outcomes separately. Limit portable evidence to inputs, span prices,
decisions, counts, witnesses and hashes; retain raw receipts under
`results/`. Reuse verified cases on restart and repeat only incomplete
work. Record configuration and case settings before launching.

## Development checks

The four-hour graph selected 3U, 1U, then released 3U: the
reconstructed signed multiplier was about −0.482 times h. At h/16
it went straight to 1U. Independent exact rational checks of the
physical price brackets confirm the reversal even before rounding
local cone coefficients. Both six-hour examples returned stationary
candidates with no releases. These are proposals until the original
physical gaps pass. Native 168 h compilation and restoration at a
test price succeeded (2355 rows, 1346 columns).

## Preflight

The 18 three-hour controls reproduced the previous complete dual vectors,
intermediate prices, decisions and sample counts. The four-hour stress
pair returned identical final proofs, with or without the wrong
initial split. The gap gives at least 0.2999997 MWh slack at boundary 3.
Three preflight tests passed including repeated interruption, refusal
under changed settings and corrupted evidence, immutable receipt reuse
and complete verify. Disk headroom >600 GiB; small batch expected.
No processes to reap. Batch 001: one flat day, three stress pairs
(up/down at four hours and up padded to a day), and ten ordinary
synthetic cases (daily and seeded irregular, each of five lengths).
All original, with shuffled controls for flat, stress and 6/24 h.
The first release records where no-release stalls; subsequent refits
belong only to release-enabled recovery. A scientific rejection is
reported, not automatically retried. Unexpected audit errors halt.

## Batch 001 · complete

17/17 verified including all 11 layout checks. Both weeks finished
without release: 126 jumps in daily, 142 in irregular. All three
default-step stress cases released boundary 3 after adding 1. The
smaller probes avoided that mistake, with identical final witnesses
on the matching inputs. Worst gap across all cases below 1.23e−27.
Fresh-process verify passed. Setup SHA-256
86ff50ae907b9a8425d0a594193669e707e3e29fd620dade08a6d53342d5fe79,
summary e06b77e03f3574e871600b2a972fb15462436582dd62d56e21d9b6b4883f0995.

Post-run diagnostic: enclose the exact relaxed inventory within each
span from both endpoints using monotonicity of disk contact in price.
Check whether the selected violation was the unique largest of its
sign, directly testing the clipping argument. No change to recovery.

## Closeout

The physical enclosures establish a strict same-side maximum within
the current span for all 403 daily and irregular insertions. The
three released choices were the only ones demonstrably not maximal;
there were no ambiguous classifications. In each stress pair
the default probe gives signed multiplier −0.4816111 h at the
invalid refit. The exact optimal hour-3 energy is more than
0.2999997 MWh inside its limits by the gap bound. Independent
read-only checks agreed with every release and all 17 final proofs.
A reversed monotone bracket in the separate analytical test was
corrected; no changes to the scientific runner or records.

218 cross-lab tests passed. Reran all four focused tests after
the analytical-test fix, including saved replay with search and solve
disabled. Portable [book](evidence/witnesses.json.gz) SHA-256
`ea5fa3e7c1dd3785f7eb04a54543bc483439b5b087a4d2db1e721672e8477037`.
[Report](REPORT.md) gives the clipping proof, limitations, commands
and proposed use of the energy enclosure as a future selection rule.
No production changes or external solves.
