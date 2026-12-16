# Automatic device duals from CVXPY canonical data

**One routine recovered exactly stationary duals for all 396 device-hours
without device labels, saved duals or a numerical solver.** It also
succeeded on 396 permuted copies. With the original physical verifier,
the eight global AC lower endpoints matched the hand-derived analytical
benchmarks to within \(2\times10^{-10}\) objective units after hourly
rounding. Four matched exactly. No new OPF was solved.

This automates **the proposal step** for the small support problems
tested here. It does not automatically certify that CVXPY's coefficients
describe the intended physical model, select the network prices, or
establish primal feasibility.

## Eight three-hour examples

The [paired design](LAB_NOTES.md) holds the original [AC upper
proof](../certificate/UPPER.md), network and storage endpoint terms,
prices and Case14 leaf strengthening fixed. The previous comparison
uses small-uniform generator recovery, balanced renewable disks and
joint ideal storage recovery from the [previous lab](../storage_stationarity/REPORT.md).
The last column compares the [original analytical](../certificate/REPORT.md)
lower endpoint with the new one, after flooring each full hour on the
same \(10^{-10}\) grid. The two width columns are \(10^6(U-L)/L\)
ppm, rounded upward. These are upper bounds on relative suboptimality
of a feasible point near the saved center, not measured dispatch losses.

| Example | Previous (ppm) | Automatic (ppm) | Analytical L − automatic L |
|---|---:|---:|---:|
| Case9 ramp | 0.00351024 | 0.00007376 | 0 |
| Case9 valley | 0.00108946 | 0.00011240 | 1e−10 |
| Tree9 ramp | 0.00362853 | 0.00007202 | 0 |
| Tree9 valley | 0.00105105 | 0.00012182 | 1e−10 |
| Case14 ramp | 0.13079695 | 0.13026993 | 1e−10 |
| Case14 valley | 0.10645626 | 0.10597014 | 2e−10 |
| Case30 ramp | 0.28059178 | 0.27115081 | 0 |
| Case30 valley | 0.08672161 | 0.07692494 | 0 |

The median decreased from 0.0451751 to 0.0385234 ppm and the maximum
from 0.280592 to 0.271151 ppm. The same 396 proposals improved 385
device bounds and tied 11 battery bounds against **each** prior generator
source (reference, scaled, uniform, zero). All 32 paired intervals
tightened. These comparisons reuse eight cases, not 32 independent
instances. In particular, the remaining Case14 and Case30 gaps are
already present with analytical device supports.

## What CVXPY provides

The [existing device adapter](../device_substitution/devices.py)
specializes parameters and assembles one priced device-hour at a time.
CVXPY's `suppfunc` transform exposes \(Ax+b\in K\) via
`conic_repr_of_set()`. For direction \(w\), a stationary multiplier
\(y\in K^*\) with \(A^Ty=-w\) gives
\(w^T x\le b^T y\) for every feasible \(x\). Improvement means
reducing \(b^Ty\). The [new routine](canonical.py) takes only the
sparse matrix, constant, cone partition and direction, including the
padding for auxiliary coordinates. It needs neither variable names nor
autodiff. There is no call to a numerical optimization solver.

