# Finding inventory price changes one at a time

**All 18 examples reproduced the exhaustive method's prices, full dual
vectors, feasible battery schedules and bounds exactly.** The adaptive
search found the same 28 necessary jumps, with 59.3% fewer local
recovery calls including the cost of testing possible changes.

These are the [same 18 three-hour ideal battery problems](../inventory_changes/REPORT.md):
nine designed patterns of full, empty and interior states, one full
but economically inactive contact, and eight modified batteries using
archived battery-bus prices. No new AC solves or network certificates.

## Results

| Original layout, summed over 18 | Exhaustive | Adaptive |
|---|---:|---:|
| Active sets optimized | 162 | 46 |
| Additional signed probes | 0 | 104 |
| Distinct scalar span searches | 216 | 74 |
| Scalar search samples (excluding probes) | 32,092 | 10,994 |
| Local conic dual recoveries (including probes) | 42,233 | 17,171 |
| Recovery wall time (s) | 59.34 | 23.00 |

Times cover recovery from an assembled graph, excluding physical
validation, archiving and layout controls. They come from separate
batches, not a controlled timing comparison. All 18 required fewer
local calls. The permuted layouts reproduced the search decisions,
final witnesses and bounds. The largest verified absolute battery
objective gap was \(3.79\times10^{-28}\) or less.

The most revealing controls were the four with just **one** necessary
price change. Both internal boundaries initially looked worth cutting.
For example, starting and ending at 4 MWh with real prices (20,20,28),
the initial upper probes gained \(1.74\times10^{-12}\) at hour 1 and
\(1.08\times10^{-11}\) at hour 2. Repricing at hour 2 alone gave
(20.214,20.214,27.554) and the path \(4,6,8,4\) MWh. The first
boundary was now interior. Cutting every apparently violated boundary
in the first pass would have added a spurious price break.

In the weak-contact control, the exact optimal path \(2,8,2,2\)
admits constant price 10. The closest trial *lost* \(1.06\times10^{-24}\)
objective units. We compared rational values before rounding. The
smallest positive gain across the test was about \(1.70\times10^{-12}\).
These gains are for tiny trial steps, not the benefit after repricing.

All four archived ramps chose upper at 1, then upper at 2. All four
valleys ultimately chose lower at 1 and upper at 2. Case14 valley
found the earlier change first; the other three found the later one
first. Order of discovery need not be chronological.

## Method

[Recovery](adaptive.py) receives only a sparse CVXPY support graph
and direction. Factor it as before and start with one common inventory
price. For each uncut link in a span, try moving its left and right
prices by \((-sh,sh)\), where \(h=2^{-40}\), \(s=1\) for upper
and \(s=-1\) for lower. The signs follow from the incidence and
bound rows. Recover local multipliers and check the full dual,
including stationarity, before comparing bounds. Select the largest
strict increase (earlier link, then lower on exact ties), optimize
the two resulting spans and repeat. Ignore labels, optimal paths
and reference prices in the search. All physical quantities enter
the [independent audit](audit.py) after recovery.

For intuition, write \(E_{t+1}=E_t-P_t\) for one-hour steps, with
positive discharge. With fixed endpoint energies and energy capacity
\(K\), the physical lower bound at inventory prices \(\gamma\) is
\[
d(\gamma)=\gamma_2 E_3-\gamma_0 E_0
-K\sum_{t=1}^2 \max(0,\gamma_t-\gamma_{t-1})
-S\sum_{t=0}^2\sqrt{\max(0,|p_t-\gamma_t|-a)^2+q_t^2},
\]
where \(p_t,q_t\) are the real and reactive prices, \(a\) the cycling
rate, and \(S\) the power rating. At an exactly balanced common span
price, let \(E\) be the energy implied by the local disk responses at
the tested boundary. The one-sided derivative of \(d\) with respect
to \(h\) is \(2(E-K)\) for an upper probe and \(-2E\) for a lower
probe. So a violation points to a productive price change. The code
compares finite steps, not derivatives. The audit encloses the physical
bound at the actual sampled prices. All 104 gain signs were resolved,
44 positive and 60 negative. A separate test reproduces their exact
canonical scores from the disk formula with the same dyadic rounding.

The stopping test alone proves nothing about optimality. We recheck
the final dual and feasible primal independently, including cone
inequalities, inventory dynamics, both endpoints and the objective
interval. The [earlier curvature argument](../inventory_changes/REPORT.md)
identifies 18 necessary upward jumps, 10 downward, seven interior
boundaries and one weak contact. Exact witness agreement does not
establish uniqueness of the prices.

With \(k\) accepted splits this method optimized \(1+2k\) spans using
cached unchanged spans. This count is not a runtime bound. Rescanning
uncut links, repeated local evaluations and longer horizons still cost
work. The graph recognizer is deliberately limited to two internal
links. No split needed reversal here; this experiment does not prove
a greedy choice can never need reversal.

## Reproduce

Use the repo root, this local lab and its predecessors, including
`certificate/{witnesses.json,bounds.csv}` and the preceding
`inventory_changes/evidence/witnesses.json`. No raw runs needed.
See [lab notes](LAB_NOTES.md) for hashes, configuration and checks.

```sh
uv sync --locked --extra dev
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 RAYON_NUM_THREADS=1
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.breakpoint_recovery.evidence.replay
uv run --no-sync --extra dev python -B -m pytest -q experiments/opf_splitting/breakpoint_recovery
```

Recompute with an unused batch number:

```sh
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.breakpoint_recovery.run run 2
uv run --no-sync --extra dev python -B -m experiments.opf_splitting.breakpoint_recovery.run verify 2
```

Progress prints per validated case. Stop with Ctrl-C. Replace `run 2`
with `resume 2` to check and reuse receipts under matching settings
and redo only unfinished cases. Failed checks halt the serial run;
review them before proceeding. `verify` rechecks saved results without
searching. Raw records live under `experiments/opf_splitting/results/breakpoint_recovery_002/`.
The included [book](evidence/witnesses.json) was generated using
`evidence.replay --export-batch 1` and is not overwritten on rerun.
