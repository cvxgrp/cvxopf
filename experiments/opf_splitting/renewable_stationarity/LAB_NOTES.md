# Renewable disk stationarity · 2026-12-14

## Protocol before calculation

Does enforcing stationarity jointly on the two square lifts of the
renewable real/reactive capability disk tighten the existing global
AC brackets? Solver-free postprocessing on az-study 597057cf9 plus local
lab. Fourteen prior generator tests passed. Pin the generator
[book](../square_stationarity/evidence/witnesses.json) at
`7efa644a35abde8cdadd5b65f6a164a706b200b68bb6fb3e63e67973389794b4`
and recheck its device, margin and analytical input books. Use the
generator boundary rule throughout: small uniform primary, reference,
scaled and zero for sensitivity. All eight three-hour examples. One
set of 48 renewable device-hours shared across the four sources,
not 192 independent observations. Preserve prices, all other device
witnesses, physical upper bounds, network proofs and hourly flooring.

For \(i=P,Q\) the Lorentz dual \((a_i,b_i,d_i)\) has
\(u_i=a_i+b_i,\ v_i=a_i-b_i\), with \(u_i,v_i\ge0,\ u_iv_i\ge d_i^2\).
The shared multiplier \(\lambda\) prices \(R^2-z_P-z_Q\). Both lifted
residuals vanish at \(u_i=\lambda\). Keep both tails, the availability
multipliers and all unrelated coordinates fixed, including when
real availability is zero. All archived disk prices are positive.

1. Primary: archived \(\lambda\), set \(v_i=d_i^2/\lambda\).
2. Minimal control: same \(\lambda\), \(v_i=\max(v_i^{old},d_i^2/\lambda)\).
3. Balanced control: minimize \(\lambda R^2+(d_P^2+d_Q^2)/\lambda\)
   over the shared disk multiplier. Round \(\sqrt{d_P^2+d_Q^2}/R\)
   up to the 72-bit fractional grid, then compute both boundary
   witnesses rationally. Zero tails allow a zero multiplier.

Compare every rule against unchanged inputs, never choose by case.
Separate the nominal constant (including the disk intercept) and
stationarity charge effects. Check exact Lorentz feasibility, both
lifted residuals in both graphs, unchanged remaining residuals and
transfer charge, and physical replay with the original support boxes.
Report device shortfalls versus analytical controls, counts of gains
and losses, global relative widths and the remaining Case30 error.
No AC solve, new prices, model edits, or Arizona extrapolation.

## Preflight

Batch 001 directory absent. Ten tests passed, including tiny positive
multipliers, zero and signed tails, disk/square drift, and an interrupted
two-case synthetic run with configuration mismatch, resume and replay.
Ruff clean. Run all three rules on all saved cases, single process,
with immutable per-case results and an independent portable check.

## Batch 001 · first read

All 48 supports improved under boundary recovery, and improved again
when balancing the shared multiplier. Minimal changed 33 and tied 15.
Across distinct renewables the shortfall fell from 0.001607720 to
0.000877659 (boundary) and 0.000045795 (balanced). Of 0.000730061
gained at fixed price, only 0.000002980 came from the residual charge;
the rest was slack in the cone constants. Preliminary worst uniform
width 0.441722 → 0.388885 → 0.306679 ppm, Case30 ramp. Validate
directly from retained rational coordinates before drawing conclusions.

## Physical replay

The portable book passed replay: all 144 corrected renewable supports
and 96 reconstructed AC lower endpoints, including the original
hourly floors. All four sources and eight cases strictly improved
in the order old → minimal → boundary → balanced. An independent
rational check also reconstructed disk support, 32 baselines,
nominal and residual signs, and the Case30 breakdown. The analytical
bracket contributes 88.4% of the remaining uniform ramp width.
Storage accounts for 73.4% of the *additional* width on that example.

## Closeout

Post-hoc grouping by available real power: essentially all the extra
benefit from balancing the disk multiplier came from partial or zero
availability. Added this breakdown to replay, without changing the
rules or book. Small-uniform median width 0.068784 → 0.065055 →
0.057267 ppm (prior → boundary → balanced). Joint stationarity alone
with minimal change recovered just 0.19% of the renewable shortfall;
the balanced rule recovered 97.15%. See [report](REPORT.md).

101 tests passed across renewable and generator stationarity, margins,
device substitution, duals, transfer and the original certificate.
Includes malformed witnesses and direct portable replay with recovery,
two-charge evaluation and solves forbidden. Ruff lint/format and
whitespace checks clean. Existing CVXPY OpenMP import warning on this
machine. No solver calls or production edits. Batch 001 SHA-256:

- Setup `68ac414fc23eb340c54aa58af76d29001e48f803552321c39d92a7a7d4d13045`
- Summary `e1efc66b93490b12442575850760511206867799c70423cdece6bf5fa05b022e`
- [Portable witnesses](evidence/witnesses.json) `cff82e9c5d1dad5cef2fe7383e6efc782c77df5fbd3b5c71112e99c6f069e75f`
