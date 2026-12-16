# Physical device transfer · 2026-12-12

## Before solving

Base az-study 597057cf9 + local splitting lab. Baseline: 22 device dual
and Arizona support tests passed. All work here and ../results/. No
production change, OPF, network prices, AD or new Arizona computation.

Test: can an approximate conic dual from the native AC device graphs
give a verified bound on priced cost in **engineering units**, without
dense stationarity repair? On representative lifts cover every physical
dispatch, including simultaneous charge/discharge. Check the sparse
canonical rows against the exact physical lift. Pay for stationarity and
coefficient errors separately with outward support bounds. No claim for
arbitrary CVXPY atoms or unverified coordinate domains.

- Repeat the ten previous fixture definitions and check their graph
  hashes against the compact prior record. Fresh dual proposals in this
  batch. Add a 100 MVA quadratic bid with awkward boxes, ideal and lossy
  free storage at noninteger rating, a four-period colocated portfolio,
  and 24/168-hour lossy storage with alternating prices, half-full endpoints,
  full/empty interior boundaries and active P/Q disks.
- Interpret binary64 input values as exact, including native prepared
  retention and reciprocal discharge efficiency. All further products,
  price timing, rating squares and MW-to-pu ratios exact for proof.
  Use independent analytic optima. No tolerance on bound direction.
- CLARABEL as before (one thread, 200 iterations, feasibility and both
  gap tolerances 1e-10). One 1e-7 margin proposal per fixture. Check
  exact cone membership; if necessary move orthant entries and SOC heads
  outward explicitly. No retries. Solver status is evidence, not proof.
  Run the old exact stationarity repair on the same raw proposals up to
  100 columns only. Record cone-only result apart from physical transfer.
- Score sparse physical shortfall <= 1e-4 total for small probes,
  <= T * 1e-4 for 24 and 168 hours (same allowance per hour).
  Failure to verify is inconclusive; valid wide bounds remain visible.
  Compare against exact reference, not numerical dispatch equality.
  Record graph, solver, transfer and check times separately. Measure peak
  traced allocation during a separate verification pass, not process RSS.
- Serial in-process study. Publish setup, each result, then summary
  immutably. Ctrl-C + resume reuses finished work and repeats only an
  unpublished probe. Verify receipts without optimization. Test interrupted
  publication, altered input/evidence, cone validity and coefficient drift.
  Fresh solves are cheap and bounded, no subprocess or long-job scheduler.

## Preflight

- Non-solving checks discovered the required empty generator collection
  and a pytest namespace import issue; corrected both before solving.
  All 42 tests passed, including two interruptions immediately after
  publication, no-credit solver errors, stale proof and configuration
  rejection, deficient cone coordinates and artificial inward rounding.
- Original ten graph identities matched. Physical-vs-emitted coefficient
  differences by new probe: 25, 6, 12, 37, 0, 0. Independent algebra
  review checked the alternating-cycle references and simultaneous-power
  boxes. Reference prices use interval lengths explicitly.
- Archive device_transfer_001 absent. No source-bound OPF involved.

## Batch 001 · completed

- All 16 sparse checks and all 14 admitted dense controls passed in one
  serial batch. No retries or policy changes. Four optimal and twelve
  optimal_inaccurate margin solves. Both long multipliers required cone
  correction. Only lossy100 paid a positive coefficient-transfer charge.
- The weekly shortfall was 0.0002464081 vs the 0.0168 limit. Independent
  closed-form review confirmed both long references and charge bookkeeping.
  Median ratio dense/sparse including mapping: 5.24 on the small cases.
  [Report](REPORT.md) contains all gaps, timings, proof and replay steps.
- Full verification, separate compact replay against the physical rows
  and raw-to-compact comparison passed. 44 tests passed, including refusal
  of a tighter weekly claim still below the known optimum. Ruff and
  formatting passed. Existing macOS CVXPY/OpenMP import warning observed;
  neither IPOPT nor CVXOPT was used for solving.
- Ignored batch summary SHA-256:
  bee47f309ca6c9202c593da176fff3ab556527d3397169ff9cbc89dad4800763.
  Compact witness SHA-256:
  d2e28331b69f9fce6c6ced19d8db2848cc770fbb0826e7a2672bde85f018438c.
