# Arizona Week003 · automatic inventory duals · 2026-12-14

## Before the comparison

Local az-study 597057cf939d7d01817485b625985f92f171f1e6 + existing
untracked labs. Week003 short only. No AC solve, new price fit, change
of upper witness, or production change. Archived Arizona and longer
breakpoint baseline tests: 21 passed. Python 3.11.15, CVXPY 1.9.4,
NumPy 2.4.6, SciPy 1.17.1 from the current locked checkout environment.
Process inspection worked; pmset thermal/power data unavailable (optional).
Serial, one computational thread. Working inside the splitting lab.

Question: at the same refined network prices, can a graph-only inventory
proposal equal or improve the published weekly certificate? 12 batteries,
168 hours, 169 inventory boundaries, one pair of half-full endpoints per
device. No daily resets. Retain the rectangular P/Q limits; the archived
conventional term already includes battery Q. Only replace the active
battery support. No inference to a native apparent-power disk, losses,
a cyclic endpoint, automatic voltage prices, or a generic DCP compiler.

Compare three proposals for the same physical support:

1. Historical gamma reused at the refined nodal prices. Reproduce
   the exact published endpoints (reported width <= $0.044633).
2. Refit with the original per-device analytical LP at those prices
   (SciPy HiGHS with the archive settings, one attempt per unit).
3. CVXPY support graph + exact recovery. Supply only the graph and
   direction, not energy, power trajectories, LP solutions or gamma.
   Also check a shuffled layout. Use the previous block decomposition
   and recognize the affine chain with discharge epigraph. At each span,
   sort its exact marginal benefits, split at the largest energy
   violation, and recover compatible price intervals at contacts.
   A contact need not imply a nonzero price jump. Verify the complete
   canonical dual, not just the recurrence multipliers.

Use active exports in MW and total throughput in MWh as support
coordinates with direction (nodal prices, -0.01). This prices the same
hourly physical cost as the archived support checker without rounding
the product of binary64 0.01 and 100 prematurely. Per-unit ratings
are exact binary64 inputs; all subsequent products are rational.
Unlike the earlier disk algorithm, marginal responses can be set-valued.
Test for exact primal/dual equality on the priced subproblem, not equality
of price vectors or trajectories. Check all three proposals with the
same exact physical support; compare the binary64 projections against
the unmodified legacy verifier too. No tolerance on bound validity.
Report the changes in global bounds and benchmark against the best
possible priced-device value at these fixed network prices, including
any failures or widening. A device witness is not an AC trajectory.

Archive: original summary SHA-256
3167cac73d2b896a6223d6a73a5ca73e2132fd4ac0dd584eea5075c8f1aa2766;
hour-160 refit
5a64cb2827c2d4a0393a3d6ccb956da3108c3874f555fc71d61bdc2a720d6ad8.
Current reconstructed input identity matches the archive except for
the source inventory (subsequent day_run, tests and additional Arizona
modules). Preserve both; verify physical inputs, receipt hashes, exact
lower checks and replay the upper existence proof. No changes to old
code or evidence. Use immutable per-unit receipts, resume after a stop
without repeating published proposals, replay with solving disabled.
Record time by phase separately; this is not a solver benchmark.

## Network proof replay

Batch az_recovery_proof_001 passed: all 168 hourly upper existence
witnesses reproduced exactly, all 168 original voltage Gram and
conventional support checks plus the refined hour 160 passed.
Both original and refined totals reproduced with the original gamma.
Recorded per-hour replay times sum to 30.069 s, excluding setup and
summary. The first-pass width was $2.116881 before the archived
network refit and $0.044633 after. Use only the latter for comparisons.
This is historical verification; no new OPF or voltage-price fit.

## Preflight

Seven focused tests passed. Verified 24 independent six-interval lattice
comparisons (including ties and negative prices), corrupted energy and
multiplier rejection, shuffled graphs, two interruptions, receipt reuse
and changed-input refusal. First collection used a relative test import;
switched to the experiment namespace. One synthetic test incorrectly
expected a split on an uncongested path, so reduced the toy capacity
from 4 to 1 MWh. Neither change affected any Week003 inputs. Prior proof
receipts verified in a fresh process. No mathematical issue from separate
read-only checks of signs, coefficient ordering and contact prices.

Run az_recovery_001 serially. Seed = 20261214 + generator ID. Exclude
permutation control, historical replay, I/O and independent verification
from proposal times. First form and solve the graph algebraically in
both layouts, then call the matched LP. Persist all three price sources
or their pinned references, and require exact physical primal/dual
agreement for automatic recovery. A technical stop before publication
allows explicit resume; no alternate proposal after a scientific failure.

## Comparison · batch 001

12/12 complete, all shuffled checks matched. For every device the
automatic primal and dual values were exactly equal. Archived, fresh
LP and automatic AC widths were $0.044632575587, $0.044632575569 and
$0.044632248355 respectively (rounded). All round upward to $0.044633.
Fresh LP changed only two entries of the historical inventory prices,
both on #84. The hour-160 price change was below 4.18e-12 at each
battery bus. No numerical retries or changes of policy. Fresh-process
verify matched summary 5217c1238e1aad0f1f328edda44f98f6f37ed4a46e187ab2ff3620ebc90fbba6.

An independent read-only calculation checked physical objectives and
suggested an exact alternative inventory-price vector. Follow up on
saved results only: compute the other supporting price extreme,
verify equal priced objective, and compare to the fresh LP. Include
a portable replay of the device certificates and global arithmetic
conditional on the network and upper values. Do not refit any prices.

## Closeout

Using an independent sum of local power and inventory slacks, the
[physical replay](evidence/replay.py) reproduced the three exact totals.
All 12 devices have a second exact price witness. 1,571/2,016 entries
differ, 895 by at least $0.01/MWh. Nevertheless the endpoints, strict
price jumps and unique local power responses anchor all 2,028 energy
coordinates in these fixed-price problems. No AC uniqueness inference.
Independent calculation from raw receipts agreed. The largest LP
differences (#51/57, t=167) illustrate the sensitivity to tiny positive
inventories left by the exact per-unit ratings. See [report](REPORT.md)
for details, limitations, timing and commands.

Proof summary SHA-256 c12f6c3b9799884b8eb5df275bf9f36e7f8af0f2b1ffa940d6b8cd78551cc0a3.
Portable book SHA-256 16260c3f8fdf0f3deea99b6930edfdd6a7c25ca6171aaaaf52279b9d496240fc.
242 cross-lab tests passed; after adding the portable evidence test,
25 focused Arizona tests passed. Standard-library replay without
site packages, Ruff lint and formatting, and whitespace checks passed.
Existing CVXPY OpenMP import warning in the archive command. No new
AC solve, no change to previous evidence, Week004/005 not run.