1. **Eliminate square differences.** Detect a three-row Lorentz cone
   whose head and one tail have the same matrix row and constants
   \(k,-k\), \(k>0\). Write the corresponding dual as \((a,b',d)\).
   Stationarity sees only \(u=a+b'\) and \(d\); the objective includes
   \(kv\), \(v=a-b'\). Feasibility means \(u,v\ge0,\ uv\ge d^2\).
   Set \(v=d^2/u\) when \(u>0\); the apex uses \(u=d=v=0\).
   This leaves quadratic-over-linear terms and affine equations.
2. **Use the stationarity equations.** Exact elimination gives a
   particular solution and a null basis. Enumerate subsets of
   nonnegative coordinates fixed at zero, up to the nullity. On
   each face the denominators here are either constant or a common
   scalar \(t\). For constant positive denominators absorb them into
   the quadratic weights and set \(t=1\). A fixed zero forces its
   tail to zero.
3. **Reduce to a scalar.** In reduced coordinates write
   \(x=p+tq+Nz\). For
   \(c^Tx+x^THx/t\), \(H\) diagonal positive semidefinite,
   stationarity in \(z\) gives
   \[
   2N^THNz=-2N^THp-t(2N^THq+N^Tc).
   \]
   Two rational linear systems give an affine choice of \(z(t)\).
   Substitution leaves a constant plus \(\alpha t+\beta/t\).
   For a positive interior minimum test the neighboring multiples of
   \(2^{-72}\) around \(\sqrt{\beta/\alpha}\); also check the
   closed zero face separately. For purely affine graphs the
   quadratic term vanishes.
4. **Check the original dual.** Reconstruct both cone coordinates
   from \(u,v\). Keep the lowest emitted objective among candidates
   passing exact stationarity and cone membership. No comparisons to
   device controls, prior prices outside the graph or physical bounds
   enter this choice. A failed search returns no witness, not a
   conclusion about infeasibility.

## Checks in original units

[Layout control](compare.py) scrambled affine rows, columns, cone
order and within-cone tails, carrying cone membership and direction
with them. After mapping back, all objective values and even the
dual vectors matched exactly. Tied faces need not have unique duals
in general.

[Direct replay](evidence/replay.py) separately verifies the original
stationarity equations and cone inequalities using rational arithmetic.
The [physical mapping](../device_transfer/REPORT.md) remains specific
to CVXOPF. Given the physical representative box and coefficients,
the checker maximizes the **physical** affine residual over that box.
This includes any coefficient mismatch even at perfect emitted
stationarity. Transfer was nonzero on 88 loads and 40 generators;
six graphs also had price-conversion charges. The reconstruction keeps
the Case14 chord offset, battery price conversion and once-only terminal
constant. Every hourly sum uses the unchanged network proof.

Before flooring, the summed loss from exact physical device infima
is **less than \(5.059\times10^{-10}\)** objective units for either
layout. Generator and load infima use the analytical rational controls.
For disks, write the exact support as a linear term plus \(\sqrt{D}\).
After removing the linear part let \(C\) be its computed ceiling.
Check \(C\ge0\), \(C^2\ge D\); for \(C>0\), bound the error by
\((C^2-D)/(C+D/C)\), otherwise zero. This avoids cancellation against
the old, separately rounded norm controls.

| Family | Graphs | Faces per graph | Median recovery (ms) | Sum of errors below |
|---|---:|---:|---:|---:|
| Generator | 102 | 26 | 2.77 | 1.043e−13 |
| Ideal battery | 24 | 57 | 10.22 | 4.686e−15 |
| Renewable | 48 | 15 | 2.53 | 5.387e−28 |
| Load | 222 | 4 | 0.25 | 5.058e−10 |

The original-order proposal calls totaled 0.703 s for 5,628 faces,
excluding CVXPY assembly, permutation, physical checking and I/O.
One observation, not a performance benchmark. Enumeration is
exponential in the number of inequalities. The prototype caps rows
and columns at 32 each and orthant size at eight. Unsupported cone
patterns, multiple independent free denominators and larger graphs
are outside this demonstration. It neither proves the best dual
was found nor handles arbitrary CVXPY models. The natural next
question is whether the same algebra works **block by block** when
CVXPY combines many devices, without enumerating their Cartesian product.

## Reproduction

From the checkout root with this local lab, including the prior evidence
books in [lab notes](LAB_NOTES.md). The Git revision alone does not
contain the untracked lab. No ignored batch files are needed for replay.

```sh
uv sync --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.canonical_recovery.evidence.replay
```

For an independent calculation use a vacant batch number:

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.canonical_recovery.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.canonical_recovery.run verify 2
```

The serial run prints completed cases. Immutable receipts go to
`../results/canonical_recovery_NNN/`. Ctrl-C stops. Replace `run 2`
with `resume 2` to check configuration and reuse completed receipts.
Missing inputs, unsupported graphs and audit failures stop processing.
`verify` repeats the deterministic calculation excluding timings.
`evidence.replay --export-batch N` verifies a newly calculated book
before publication at a vacant path; leave the supplied book intact.
