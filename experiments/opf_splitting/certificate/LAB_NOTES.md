# AC endpoint dual recovery — 2026-12-12

Scope: eight three-hour unperturbed fixed-box endpoints in guard_001.
No new splitting, IPOPT, Arizona optimization or production changes.

Before numerical work: compare (a) historical active-row SVD + clip,
(b) actual restored multipliers from replaying the final loss-priced
tangent at its archived center and checking the physical endpoint,
(c) bounded least squares on the original rectangular AC Jacobian,
nonnegative inequality weights and complementarity residuals. Main
activity threshold 1e−4, with the previous 1e−5 and 1e−3 sensitivities.
Keep all signs and engineering-unit conversions explicit. Multipliers
are proposals, not bounds from the tangent (which is not a relaxation).

Test all witnesses with independent device minima and per-hour Hermitian
voltage blocks, charging any negative curvature to squared voltage bounds.
For a stronger dual search use a voltage-product semidefinite relaxation:
replace the edge cones with PSD completion including all branch products;
the AC outer-product assignment remains feasible. Keep the original device
constraints, including shedding. Compare its returned primal, spectrum,
and independently reconstructed lower bound. Focus on Case14: a gap
against the relaxation is not evidence of an improved AC dispatch.
No assumption of exact AC feasibility at finite tolerances. Assess
separately whether a conservative numerical enclosure is possible.

Use the local serial batch conventions with immutable per-case receipts,
setup and input hashes; replay missing cases after interruption, never
silently discard failed results. Initial existing stationarity tests 11/11.
Measure sparse verification on static Arizona topology separately and
label any surrogate coefficients. Do not infer end-to-end Arizona runtime.

## First pass

- 11/11 baseline tests; non-solving fake interruption repeated twice, resume
  preserved the first receipt and no duplicate terminal work. Test import
  corrected to use the experiment namespace. Single serial process.
- Exploratory fit-only check before running the retained matrix: signs materially
  improved the stationarity residual, not necessarily the bound.
- certificate_001 stopped at the first multiplier capture (Equality namespace),
  certificate_002 at first complex PSD-dual JSON serialization. Failure markers
  retained, no accepted cases. Fixed those issues only and restarted as
  certificate_003: eight exact endpoint replays, six Solved/two AlmostSolved.
  All fits returned. The first SDP search returned seven optimal_inaccurate
  and one SolverError (Case30 valley); these statuses are not certificates.
  Case14 estimated gaps decreased from 1.48/1.78% to 0.00103/0.00106%.
  The ramp SDP primal was actually more expensive than the AC point.
  Need better dual search and a verified lower evaluation. No SDP primal
  objective used as a lower bound. Preliminary Arizona results in ARIZONA.md.

## Price and curvature refinement plan after certificate_003

Check all eight with conditioned price proposals: restrict the price search
alone to no shedding (drop its large objective coefficient in that search),
rescale objective by 1/baseMVA. This search need not relax the original
problem. Its objective is not a lower bound. Recompute all device minima
including the full shedding option, and the spectral penalty independently.
Use the same assembly and settings otherwise. For Case14 the most negative
mode is concentrated on unloaded bus 7. No device there, nonzero voltage:
current must vanish. Test exact elimination of that voltage in the search
and restrict the spectral check to the same current nullspace. Compare
with the uneliminated control. The AC endpoint and economics stay fixed.

cert_prices_001: no returned price on any of the ten rescaled CLARABEL
searches. Existing tangent prices with current-nullspace projection alone
cut Case14 to 0.222/0.239%, still well above the first SDP price bounds.
Preserve failures. Next: maximize analytic dual support directly in a
growing subspace of voltage directions with inexpensive small PSD blocks.
Every proposal pays for negative curvature on the *full* space (or entire
physical current kernel). Start with four low modes per block and add up
to two per iteration, five proposals maximum. Frozen inactive faces are
only a search heuristic. Case14 with and without current elimination.
Retain the highest independently evaluated lower value, not the search's
objective. No changing primal model or solver tolerances.

