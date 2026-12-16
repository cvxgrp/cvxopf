# Milestone 27 — Global optimality certificates for AC dispatch

**Revised draft · 2026-12-15.** Planning only. No implementation,
API approval, experiment, or change to solver or controller policy.

## 1. What could a better dispatch save?

After solving a continuous AC OPF, ask how much cheaper **any** feasible
dispatch could be, including one in a different basin. Return evidence
that can be checked without trusting the optimizer. For one identified
physical model with objective $f$ and global infimum $p^\star$, prove

$$
L \le p^\star \le f(\hat x) \le U, \qquad
0 \le f(\hat x)-p^\star \le U-L.
$$

Here $\hat x$ is an AC-feasible realization in a verified neighborhood
of a refined point. Report how far that neighborhood extends from the
input dispatch. A nonzero width certifies **global near-optimality** to
that precision. It is neither measured waste nor proof that the input
floating-point vector satisfies the equalities exactly. No uniqueness,
sensitivity, market-price or real-world accuracy claim.

The second objective is to **automate certification of the convex device
models inside a nonconvex AC network**. Use CVXPY's canonical form to
find device dual witnesses. Keep the check of what those witnesses prove
in physical units independent of how they were found. Test whether a new
combination of supported mathematical primitives can use both proofs
without a second device implementation. The lab results below establish
automatic witness recovery on selected graphs, not that stronger claim.

For example, the local Arizona study bracketed the value of changing
one battery's duration at 105.578045–105.594893 dollars over a week.
The useful output is the interval for a decision, even if some generator
setpoints are weakly identified. For two matched objectives, subtract
bounds as $[L_A-U_B,U_A-L_B]$. Never call a change of bid function alone
a dispatch benefit.

### Evidence and limits of transfer

- The [eight three-hour cases](../experiments/opf_splitting/certificate/REPORT.md)
  used native devices. The best gaps were below 0.272 ppm after several
  price searches and, for Case14, special topology arguments. Those
  searches are not a single default algorithm.
- The [Arizona checks](../experiments/opf_splitting/az_certificate/REPORT.md)
  covered three 24-hour and seven 168-hour problems on 730 buses.
  The largest first-pass width was 2.116881 dollars; an additional price fit in
  one hour of three cases brought all widths below five cents. These
  are instance results, not release thresholds. Each weekly bound covers
  one coupled horizon, not seven independent days.
- Arizona used an experiment-specific graph: per-unit bids, hourly
  generator bounds, rectangular battery P/Q boxes, extra angle and signed
  interface constraints. Later arms added individual energy states and
  used CVXOPF's lossy dynamics and throughput costs. That does **not**
  qualify the native storage disk, or make those modified builds eligible
  for a generic public certificate. Keep the original study read-only.
  Local lab files and ignored raw evidence are not package or CI inputs.
- [Automatic dual recovery](../experiments/opf_splitting/canonical_recovery/REPORT.md)
  recovered 396/396 device-hour duals, also after permutation.
  [Automatic decomposition](../experiments/opf_splitting/block_recovery/REPORT.md)
  matched isolated bounds in all eight combined graphs. These tests used
  supplied network prices; they did not recover the AC network dual.
- At fixed network prices, [ideal Week003](../experiments/opf_splitting/az_recovery/REPORT.md)
  and [lossy Weeks004–005](../experiments/opf_splitting/az_lossy_recovery/REPORT.md)
  closed 12/12 and 24/24 priced active-battery gaps exactly, respectively.
  The analytical LP was faster on the lossy weeks. The reason to pursue
  automatic recovery is reuse across device models, not a speed claim.

### Cost certification and dispatch reconstruction

**Never require lower-bound device minimizers to reproduce the AC
dispatch, even when the priced response is unique.** Pricing nodal
balance lets devices optimize independently. Their choices need not
clear the network. Only the upper proof must establish joint feasibility.

