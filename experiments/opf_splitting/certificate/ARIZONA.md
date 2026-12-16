# Cost of checking the voltage matrices on Arizona

On this machine, assembling and checking **168 hourly blocks took 3.122 s**
on one thread. This measures a numerical kernel on the GridSFM network.
The inputs are illustrative multipliers, not duals from an Arizona OPF.
There is no Arizona optimality certificate, dispatch or gap estimate here.

## Measurements

The static 100 MVA model has 730 buses and 1,356 branches. Each complex
Hermitian voltage block has order 730 and 2,440 stored entries. Its lower
factor had 2,112 entries including the diagonal. Blocks were processed
sequentially, not as one dense week. The table sums measured prefix times
in seconds; verification is **inside** search, not an extra cost.

| Blocks | Assembly | Search incl. verification | Of which verification | Total |
|---:|---:|---:|---:|---:|
| 1 | 0.0026 | 0.0302 | 0.0036 | 0.0328 |
| 3 | 0.0041 | 0.0880 | 0.0086 | 0.0921 |
| 24 | 0.0126 | 0.4753 | 0.0425 | 0.4879 |
| 72 | 0.0312 | 1.3204 | 0.1192 | 1.3517 |
| 168 | 0.0689 | 3.0531 | 0.2705 | 3.1220 |

Across all 168 blocks, median search plus verification took 18.02 ms.
On the six paired blocks (indices 0, 1, 2, 23, 83, 167), the corresponding
median was 24.23 ms vs 117.94 ms for dense conversion and NumPy's complete
Hermitian spectrum without eigenvectors. The median of paired dense/sparse
ratios was 5.20. This single pass includes cold calls and machine-load
variation. It does not benchmark a specialized extremal eigensolver.

## What was checked

[arizona.py](arizona.py) uses the same hash-validated snapshot and reactor
reconstruction as the [static scale check](../trust/arizona_scale.py).
The reference contains bus voltages, not nodal multipliers. Instead,
deterministic sinusoids in hour and bus index vary the real and reactive
weights around 25 and 0 respectively. Other multipliers are zero. For
each hour the code forms

    H = baseMVA · Herm(diag(p + j q) Y),   Herm(A) = (A + Aᴴ)/2.

It checks the sign and units against vᴴHv = pᵀP(v) + qᵀQ(v) at a test
voltage. The profile is synthetic; the snapshot supplies the admittance
matrix, not a week of operating conditions. No OPF was built or solved.

The search targets max(0, −λ_min(H)). It tests zero, then bisects from
a Gershgorin upper shift to resolution τ = 10⁻¹¹ ‖H‖∞. Each trial uses
SciPy SuperLU with symmetric ordering, no equilibration and zero pivot
threshold. Matching row/column permutations are required. The real parts
of the pivots guide bisection; pivot signs alone are insufficient.

At the upper shift plus τ, refactor, require positive real pivot parts D
and reconstruct L D Lᴴ in the symmetric permutation. If the maximum
absolute row sum ε of the discrepancy from the shifted matrix exceeds τ,
double the margin up to 16τ. The 5,524 factorizations include these checks:
166 blocks needed one verification, two needed a second. The largest
final ε/‖H‖∞ was 7.63 × 10⁻¹² or less. In exact arithmetic this PSD
reconstruction gives λ_min(H) ≥ −shift − ε. On the six dense checks,
λ_min exceeded that estimate by (1.07–1.48) × 10⁻¹¹ ‖H‖∞. These are
floating-point checks without directed rounding or a rigorous enclosure.

Timings exclude imports, fixture loading, construction of the common Y,
sanity checks, dense controls and writing results. Actual dual construction,
other Lagrangian terms and any OPF time are outside the measurement.

## Reproduction

macOS 26.7.3, arm64, 14 logical CPUs; Python 3.11.15, NumPy 2.4.6,
SciPy 1.17.1. The four thread limits below were checked at startup.
The original ignored record `results/az_certificate_001/probe.json` has
SHA-256 `cf48dff8d3151e5865ea463ddc30707092fe887074dced7a11e3c7848dd3a5a7`
and includes the input hashes, script hash and all per-block timings.
From the repository root with the cached Arizona inputs, use a fresh ID:

```sh
uv run --offline --no-sync --extra dev --cache-dir experiments/opf_splitting/results/uv-cache \
  env OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1 \
  python -B -m experiments.opf_splitting.certificate.arizona az_certificate_002
```

## Exact sparse Gram verification at the saved shifts

[az_gram.py](az_gram.py) processed all 168 blocks in **4.337 s wall,
3.315 s process CPU** on the same machine with the same thread limits.
The original shift search was **not** repeated. The first column below
includes rebuilding each floating block, refactoring it once and proposing
a Gram factor. The second includes quantization, exact construction of H,
the sparse integer Gram product, row sums and rational lower bound.

| Blocks | Proposal (s) | Exact verification (s) |
|---:|---:|---:|
| 1 | 0.0112 | 0.0194 |
| 3 | 0.0156 | 0.0681 |
| 24 | 0.0695 | 0.4973 |
| 72 | 0.1800 | 1.5519 |
| 168 | 0.4747 | 3.8447 |

Median exact verification was 21.64 ms per block. Total wall includes
3.78 ms for common Y conversion and per-block bookkeeping; it excludes
imports, fixture and shift loading, construction of Y and file output.
These timings are a separate replay, not a combined search benchmark.

Treat the original binary64 Y, p, q and shift as exact dyadics. Form H
directly from their integer numerators, **not** from rounded products.
Undo the bus permutation on L√D and round each real and imaginary part
to the 2⁻⁴² grid to propose B. Accumulate H + shift I − BBᴴ by sparse
columns in Python integers on a common dyadic denominator. The largest
row sum ε of absolute real plus absolute imaginary parts bounds the
Hermitian error's spectral norm. Therefore −shift − ε is a rational
lower bound on the least eigenvalue, independent of factor accuracy.

The maximum ε divided by the original floating matrix scale was
7.71 × 10⁻¹² or less. The six saved dense eigenvalues exceeded the
rational bounds by (1.06–1.48) × 10⁻¹¹ times that scale. These comparisons
are numerical cross-checks; the bounds do not use the dense eigenvalues.
An independent dense fraction calculation matched the sparse residual
exactly on a 3 × 3 complex example with a nontrivial permutation.

This establishes kernel cost and spectral bounds on illustrative blocks
only. It does not recover duals, price other constraints or bound the
Arizona OPF objective. The ignored `results/az_gram_001/probe.json`
retains exact errors and bounds, Y dyadics, weights and timing; SHA-256
`34d4ce7d51a7185409984fb23ca6e2bb805e7ff969830a54fa42bb4d102fd23f`.
Replay requires the original hash-checked `az_certificate_001` record.
Use the command above with its last line replaced by
`python -B -m experiments.opf_splitting.certificate.az_gram az_gram_002`.
