# Exact hourly voltage contribution

For one Arizona hour, let \(S=100V\odot\overline{YV}\) in MVA. The network
price \(p^T\Re S+q^T\Im S\) is \(V^*H_0V\), where
\(H_0=100\operatorname{Herm}(\operatorname{diag}(p+iq)Y)\).
The sign of \(iq\) follows from conjugating the current. Signed voltage prices
\(d\) are in dollars per squared pu; set \(H=H_0+\operatorname{diag}(d)\).
This is only the voltage part of the lower bound. Thermal and interface
multipliers are zero. All claims here use the stored binary64 coefficients
as exact dyadics, including \(Y\), rather than recomputing physical admittances.

The floating proposals are a uniformly shifted sparse factor and two
modified sparse Schur factorizations in the same ordering. For coupling
column \(c\), a pivot \(t>0\) contributes \(t+\|c\|_2^2/t\) to the factor's
squared norm. The two modifications floor the current pivot at \(\|c\|_2\)
or half that value. These are heuristics. The shift and minimum estimate are
diagnostics, not proofs.

Each proposed factor \(B\) is stored in original bus order as columns of
integer (row, real, imaginary) triples with coefficient denominator \(2^{84}\).
The verifier forms \(R=H-BB^*\) exactly, then chooses
\(r_i=\max(0,\sum_{j\ne i}\lceil |R_{ij}|\rceil_{\rm grid}-R_{ii})\),
rounding each magnitude up by integer square root on the common dyadic grid.
Then \(R+\operatorname{diag}(r)\) is Hermitian diagonally dominant with
nonnegative diagonal, so \(H+\operatorname{diag}(r)\succeq0\) and
\(\lambda_{\min}(H)\ge-\max_i r_i\). For \(d'=d+r\), the full contribution is

\[
V^*H_0V\ \ge\ -\sum_i\max(d'_i V_{\min,i}^2,d'_i V_{\max,i}^2).
\]

This handles a sign change in a repaired price. Do not add the original
voltage-box constant again. The largest of the three exact rational bounds
is retained. The uniform comparison uses the shifted factor's largest
verified repair at every bus.

## Development check

On the 24 hours of day001 short (730 buses), use prices.fit(data,t), pass
its first three arrays to voltage.check, and pass the same arrays and the
returned columns to voltage.verify. All 24 exact lower values matched.
The half-floor proposal won every hour. Its summed loss from the input
box constant was $0.003056 versus $0.049316 for the uniform comparison;
the largest hourly loss was $0.002293. This measures the cost of the
voltage repair, not an OPF optimality gap.

One serial single-thread development pass took 1.77 s for the 24 checks
(median 0.067 s), plus 0.45 s for separate exact replay, excluding input,
price fitting and file I/O. No OPF or weekly run was performed for this check.