In the [Arizona price perturbation check](../experiments/opf_splitting/az_lossy_recovery/LAB_NOTES.md#2026-12-15-price-sensitivity-and-decentralized-dispatch),
battery #65 charged at 220.8 MW in the feasible AC schedule at hour 57.
Its unique independent optimum was idle. Lowering that hour's price by
$10^{-11}$ dollars/MWh made full charging (260 MW) optimal. At an
intervening tie, a continuum of optimal responses included 220.8 MW.
This demonstrates sensitivity, not a pricing error. A tight cost bound
does not select a decentralized dispatch.

## 2. Proposed user contract

An optional, standalone AC diagnostic, alongside the pattern of
`audit_socp_relaxation` in [socp_diagnostics.py](../src/cvxopf/socp_diagnostics.py).
No new network formulation, automatic second OPF, or change to the behavior of
`build.solve()`, `extract_results`, `ACCEPTED_SOLVER_STATUSES`, SOCP
initialization/recovery, hierarchical acceptance or numerical preparation.
In particular, a window bound says nothing about optimality of a rollout.

Proposed spelling, subject to owner review:

```python
build = build_opf(case, formulation="ac", capture_certificate_inputs=True)
build.solve()
cert = certify_ac_optimality(build, abs_tol=0.05)
checked = verify_ac_certificate(build, cert)
```

Use the same opt-in on `build_opf_multistep`. Default off: no snapshot
cost, graph changes or witness search on ordinary calls. Capture the
physical inputs at construction, not the numerical start. The diagnostic
reads the current primal once; it must not set values, invoke an OPF,
mutate solver evidence or replace the caller's result. Proposal work
(sparse fits, local Newton steps, optional device LPs) is explicit and
separate from verification. An unsolved build, failed solve, missing or
nonfinite required primal, or failed result extraction yields no claim
about the current dispatch. Preserve existing extraction errors, including
lossy simultaneous-operation diagnostics. Solver status alone proves nothing.

For opted-in builds, bind the candidate to a successful `build.solve()`
attempt. Invalidate the previous receipt on entry, **before** any start
preparation. Issue a new attempt ID with model and primal identities only
on normal return with an accepted status and complete finite primal.
Require a matching receipt at certification; stale CVXPY values after an
exception, edited leaves or a direct `build.prob.solve()` cannot establish
freshness. This bookkeeping must not change solve outcomes or invoke
extraction during the solve. Replay of a saved certificate uses its own
frozen candidate, not the latest receipt.

Return immutable, typed evidence, separate from the result dictionary:

- Identify the model, candidate, proof version, admitted capabilities and
  units. Include the actual witnesses or an explicit replayable payload,
  not just a success flag, digest or objective. Record proposals used,
  failed checks, limiting hour/device and cost of verification.
- Expose proposed nodal and inventory multipliers as diagnostic witnesses
  with signs, units and time indices. Distinguish the input candidate,
  the upper feasible enclosure and any lower-side device response. Never
  present the latter as a repaired dispatch or the multipliers as market
  prices, control signals or verified sensitivities.
- Report each verified side independently: two-sided, lower only, upper
  only, or inconclusive. Unsupported models and invalid evidence are
  distinct from an unsuccessful search. Give a reason. No bound from a
  failed side. Reject mixed identities or $L>U$ as invalid; never clip.
- Publish $L$ downward, $U$ upward, absolute width upward in objective
  units, and relative width $(U-L)/L$ upward only if $L>0$. Use exact
  endpoints, not rounded presentation values, for decisions. A tolerance
  is a user question, never an allowance on proof validity. Require all
  supplied finite nonnegative absolute/relative targets to hold; without
  targets give bounds only. Missing sides or an undefined requested
  relative measure cannot pass. Distinguish a verified but wide interval
  from a failed proof. Reserve exact global optimality for proven equality.
- Report an enclosure of deviation from the original candidate by physical
  channel, including voltage, generation, storage power and every energy
  boundary when present. A repaired solution is labeled as such. No result
  implies infeasibility, even if neither proof can be constructed.

## 3. Three layers in the package

### Physical model binding

Use one private, versioned, detached numerical description in
`src/cvxopf`, shared by proposal and verification. The authoritative
target for **both** bounds is the unscaled physical problem. Adopt the
[physical transfer convention](../experiments/opf_splitting/device_transfer/REPORT.md):
take normalized binary64 engineering inputs (including MW/MVAr limits,
MVA ratings, base MVA, cost coefficients, time series and interval length)
as exact. For admittances, per-step retention and reciprocal discharge
efficiency bind the actual prepared binary64 values. From there, unit
conversions, rating squares, products and integration are exact operations
or rigorously enclosed. Record this convention in the model version.

For example, a 30 MW bound on a 100 MVA base is exactly 30 MW in this
model. Multiplying the stored binary64 per-unit limit 0.30 by 100 in
exact arithmetic gives slightly less. Preserve the physical limit before
[conversion](../src/cvxopf/generator.py). Check the graph against the
declared construction rules; account for rounding in transferred bounds.
Do not silently use one convention for the lower proof and another for
the upper. Reject unexplained model differences.

- [problem.py](../src/cvxopf/problem.py) owns the public opt-in and
  dispatch. Capture after validation, identity alignment and component
  preparation, before the AC builder discards private information.
  Reuse [_admittance_preparation.py](../src/cvxopf/_admittance_preparation.py),
  [network.py](../src/cvxopf/network.py), the prepared component registry
  and the copy/guard patterns of `socp_problem._metadata` and
  `_socp_initialization.SOCPInitializer`. Neither the mutable
  `OPFBuild.data` nor extracted results alone describe the entire model.
- Bind base MVA, ordered external/internal identity maps, branch row and
  terminal orientation, shunts, taps, phase shifts, status, reference,
  voltage bounds, actual options and active ratings, horizon, interval
  length, aligned device parameters, costs and all coupling/boundary rules.
  Distinguish physical identity from assembly, solver and proposal metadata.
  Represent single-step as $T=1$, retain both endpoints, and normalize
  time-first results vs. time-last leaves or stepwise lists explicitly.
- Guard the original problem, objective, constraints, parameters and
  relevant leaves against replacement or mutation. Refuse unsupported
  caller coupling, unregistered contributions and changed model data.
  Freeze an immutable candidate copy with the evidence. Re-solving may
  change the candidate, not the model; replay checks the saved candidate
  and must never label it as the new solve. Fail closed on mismatched
  dimensions, orders, stale identities, missing hours or unknown versions.
- Device modules own semantics. Use the existing closed component
  registry to enumerate coverage. A new component
  must be explicitly admitted before certification. Do not duplicate device
  builders or turn this into a plugin interface. No imports from experiments
  or tests, no dependency on Arizona's files, no mandatory SDP solver.

### Witness generation

At proposed network prices, canonicalize the **convex device support
problems**, not the full AC DNLP. Reuse registered device expressions
in detached graphs. Keep the map from physical inputs, exported P/Q
and costs to canonical rows, columns, auxiliaries and cones. Recover
multipliers automatically on recognized blocks; keep analytical
calculations as references and fallbacks. Numerical fits or device LPs
may also propose witnesses. Record which path actually supplied each
term. An unsupported graph layout can fall back on an admitted physical
method; an unsupported physical model cannot.

### Independent verification

Small private checkers consume the bound model and witnesses. They
recompute the physical supports and the upper enclosure without running
the proposer. The public diagnostic assembles their results. A new
search method need not change the checker; a new device representation
needs a verified physical mapping before its bounds can count.

## 4. Two independent proofs

### A global lower bound

Use weak duality, not a stationarity tolerance. Index intervals by
$t=0,\ldots,T-1$. Let $M$ be base MVA, $\delta$ hours per interval,
$Y$ the bus admittance matrix and $v_t$ the complex bus voltage vector.
Price the MW/MVAr balance **network injection plus demand minus supply**,
with $p_t,q_t\in\mathbf{R}^n$ per unit of energy at the $n$ buses.
Include $\delta$ exactly once in all rate terms. The voltage contribution
is $v_t^H H_t v_t$, where

$$
 H_t=\delta M\,\mathrm{Herm}(\mathrm{diag}(p_t+iq_t)Y),\qquad
 \mathrm{Herm}(A)=(A+A^H)/2.
$$

Fit candidate prices from the AC Jacobian, interior generation costs
and plausible active faces. Any finite prices may be proposed, including
inaccurate ones. Check $H_t+\mathrm{diag}(d_t)\succeq 0$ for signed
voltage multipliers **including repair**: subtract a sparse dyadic
$BB^H$, then raise the diagonal enough to make the exact Hermitian
residual diagonally dominant with nonnegative diagonal. Round off-diagonal
magnitudes up. Charge the *final* signed support once:

$$
 -\sum_i\max\{d_{it}\underline V_i^2,d_{it}\overline V_i^2\}.
$$

This bounds the original voltage contribution from below. A floating
Cholesky success or small negative eigenvalue is not a proof. Initially
assign zero multipliers to enforced thermal limits (a valid relaxation
on this side only). Keep all physical limits for the upper proof.

Add priced demand and verified infima of the remaining device terms.
For example minimize $\delta(f_g(P)-p_{it}P-q_{it}Q)$ over generator
boxes using MW, MVAr and the actual polynomial rate, including constants.
Respect unavailable units and fixed coordinates according to the bound
model. Never substitute the objective of a price-search LP, an SDP/SOCP
primal, or the reported local objective.

#### Transferring a canonical device witness

For an admitted device or block, show that **every** physical dispatch
has a representative $x$ in a justified box $\mathcal B$ with
$A_*x+b_*\in\mathcal K$ and priced cost $-w_*^Tx$. Include cost,
exports and any auxiliary coordinates. The stars denote physical
coefficients, not rounded canonical data. For $\eta\in\mathcal K^*$,
let $r_*=A_*^T\eta+w_*$. Since $\eta^T(A_*x+b_*)\ge0$, a valid
device lower bound is

$$
 L_{\rm dev}=-b_*^T\eta-\sigma_{\mathcal B}(r_*),\qquad
 \sigma_{\mathcal B}(r)=\sup_{x\in\mathcal B}r^Tx.
$$

Check cone membership and bound the residual support from above. Even
exact stationarity on the emitted graph can leave a physical residual.
If the mapping or a finite correction cannot be proved, use a verified
analytical fallback or withhold that side. Do not count a joint device
bound alongside its individual terms. In particular, use either a
coupled inventory bound **including** endpoints or the following
recurrence decomposition, never both.

#### Native storage reference

For a storage device with charge $C_t$, discharge $D_t$ in MW and
inventory $E_t$ in MWh, add

$$
 \sum_{t=0}^{T-1}\gamma_t
 (E_{t+1}-\rho E_t+\delta(\beta D_t-\alpha C_t)).
$$

For [lossy storage](../src/cvxopf/storage_lossy.py), use per-step
retention $\rho$, charge efficiency $\alpha$ and reciprocal discharge
efficiency $\beta$. At bus $i$, minimize the priced power term

$$
 \delta\big(w(C_t+D_t)-p_{it}(D_t-C_t)-q_{it}Q_t
                  +\gamma_t(\beta D_t-\alpha C_t)\big)
$$

over $C_t,D_t\ge0$ and the **native** inverter disk
$(D_t-C_t)^2+Q_t^2\le S^2$. Do not impose gross power caps or
complementarity. At fixed net power the slope for increasing both
gross powers equally is $\delta(2w+(\beta-\alpha)\gamma_t)$.
If negative, the relaxed power infimum is unbounded below; decline
that proposal. Otherwise a zero-overlap minimizer exists, including
at zero slope. Taking the better charge or discharge direction gives

$$
 m_t=\max\{0,\ p_{it}-\beta\gamma_t-w,\ \alpha\gamma_t-p_{it}-w\},
 \qquad L_t^{\rm power}=-\delta S\sqrt{q_{it}^2+m_t^2}.
$$

Round the norm upward for a lower bound. For
[ideal storage](../src/cvxopf/storage.py), use signed injection $b_t$
and cycling rate $w|b_t|$ directly. With $\rho=\alpha=\beta=1$ the
same formula uses $m_t=\max\{0,|p_{it}-\gamma_t|-w\}$. This reference
prices the joint disk, not independent real and reactive boxes.

For capacity $K$, interior inventories contribute
$K\sum_{t=1}^{T-1}\min(0,\gamma_{t-1}-\rho\gamma_t)$.
Fixed endpoints contribute $\gamma_{T-1}E_T-\rho\gamma_0 E_0$;
minimize over any free endpoint with its actual terminal constraints
and once-only cost. A shared free cyclic endpoint instead contributes
$K\min(0,\gamma_{T-1}-\rho\gamma_0)$ per device. This is how a sum of
hourly network bounds becomes a bound on a *coupled* optimum.

### A feasible upper bound

Construct a nearby realization without altering the archived point.
Fix an exactly consistent inventory and device path, including initial,
intermediate and terminal states. Check all device constraints and
costs; give no upper bound if repairing a path breaks one. Verify each
hour separately only after fixing every cross-time decision, including
any flexible consumption schedule, and checking the joint constraints.
Hourly balancing controls must not change those decisions. Never repair
one interval independently without rechecking the whole affected path.

For each lossy device, reconstruct one-direction operation from the
chosen inventory path. With $s_t=(E_{t+1}-\rho E_t)/\delta$, take
$C_t=\max(s_t,0)/\alpha$ and $D_t=\max(-s_t,0)/\beta$. Use these
gross powers for the disk, injections, throughput cost and deviation
checks. Verify the repaired witness itself, including the existing
`storage_lossy.SPLIT_TOLERANCE_MW` test on $\min(C_t,D_t)$, at every
device and interval. Withhold the upper bound if repair or this check
fails. This restriction on the witness does not narrow the continuous
feasible set used for the global lower bound.

Use rectangular voltages, fix reference angle with the correct real
sign and select independent balancing controls. Move near-binding
inequalities inward where allowed. Newton refinement and a numerical
approximate inverse are proposals only. For the resulting square
equations $F(x)=0$, center $x_0$ and approximate inverse $B$, verify
that $u\mapsto u-F(x_0+Bu)$ maps a closed ball into itself and is a
contraction. Bound the residual, inverse defect and Jacobian variation
over the ball, with checked arithmetic. Enclose the solution, prove
all remaining inequalities throughout that enclosure, and bound the
physical objective from above, including each terminal term only once.

Check both ends of each enabled branch against its own finite positive
rating, devices and voltage limits at every time. Respect each build's
actual modeled constraints; do not import Arizona-only rows. A bound on
nodal residuals or a successful Newton step alone is insufficient. Use
rational or rigorously outward arithmetic for both proofs, including
conversion and reductions; check integer overflow before accelerated
operations. On a singular slice, resource limit or failed enclosure,
retain any independently checked side. No partial horizon counts as a
complete proof.

## 5. Delivery sequence and acceptance gates

This is the shared delivery order for M27 and the
[M28 contributor toolkit](milestone-28-device-development-and-qualification.md#4-delivery-and-acceptance).
Review and commit each stage separately within its PR. The PR numbers
below indicate sequence, not GitHub issue numbers.

| PR | Stages in order | What the PR must demonstrate |
|---|---|---|
| 1 — Certificate foundations | M27a → M27b | Both bounds and independent replay on the initial AC models, using analytical device terms. |
| 2 — Device extensibility and qualification | M28a → M27c.1 → M28b → M28c → M27c.2 → M28d | Qualify existing devices, freeze the generic proof rules, then demonstrate ordinary onboarding and both proofs on the same new device. |
| 3 — Native storage and first public certificate release | M27d | Qualify ideal, lossy and mixed storage. Review the standalone API and pass the [release gates](#6-what-must-pass-before-release) before exporting it. |

Keep certificate interfaces private through PRs 1 and 2. M28d exercises
them from the development checkout; the package never depends on the CLI.
M27e and M27f are follow-up work outside these three PRs.

### M27a — Physical snapshot, candidate identity, arithmetic and replay

Define model and witness versions, units, coverage and failure results.
Prove the scalar, complex-matrix and existence primitives against small
independent exact references. Bind the complete primal, including the
lifted branch-terminal leaves published through `build.expressions` in
[ac_problem.py](../src/cvxopf/ac_problem.py). Test stale-data refusal,
a failed solve after success, and saved replay before adding price search.

### M27b — Network lower and upper proofs

Admit connected AC networks with one reference, strictly positive
voltage bounds, zero sparsity threshold, no voltage-setpoint equality,
no custom coupling and no numerical preparation. Start with fixed demand
(MATPOWER or explicit) and online convex polynomial generators through
degree two. Use analytical device terms. Demonstrate both sides with
non-unit base and interval, transformer, shunt, per-end thermal and
disabled-limit controls. Cover native `build_opf` and vectorized horizons,
including a matched one-interval pair. The single-step builder's internal
`stepwise` tag does not admit explicit stepwise multistep builds.

### M27c — Automatic CVXPY device-dual recovery and physical transfer

#### M27c.1 — Qualify and freeze the generic rules

After M28a establishes qualification checks on existing components,
use those components and independent primitive controls for this stage.
Hold M27b's network witnesses and upper bound fixed. Recover device
duals from isolated and combined canonical graphs, including automatic
block decomposition. Compare verified physical contributions and AC
bounds with the analytical reference. Exercise row/column permutations,
nonzero physical transfer corrections, unsupported layouts and fallback.
Require the automatic path itself to pass on declared fixtures; report
fallbacks separately. Replay without search or dependence on CVXPY's
live internal ordering. This slice does not expand public model admission.

Before M28b starts, qualify the generic upper-witness repair operations
for boxes and affine equalities as well as the lower-bound rules. Record
the reviewed revision as the baseline for measuring extension work.
Do not implement the flexible load to develop these rules.

#### M27c.2 — Extensibility gate: a held-out flexible load

After M28b generates the wiring and M28c verifies ordinary operation on
all four networks, reuse the [shared flexible-load fixture](milestone-28-device-development-and-qualification.md#3-shared-flexible-load-fixture)
and its independent controls in tests without invoking the CLI.
Use its affine P/Q exports, box, horizon energy equality and
quadratic preference cost as a new combination of primitives. Allow
declarative identity, unit and domain metadata and independent reference
tests. Record every change needed beyond the ordinary device implementation.

Separate **ordinary registration** from **certificate admission**. M27c.2
may append a scoped test-only `ComponentRequest` where
[AC preparation](../src/cvxopf/_admittance_preparation.py) obtains the
registry requests, before component preparation and model capture. Use the
real AC builder, assembly and solve. Do not patch the checker or add terms
after assembly. Admit the device for testing through the same coverage
rules as other devices. M28d repeats this gate through the generated public
wiring, without request injection. Neither route adds a production plugin.

- **Lower.** Canonicalize the actual joint device contribution with CVXPY.
  Recover multipliers including the energy equality and lifted cost
  coordinates without supplying the energy price. Verify physical transfer
  including representative bounds and rounding. Check all M28 price
  controls, including the time-asymmetric pair, both in isolation and
  in a combined graph with independently accounted companion terms.
  A fallback, three uncoupled interval problems or a hand-coded support
  function cannot pass this gate.
- **Upper construction.** On a separate small vectorized AC fixture with
  this load, construct the upper witness automatically from the actual
  accepted AC candidate. Require a repair control with a nonzero energy
  residual in physical arithmetic. If the candidate happens to balance
  exactly, perturb only a working copy for this additional repair test;
  never edit the frozen candidate or its receipt. Use previously qualified
  generic box and affine-equality operations. No load-specific repair,
  precomputed schedule or reuse of M27b's upper bound. Analytical
  schedules are reference values only.
- **Both sides.** Independently check the repaired schedule against all
  bounds and the exact per-device energy requirement, then check both
  injection channels, integrated cost, deviation from the candidate and
  the AC enclosure for that schedule. Require fresh, informative two-sided
  evidence for the augmented model and replay without search or repair.
  Freeze tightness targets before testing. Do not require the priced
  minimizer to equal the feasible schedule.
- **Negative controls.** Drop the energy row, reverse the reactive sign,
  change a preferred value or present an upper schedule with the wrong
  energy. Reject inconsistent evidence. Remove only certificate admission:
  the ordinary OPF must still include the same load, constraints, injections
  and cost and solve unchanged. Certification must report unsupported
  coverage rather than omit the load.

No device-specific dual derivation, canonical index map, parallel physical
builder, verifier branch or network change is allowed. If a generic rule
is missing, record the failed extension and qualify that rule separately
before repeating the test. An unrecognized physical model remains
unsupported. Passing this example does not establish arbitrary DCP support.

### M27d — Native ideal and lossy intertemporal storage

Start after M28d repeats the M27c.2 gate through the generated wiring.
Add ideal, then lossy, then mixed fleets with fixed initial states and
free or equality-constrained finishes. Recover inventory multipliers
without supplying them. Compare the resulting bounds with the disk
reference and an independent small joint-horizon control. Include
colocated devices with distinct IDs, non-unit intervals,
reactive-only and mixed P/Q operation, full/empty intermediate states,
standing losses, asymmetric efficiencies, and positive, zero and negative
overlap slopes. Verify coupling and endpoint accounting exactly once.
Keep the existing lossy split diagnostic unchanged. Require the
price-response regression below.

### M27e — Remaining device families and boundary policies

Qualify nondispatchable generation, shedding and remaining terminal
policies separately. Include availability/disk intersection, joint P/Q
relief, eligibility, value of lost load and once-only penalties. Revisit
the eight lab cases here. Free cyclic support depends on approved
[M26](milestone-26-free-cyclic-storage.md) semantics; equal endpoint
values alone do not establish a free cyclic policy. Defer HVDC,
piecewise-linear costs, offline generators, setpoint constraints,
islands, explicit stepwise multistep assembly and prepared paths until
individually qualified. For prepared paths use restored physical
coordinates and the original model, never transformed objectives.

### M27f — Tightness, scalability and performance

Consider terminal-flow multipliers with their support cost, alternative
price proposals and justified topology reductions. Do not hard-code
Case14 buses or assume near-zero injection means exact zero. Record every
tried rule separately from the best interval. Measure graph construction,
proposal, verification and replay time and peak memory by horizon and
proof side. Process one network block at a time; bound dense per-hour
inverse work and report limits. No dense all-horizon inverse. Reproducing
Arizona requires a separately reviewed adapter or native equivalence;
no special-case Arizona branch in the package.

Everything outside an admitted combination is explicitly unsupported.
No general global solver, branch-and-bound, infeasibility certificate,
changes to the device/network DCP boundary, new solver defaults, arbitrary
CVXPY graph interpretation, or guarantee of a useful gap on every instance.

## 6. What must pass before release?

- **Soundness before tightness.** Independently derive optima or enclosures
  on tiny cases. Verify that known feasible costs dominate every lower
  bound, known optima fall inside valid intervals, and deliberately poor
  candidates can give valid wide intervals. Compare sparse against dense
  exact residual checks, signed support and repair, including indefinite
  proposals. Require a genuinely informative two-sided result on each
  advertised model family; freeze the fixtures and quantitative accuracy
  targets before qualification, not from the best returned proposals.
- **Physical transfer.** Include an active 30 MW limit on a 100 MVA
  base and an inexact rating reciprocal. Check both proofs against the
  same engineering limits. Include an emitted stationary witness with
  a nonzero physical residual; reject an overstated bound that omits
  its necessary correction. Test missing and double-counted terms.
- **Extensibility.** Require the M27c.2 flexible-load gate and its M28d
  repeat through generated wiring. Review the incremental changes for
  both proofs against the M27c.1 baseline. The test-only device must not
  appear in the public registry or require the M28 tool at runtime.
- **Price response.** Use a small redistributable battery fixture with
  a near tie, an exact tie and a distinct feasible upper dispatch. Show
  that a small price perturbation can switch the unique response while
  barely changing the priced value. Check each lower bound at its own
  prices and the upper proof independently. Neither device-response
  equality with the AC schedule nor equality of supporting multipliers
  is an acceptance criterion. Do check the upper witness's deviation
  from the frozen candidate.
- **Reject false positives.** Perturb a coefficient, time index, device
  mapping, branch direction, multiplier, Gram column, domain, price sign,
  recurrence, endpoint or upper witness. Recompute claims, rejecting
  inconsistent evidence; a different valid witness may give a different
  bound. Exercise nonfinite data, stale parameters, changed problems,
  negative/zero costs, crossed bounds, and one failed hour or proof side.
  Test success followed by a solver exception leaving the old primal:
  fresh certification must fail while the saved certificate still replays.
  Reject a repaired witness with material simultaneous operation even
  when the input passed extraction; test both signs of $s_t$ and zero.
- **Replay.** From the bound model and retained witness, recompute all
  claims without fitting prices, recovering duals or calling a device
  or network optimizer. Rebuild and rigorously check any transient
  inverse; never trust a saved norm.
  Carry the refined center, controls and enclosure data needed for that
  check. Keep a small redistributable fixture in CI independent of local
  runs; owner-data replay is optional, missing is not verified.
- **Compatibility.** Confirm capture off/on leaves original builds,
  solutions, preparation, starts, extraction, errors and all non-AC paths
  unchanged. Test repeated calls, immutability, clear failure reasons,
  installed-package imports, and a documented example interpreting both
  a useful gap and an inconclusive result. Run focused and full project
  checks (including dev and notebook extras), lint, typing and diff checks
  at implementation time.

**Owner decisions before implementation:** first-release scope, opt-in
capture and public API, witness portability versus size, and quantitative
fixture gates. The milestone number is proposed; roadmap indexes and
implementation remain unchanged.
