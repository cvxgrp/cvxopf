# Arizona storage in July 2024

The pre-July battery inventory contains **1,772 MW charge, 1,774 MW
discharge and 6,537.2 nameplate MWh**. These are unit ratings; neither
usable energy nor simultaneous export capability has been established.
This supplements the [fleet census](fleet.py) by plant code and generator
ID. It adds no new units to that count.

## Which units belong in July?

[STORAGE.csv](STORAGE.csv) reconciles all 80 Arizona rows of EIA-860
workbook 3_4 to 3_1. Sheet, status, prime mover, nameplate and summer
MW, start or proposed date and retirement date agree. Generator IDs are
text. A blank denotes no reported value or an inapplicable field.

| 3_4 Operable batteries | Units | Charge MW | Discharge MW | Nameplate MWh |
|---|---:|---:|---:|---:|
| OP, start before July (reference) | 28 | 1,772 | 1,774 | 6,537.2 |
| July start, unresolved | 1 | 90 | 90 | 360 |
| OS, unresolved | 1 | 10 | 10 | 40 |
| Later start, excluded | 3 | 247 | 247 | 989.6 |
| All 32 plants | 33 | 2,119 | 2,121 | 7,926.8 |

All 28 reference batteries are lithium-ion (LIB). Pima 61197 charges
at 8 MW and discharges at 10 MW. Nameplate MWh divided by maximum
discharge MW gives 14 four-hour batteries (1,415 MW), eight three-hour
(229 MW), three one-hour (80 MW), Wilmot at two hours, Iron Horse at
0.25 and Mesquite 4 at 4.77. This ratio does not account for conversion
losses, aging or reserves. Exclude all 44 proposals (9,371.2 nameplate
MW) and Punkin Center (2 MW, retired April 2019). The other two rows
are Solana's thermal units.

## Check against monthly energy

[STORAGE_PLANTS.csv](STORAGE_PLANTS.csv) joins one EIA-923 **Page 1 Energy
Storage** record per plant and prime mover to the operable-sheet fleet.
Keep input, gross generation and reported net generation in MWh; use
either the split or net once in energy accounting. Do not add these
values to overlapping generation and fuel or generator records. The
sheet also contains other generators at the same plants, excluded here.
Retain respondent frequency as reported; monthly values need not be
direct meter observations. A dot becomes blank, never zero.

- Across 29 populated battery records, July input was 193,987 MWh,
  gross 167,972 and net −26,016. Gross minus input minus net is +1 MWh at
  Saint and zero elsewhere; retain that difference. The 26 populated
  reference plants account for 189,152 in, 164,186 gross and −24,967
  net. El Sol (62964, 50 MW) is missing July, with first nonzero flow
  in September. Four reference plants (86 MW) have zero July flows:
  Red Rock, Apache Solar I, Iron Horse and Mohave Energy. Neither
  missing nor zero production proves an outage.
- Superstition 66333 reports 4,835 MWh in and 3,786 gross in its start
  month. Its commissioning day and July 15–21 availability are unknown.
  Gilbert 61861 is marked out of service (OS) and reports annual zeros.
  Sun Streams 3 reports 4,092 in and 2,814 gross in May before its June
  operating date. Check testing, commercial dates and downtime against
  project and operator records before assigning hours. The first nonzero
  month is a check for activity, not an inferred operating date.
- The six reversible hydro units (PS; 216.3 summer MW) come from 3_1,
  not 3_4. July pumping was 588 MWh and gross generation 38,484 MWh.
  Waddell alone generated 12,093 MWh with zero July pumping. Require
  reservoir states, inflows, releases and pumping limits; a cyclic
  battery cannot explain these totals. Solana (CP; 295.6 summer MW)
  reports 101,686 gross and 90,026 net. Its solar field, thermal store
  and turbine losses need separate evidence; no electrical charging
  channel is inferred.

## Which generators might share a connection?

For each battery plant the plant table distinguishes July PV behind
the same **plant code** from PV named in **direct support** fields.
Neither proves a shared transformer or meter. The two sets overlap.
Count the union once per battery plant (Apache's two batteries both
support the same 20 MW PV unit). In the reference group:

