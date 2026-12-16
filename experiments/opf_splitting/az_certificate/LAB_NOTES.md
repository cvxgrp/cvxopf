# Arizona objective bounds · 2026-12-12

Work in the splitting lab only, branch az-study 597057cf9 plus untracked
Arizona and splitting labs. Original Arizona data, code and runs read-only.
No new OPF solves. Goal: bound the actual model's minimum and verify the cost
of a nearby AC-feasible realization. Treat the reconstructed binary64
admittances and physical inputs as exact data. Day first: July 15 generator,
short and long; only after successful day verification proceed to the
July 15–21 joint weekly trajectories. Do not infer a week from seven days.

Initial inspection: day_run.accepted checks worker and raw evidence. No
duals archived. 730 buses, 78 generator rows, 12 batteries (two share a
bus), rectangular P/Q boxes, 28 hourly solar caps. AC angle and signed
interface constraints matter to the upper bound. Use original per-unit
discharge bids (not the small-case aging cost), individual energies, full
network constraints. Lower bound via hourly sparse price recovery, spectral
Gram check and exact device supports. Independent upper proof via insetting
controls and checking local power-flow existence. Report partial bounds as
such if either side fails. One numerical thread. Each completed hour is
a checkpoint; no modification of old research records.

### Model binding and pilot
The generator-only day prices all 78 generator rows. The other day arms
use the two original fleets, ideal recurrence and discharge bids. Later
weekly studies change ratings, then price throughput, add CVXOPF lossy
storage dynamics, finally make the boundary cyclic rather than fixed.
Validate each independently; never pool prices or give them the same
intertemporal equations. Archive hashes and starting point, model and
source array identities are checked separately.

Fitting rectangular stationarity with interior generator prices and free
voltage-face multipliers gives nearly PSD matrices on the first three
short-storage probes. Before the rigorous repairs, all three day objectives
appear within five cents of the proposed lower values. Not a bound yet.
Use an exact Gram residual repair, exact local device infima, a storage
tangent LP for proposals only and an independent AC existence test; do not
infer exact feasibility from the archived audit. pmset thermal telemetry
unavailable. No change to operating limits or the original OPF studies.

### Day results · az_001_day001_{generator,short,long}
14 tests passed including interrupted partial-hour recovery (two successive
interruptions), changed inputs, exact contraction and Gram arithmetic,
corrupt limits, cyclic/other storage support. Independent mathematical
review found no invalidation for the stated data convention.
All 72 hour proofs passed. Outward global objective widths ($):
generator 0.042784, short 0.024625, long 0.025575. Short/long costs
cannot be economically distinguished even allowing the entire certified
interval. They are distinct problems: in particular, generator does NOT
pay for replacing all released energy. Both storage schedules were adjusted
by at most 1.91e-8 MW per device. Network proof costs include the small
interior voltage adjustments. Retain the individual bound records under
the lab's ignored results directory, not in the original study.

### Replay and weekly order

All three day summaries exactly replayed with --verify (72 upper proofs
recomputed, all Gram factors and supports checked without refitting).
Only then started week001 short, long; week002 short, long; week003,
week004 and week005 short, in that order, one process at a time. No
reoptimization. Original short week: $22,031,339.589303 to
$22,031,339.596845; 168/168 existence checks, gap <= $0.007542.
This resolves much smaller cost differences than expected. Hour times are
descriptive only; machine was shared with unrelated jobs.

### Weekly duration sensitivities

Original short/long passed with gap <= $0.007542 / $0.007570, revised
short/long <= $0.011406 / $0.005442. All 672 hours pass. For objective
minima of A and B use [L_A - U_B, U_A - L_B], not a difference of
upper bounds. Both duration changes have unambiguously positive value:
$333.05–333.07 for #51/60/75 as a group on the original assumptions,
$105.57–105.60 for #75 on the revised fleet (outward to cents).
For the corresponding day the interval includes zero; in the ideal
fixed-half model the shorter path embeds in the larger capacity by adding
half the increase to every affected energy, so nonnegative savings are
also known by construction. This mapping need not work with standing
losses. Next, check throughput, conversion/standing losses and the free
weekly boundary, without comparing unlike battery cost definitions as
if the difference were a dispatch saving.

### Throughput cases · narrower price proposal to check after the baseline

Week003 and week004 passed with width $2.116881 and $1.872808.
Diagnostic decomposition (slack.py) places $2.07648 and $1.87129 in
voltage terms. Both peak in zero-based hour 160. In week003 a near-active
voltage 8.43e-7 pu from its face passed the 1e-6 multiplier proposal
screen. The resulting fit priced an upper voltage face at internal bus
364 with the opposite sign. Valid after paying support, but expensive:
$2.07222 of slack. Rescreening this hour at 1e-7 appeared to remove it.
After all first-pass bounds are saved, try this one alternative price
proposal at t=160 in each of the three throughput weeks. Retain originals
and gamma, re-evaluate exact Gram and device supports for the new price
vector, take the larger verified lower. No change to primal trajectories,
upper checks, admissible model, certificate tolerances or archived OPF.
This is a post-hoc improvement, not a claim of general tuning.

### Closeout

All 10 arms / 1,248 hours passed. Replayed lower receipts and reconstructed
totals for all 10 (overview --write-csv); repeated full upper calculation
for all three day cases only. Baseline proof hours sum to 611.42 seconds
of elapsed processing, excluding startup, summary, replay and follow-up.
Week005 original gap $2.107368. Hour-160 proposals improved 003/004/005
to $0.044633/$0.001770/$0.001445 with unchanged upper bounds. Replaying
refine produced identical evidence. See REPORT.md for exact comparisons,
archive locations and scope; verified all ten printed rows against stored
bounds. Test-only mock initially lacked study.lossy; fixed and reran.
28 certificate tests passed, Ruff lint/format clean, existing CVXPY import
warning about OpenMP; no IPOPT calls. Uncommitted. No claim that the
original floating point coordinates exactly satisfy the AC equations.
