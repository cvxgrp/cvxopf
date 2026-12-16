# Device dualization · 2026-12-12

## Before solving

Question: can the same CVXPY support-function transform consume the actual
AC component graphs, including storage's horizon constraints, without
device-specific conjugate code? Secondary: can we recover checkable dual
witnesses in the generated cone representation?

- Checkout az-study at 597057cf9 plus the local splitting lab. No changes
  to the physical model, library, plan, historical archives or AC solves.
  Five baseline tests passed (Arizona supports and interruption).
- Ten deterministic, purpose-built probes: three generator price regimes,
  ideal and lossy storage each with fixed and free finishes, a colocated
  portfolio, and two hourly zero-Q cases using the Arizona support code.
  Use native vectorized AC bindings, base 64 MVA (exact inverse), no
  voltage control. Sign: positive export; prices multiply MW/MVAr and
  duration. Include fixed bid intercepts and non-unit intervals.
- Compare direct priced minimization and an epigraph of cp.suppfunc with
  pinned *variable* direction against independent analytical optima.
  Avoid atom.value: this version rounds directions and solves the primal.
  Freeze bound Parameters for the lift. Compare total contributions, not
  possibly nonunique coordinates. Require optimal and absolute error <=
  1e-5 objective units on these small probes; record nonacceptance as is.
- Also test CVXPY's conic dual with a uniform 1e-7 interior margin on
  nonnegative entries and SOC heads, then rational elimination to restore
  stationarity. Check the unmodified cone problem exactly. Target no
  overshoot and <= 1e-4 absolute shortfall relative to the reference.
  Any failed proposal is inconclusive. No inference that canonicalization
  is generally exact, that arbitrary DCP graphs work, or that an AC
  optimum has been certified by this experiment.
- CLARABEL, tolerances 1e-10 for feasibility and both gaps, 200 iterations,
  one thread. Small in-process experiment: save each probe independently
  with existing immutable lab publication; interrupted probes can restart.
  No process scheduler, automatic retuning, or performance claims.

## Batch 001 · outcome

- All ten probes passed both tests as declared. Direct and support
  problems: 20/20 optimal; maximum absolute errors 1.05e-9 and
  2.05e-7 or less. The sign-adjusted support value exceeded the
  analytical minimum in 9/10. Do not treat it as a safe lower bound.
- Margin experiment: 2 optimal, 8 optimal_inaccurate. All ten proposals
  failed exact stationarity before correction; all ten passed exact
  stationarity and membership after correction. Worst shortfall
  2.3321845e-5 (mixed, reference -171). No retries or tuning.
- The solver-free [replay](evidence/replay.py) rebuilt all ten graph
  identities and checked scalar rational sums, cone tests, and bounds.
  The compact record matched the raw batch. Archive verification passed;
  22 focused and Arizona support tests passed, with the existing macOS
  OpenMP import warning. Ruff check and formatting passed.
- Raw directory: ../results/device_dual_001/ (ignored).
  Summary SHA-256: 5dd68dad72ff42b5740e4af7e59d928d4d52e89e136238f2cc40b70918afef67.
  Compact witness file SHA-256: a3a60a5210d8e6ae5af9ffac5adcdf43be8481b382b3ae7f7ebda93b823face1.
- [Report](REPORT.md) contains controls and replay commands. Proof scope:
  the emitted cone programs at these prices, not a generic transfer
  theorem for original physical devices. Next investigate one-way
  physical-to-lift inclusion, especially scale/efficiency rounding.
