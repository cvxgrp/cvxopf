# Nearby AC-feasible upper bounds (2026-12-12)

This experiment checks existence of a feasible point near each of the eight
fixed guard endpoints. It does **not** assert exact feasibility of a saved
floating-point iterate, uniqueness, or optimality. No OPF, splitting, or
IPOPT solves. Full active and reactive demand is served; setting all shedding
fractions to zero yields a feasible choice even when shedding is allowed.

From the repository root, replay the retained witnesses:

```sh
uv run --offline --no-sync --extra dev --cache-dir experiments/opf_splitting/results/uv-cache \
  env OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 \
  python -B -m experiments.opf_splitting.certificate.upper --check
```

Omit `--check` only to generate a new, previously absent
`results/cert_upper_001`. The module admits exactly the inputs and fixture
hashes of `certificate_003/setup.json` and the last accepted candidate of
each `guard_001/*_-1_fixed.json`. Each per-case receipt stores center,
integer inverse numerators, hashes, costs, and check summaries. Replay
reconstructs all checks directly without refitting the center or inverse.

## Construction and check

Use rectangular voltages scaled by base MVA and physical device powers.
Four minimum-norm Newton steps target the equalities and the initial faces
within 1e-5 of binding (inset 1e-8 in scaled coordinates). Early trials
found that forcing a renewable's equal-rated active-power and apparent-power
faces simultaneously drove its reactive output towards zero. Drop the
redundant active face **only during refinement**; check both afterwards.
Round a pseudoinverse of the equality Jacobian to multiples of 2^-48.
Neither the Newton iterates nor the accuracy of this inverse are assumed.

For this check the fixture values, generated Ybus and branch admittances,
and center are the exact rational values of their binary64 entries.
This is a claim for **those matrices**, not an enclosure of rounding in
their construction from line data. Independent rational arithmetic rebuilds
the equality residual F and its Jacobian J, including
z times conjugate(Ybus z) divided by base MVA, device injections, load,
reference imaginary voltage, terminal energy and zero-availability P.
The stored right-inverse candidate B is checked with integer products.

For center x use the fixed-point map T(u) = u - F(x + Bu) in the infinity
norm ball of radius r = max(1e-16, 2 ‖F(x)‖∞). Set β = ‖B‖∞ and let M
be the maximum absolute row sum of Ybus, bounding each complex magnitude
by the sum of absolute real and imaginary parts. On the ball,

```
‖DT(u)‖∞ ≤ q = ‖I - J(x)B‖∞ + 4 M β² r / baseMVA.
```

Only nodal power has a quadratic remainder. Its derivative variation is a
sum of two bilinear products, each with two rectangular-to-complex norm
factors of √2. The strict rational test ‖F(x)‖∞ + qr < r implies both
contraction and invariance, hence an exact equality root within coordinate
distance e = βr of x. No claim is made about other slices or other roots.

For the entire enclosing box, complex displacement is at most 2e.
Check voltage annuli and positive reference, P/Q boxes, renewable availability
(fixed-zero entries enforced by F), and device disks. Terminal-flow magnitude
changes by at most 4e times maximum per-unit voltage times the terminal's
absolute admittance row sum, by expanding the difference of two products.
Check both ends against each individual rating. With one-hour steps the ideal
battery energy is 20 minus cumulative injected power, with margin (t+1)e
at zero-based step t; the equality enforces 18 MWh at the end. Upper-bound
each convex generator cost at the worse endpoint of its P interval and
battery aging by its weight times the sum of |b| + e.

## Results

All eight passed, including replay. On case14 ramp, zeroing the inverse or
adding 1 to the first scaled real voltage separately failed the contraction
test, without changing saved data. The largest movement to a new center was
2.511e-5 or less, the largest verified center-to-root radius below 1.406e-11,
and the largest contraction bound below 8.64e-10. The archived audit cost
and exact feasible upper differ by less than 0.000125 in every case. These
are objective units, not relative errors.

| Fixture | Archived audit cost (rounded) | Feasible upper (rounded upward) |
|---|---:|---:|
| case9 ramp | 14977.47765044 | 14977.47775423 |
| case9 valley | 14989.03762218 | 14989.03767870 |
| tree9 ramp | 15206.33188543 | 15206.33189406 |
| tree9 valley | 15212.27943498 | 15212.27955928 |
| case14 ramp | 21937.02498685 | 21937.02500753 |
| case14 valley | 22005.06399569 | 22005.06402470 |
| case30 ramp | 1520.73478327 | 1520.73480863 |
| case30 valley | 1509.78938680 | 1509.78939494 |

Use the receipt's `exact_upper` fraction or outward-rounded `upper` for
comparisons. Only a separate valid lower bound for the same data and model
can turn this evidence into an optimality gap.