cert_spectral_001 failed DCP checking before solution (mixed norm arguments);
cert_spectral_002 used equivalent epigraphs and added squared distance to
prior p,q (unit weights) and d (1e−6) in search only for unobserved modes.
On 7/8 at least one returned price proposal, Case9 valley failed. Case14
zero-current estimates 0.000715% and 0.000982%. Two tiny negative gaps
against accepted costs (not upper bounds) motivate a separate local AC
feasibility enclosure, not clamping.

Next: exact rational replay of device supports and an independently
checked factor residual for the voltage bound. Use the prepared binary64
admittance coefficients as data. For Case14 restrict V7 by current balance,
then add a nonnegative price r on the valid inequality
|V8−V7|² ≤ (P8²+Q8²)/(M |Y88| Vmin8)² (MW/MVAr). Charge the latter
quadratic to generator 8, minimize Q at the two box endpoints. A check
of r=0,3,10,50,1000 on the incumbent H suggested values around 5.
Test r=0,1,...,10 per hour, selecting on the independently checked bound.
No change to the physical problem. Aim to quantify, not round away, the gap.

cert_upper_001: four local Newton corrections with slightly inset faces,
then exact rational contraction, box, disk, branch and objective checks for
all eight; see UPPER.md. No optimization solve. cert_checked_001 recomputed
that check and the lower bounds with exact arithmetic on the stored
admittances. Best relative suboptimality bound (U−L)/L: 0.538/1.044 ppm
for Case14 (terminal-correction prices plus bus 7 and 8 identities).
Fitted signs alone rarely reduced the initial bound. See verify.py.

One final small price refinement: on at most 14 buses use the full voltage
basis rotated and scaled by the incumbent eigensystem rather than growing
from four directions. For Case14 take the previously found leaf prices,
use a voltage-block offset and approximate the generator's modified P
support locally and the modified Q support by the two extreme values.
Still evaluate with the exact independent verifier, including the full
shedding option. This is a post-hoc search, not a change to any AC constraint.
Do not use a full dense PSD cone at Arizona scale or extrapolate its cost.

## Final verification

cert_polish_001 (six small cases): all six returned prices. Case14
optimal on both, four optimal_inaccurate on Case9/Tree9. The independent
lower checker uses no solver-status rule. Case14 falls to 0.130270 and
0.105971 ppm. Case30 stays with the retained prices from the main study;
no large dense follow-up. The full-voltage price search is a small-case
control, not the proposed Arizona implementation.

Wrote [report](REPORT.md), [comparison](bounds.csv), and [portable
witnesses](witnesses.json). Serial non-solving replay rechecked every bound;
30 tests including solver/archive denial, corrupt data and centers, forced
bad spectral factors, formula checks, stationarity and network cases passed.
Ruff lint/format and git diff --check clean. A separate read-only algebra
review found no blocker, including the branch, terminal and contraction
signs. Raw solver receipts remain in ignored results; no IPOPT, splitting,
production edits or AZ OPF.

[AZ timing](ARIZONA.md): az_certificate_001 and az_gram_001 used real
static topology, illustrative p and q, 168 sequential blocks. The first
pass including shift searches took 3.122 s; a second exact dyadic sparse
Gram replay starting from saved shifts took 4.338 s (rounded). Neither
measures dual recovery or feasible-upper verification on the week.

### Local rerun notes

Use the one-thread environment in REPORT.md. The shortest independent
reproduction is the portable proof command. To reproduce the *search*
instead, historical guard_001 and its previous trust/adaptive inputs are
required. Use an isolated clean results area containing those inputs, not
an existing run directory. Run the following certificate modules in order
with the stated IDs; later readers use those names, not the failed runs:

    run certificate_003
    refine cert_prices_001
    spectral cert_spectral_002
    upper
    certify cert_checked_001
    polish cert_polish_001

evidence --assemble generates the two compact files only if absent.
Research search scripts check historical source/environment equivalence;
change of machine, checkout, versions or upstream receipts can require
readmission. Printed progress is per case. Ctrl-C between cases or within
a case: add --resume to the same run/refine/spectral/certify/polish
command with the same setup. A finished case (including failed solver
arms) is reused; an unfinished case is recomputed with a new attempt ID.
Single operator; no concurrent invocation on one output. The small
upper/Arizona checks are one-shot, not supervised jobs. No automatic
retry. For upper --check and AZ commands see the corresponding reports.
