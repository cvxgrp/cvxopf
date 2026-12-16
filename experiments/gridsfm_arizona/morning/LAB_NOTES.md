# Morning comparison: input preparation

## 2026-12-11 — solver-free check

Question: How does changing demand and solar availability affect the 16h
Arizona network if its plant fleet and reactive compensation are held fixed?
This is a pair of independent operating points, not a chronological dispatch
or an attempt to reproduce GridSFM's 04h optimum.

I compared the July 15 model files at GridSFM revision
`2d770f48cb79cd8e5eae662a780edcb3ecec6c14` by source ID, not row position.
The 04h file (`04h/arizona_model.json`, SHA-256
`054d32e6b257989e17388e93e9d92c1f5527819692778d4f0d6ee1d11503ab5b`)
has the same 1,356 branches and interface as the [16h base](../FROZEN_REPLAY.json),
but lacks generator 85 (Palo Verde unit 2, 809.731 MW). All 667 shunt
susceptances differ; the sum of absolute changes at 1 p.u. is 1,527.13 MVAr.
Using the entire 04h file would confound the comparison.

| Input | 16h base | 04h profiles on 16h base |
| --- | ---: | ---: |
| Demand (MW) | 7,821.682 | 5,162.931 |
| Reactive demand (MVAr) | 3,332.022 | 2,199.399 |
| Available solar (MW) | 1,154.972 | 22.211 |

[prepare_morning](../morning.py) copies only `pd` and `qd` for 730 loads and
`pmax` and `capacity_factor` for 28 solar generators. The source assigns 1%
availability at 04h; I retained it. All 78 afternoon generators, 667 shunts
and the six separately reconstructed 16h reactors stay in the comparison.
The model's timestamp and unused start fields still describe its 16h base.
No morning solution or warm start was used.

With both model files cached, `uv run --extra dev pytest -q experiments/gridsfm_arizona/test_morning.py`
passed three tests, including reversal of the substitutions back to the
entire 16h model and rejection of bad IDs and inconsistent availability.
I also built both cases with `build_case(model, reconstruct_reactors(afternoon))`:
CVXPY reported 13,380 scalar variables, 13,225 equalities, and 5,738
inequalities in each, including 1,356 bounded angle differences and one
bounded interface flow. These are model counts before reductions. No solves
were performed in this check.

## 2026-12-11 — independent check of saved pair002

Read only the two saved outcomes under `results/snapshots/pair002/{16h,04h}`
and their source models. Both sets of input and artifact hashes matched the
receipts. The `start.json` files were byte-identical: of 13,380 coordinates
submitted, 730 voltage magnitudes were 1 p.u. and all others zero. This is
the supplied start, before any adjustments by IPOPT.

I joined `point.json` coordinates to numerically sorted source IDs and used
the stored powers at both ends of every branch to check the balances.

| Quantity | 16h | 04h profiles |
| --- | ---: | ---: |
| Generation (MW) | 7,860.892479 | 5,187.842878 |
| Demand (MW) | 7,821.681600 | 5,162.931000 |
| Sum of branch real losses (MW) | 39.210879 | 24.911878 |
| Battery injection (MW) | 936.000 | 936.000 |
| Battery reactive injection (MVAr) | +79.210 | −95.815 |
| Maximum terminal loading (% of rating) | 73.766 | 76.738 |
| Signed interface flow (MW) | +127.266 | +73.150 |

Generation minus demand minus losses closed within 2 × 10⁻¹¹ MW in both
cases. Including the 667 shunts and six additional reactors at the realized
voltages, the largest nodal complex mismatch was below 2.4 × 10⁻⁹ MVA.
All 12 batteries dispatched at their active-power upper bounds in both
snapshots. Their change from supplying to absorbing reactive power is a
steady-state result; there is no shared battery energy budget.

The highest loading occurred at the same terminal in both cases (branch
515, bus 565, the to end, rating 288.75 MVA). Lower morning demand did not
reduce that peak. The largest changes by magnitude were all decreases
from 16h to 04h: 182.714 MW at generator 6, 186.576 MVAr at generator 1,
and 0.046326 p.u. in voltage magnitude at bus 769. No discrepancy found;
no solves repeated.

## 2026-12-11 — from snapshots to the 24-hour model

I reused the [snapshot conversion and network overlays](../adapter.py) in
the [day builder](../day_model.py). The synchronized day uses its own
hourly inputs, not 24 copies of one snapshot. Only the two static real
generator bounds are replaced. Each of the 252 zero solar caps becomes
one equality; all reactive boxes stay in effect. In the storage arms,
each battery keeps one signed power injection. Its old cost row is zeroed;
the discharge-only polynomial is charged once on the per-unit epigraph.

With the pinned [day inputs](../DAY_INPUTS.json), all three graphs passed
CVXPY's DNLP check and carried 158,042.7986 MWh of demand. The generator
graph has 321,120 scalar variables; each energy arm adds 300 energy and
288 discharge coordinates. [Assigned-state tests](../test_day_model.py)
covered the charging sign in nodal balance, separate devices at bus 566,
cost units, endpoint and recurrence violations, zero and daylight caps,
reactive boxes, both thermal ends, raw angles and signed interface sums.
The model and existing snapshot suites passed (21 tests). This check did
not invoke an optimizer.

## 2026-12-11 — one joint July 15–21 horizon

`build_week("short", model, reactors, day)` reuses the hourly model with
168 intervals and 169 energy boundaries. I checked one graph using the
pinned network and **synthetic** demand and solar profiles, not the study's
week of data. It passed CVXPY's DNLP check. In the storage rows, each unit
charged 1 MW during hour 23, held the extra 1 MWh across all six midnights
and discharged it during hour 167. Changing a midnight state broke the
recurrence. Equal and opposite changes on two units violated their individual
50% targets at either boundary 0 or 168 despite unchanged fleet energy.
The last-hour solar cap also detected a 0.01 p.u. overrun. All six tests in
`test_day_model.py` passed. These assigned-state tests checked selected rows;
they did not establish AC feasibility or run a solver.

## 2026-12-11 — week duration sensitivity, model check

Enabled `build_week("long", ...)` with the same 168 hours and individual
50% endpoints. Only units 51, 60 and 75 move from one to four hours.
The synthetic short schedule above missed the long targets as expected.
Adding 150, 37.5 and 150 MWh respectively to all 169 energy boundaries
restored the storage constraints without changing dispatch. Each graph's
cost matched direct evaluation of the same source polynomials. Seven
model tests and Ruff passed. This check did not run an optimizer.