- 21 batteries at 20 plants (1,099 MW) have a matching support link to
  1,227 summer MW of PV. Saint 66716 names 63476:SAINT, a different
  plant code. Foothills 57997 names 57997:PV1 and **57991:PV2**.
  The second key fails the Arizona join. The national 3_1 Operable
  sheet lists 57991 as a Pennsylvania wind plant. Retain 57997:PV2
  (20 MW) only as a same-code candidate, without correcting the link.
- Including all same-code candidates raises the screen to 25 batteries
  at 24 plants, 1,464 MW and 5,477.2 MWh against 1,681.2 summer MW of PV.
  This includes Agua Fria with just 0.2 MW PV alongside gas generation.
  At Eleven Mile the 300 MW battery reports AC coupling but no dedicated
  support link to the 300 MW PV unit. Exporting 600 MW is unverified.
  Pima, El Sol and Sierra Estrella (310 MW combined) have no PV match
  by either rule; a dedicated connection is still unverified.
- EIA-860 LayoutY2024, Field Directory, item 3C-19: 23 batteries
  (1,424 MW) report AC coupling; Mohave Energy 67178 (15 MW, 60 MWh)
  reports DC coupling to the same side of an inverter as PV, technically
  allowing grid charging. None report tight DC coupling (grid charging
  impossible). Four (335 MW) leave the coupling flags blank. No flag
  establishes contractual permission to charge from the grid.

The 28 nameplate reactive ratings total 652.8 MVAr (item 3C-15).
Six units (430 MW) mark voltage or reactive support. Neither these
ratings nor the three reported power factors establish inverter MVA,
simultaneous P/Q capability, absorption limits or night service. For
all 27 reference plants, obtain one-lines, charging permissions,
terminal ratings and P/Q curves. Keep shared equipment unresolved.
For each verified common meter, bound the **sum** of injections net of
charging, auxiliaries and collector losses by its import/export limits
and apply its MVA limit to the joint P/Q. For shared inverters track
DC energy routing and conversion separately. Do not allocate the full
connection rating to each participant.

## Representative-week assumptions for review

For LIB only, propose a symmetric conversion efficiency of √0.88 per
direction (test round-trip 0.80 and 0.94), 1% standing loss per
730 hours (test 0 and 3%) and 90% of nameplate as the usable internal
energy window (test 80–100%, i.e. 5,229.76–6,537.2 MWh in aggregate).
These are sensitivity choices, not estimated equipment properties.
The reported 2024 gross/input ratio across all battery plants is
1,592,456 / 1,816,604 ≈ 0.877. Energy boundaries, auxiliary loads and
missing periods prevent identifying individual efficiencies from that
ratio. Compare PV-only charging against permitted grid charging where
applicable; withhold unknown reactive services pending evidence.

Propose $0.01 per MWh charged **and** per MWh discharged, with each
battery free to choose a bounded initial state equal to its final
state. Historical endpoints would need measurements. The current
[lossy device](../../../src/cvxopf/storage_lossy.py) fixes initial energy
and limits net power; it does not implement this [free cyclic
proposal](../../../plans/milestone-26-free-cyclic-storage.md), separate
directional limits or common connection constraints. No fixed midpoint,
independent inverter circles or AC-equivalent DC charging are substituted.

## Rebuild

Save the [2024 EIA-860 ZIP](https://www.eia.gov/electricity/data/eia860/archive/xls/eia8602024.zip)
as `results/battery_sources/eia8602024.zip` and the
[2024 EIA-923 ZIP](https://www.eia.gov/electricity/data/eia923/archive/xls/f923_2024.zip)
as `results/generator_sources/f923_2024.zip`, relative to the Arizona
experiment. [fleet.SOURCES](fleet.py) pins both archive SHA-256 hashes.
From the repository root:

```sh
uv run --locked --extra dev --extra notebook --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.reconstruction.storage --verify
uv run --locked --extra dev --extra notebook --with openpyxl==3.1.5 python -m pytest -q experiments/gridsfm_arizona/reconstruction/test_storage.py
```

The first command reconstructs from raw workbooks, writes only to
`results/reconstruction/storage/`, prints SHA-256 hashes and compares
both tables byte for byte to the review copies. No old generator
selection, bus assignment or dispatch files enter the calculation.
