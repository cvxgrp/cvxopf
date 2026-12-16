# Arizona equipment and July 2024 production

The annual EIA-860 census contains **552 distinct generator keys at 231
Arizona plant codes**. The 382 pre-July starts with annual status OP are
a consistent reference population for comparing equipment, but using
them alone would omit known July production. In particular, the annual
inventory lists Apache ST1 on standby despite 37,749 MWh reported in July.

## What is accounted for?

Filter on plant state, not ownership or balancing authority. Join the
plant sheet and all three 3_1 generator sheets by plant code. Each
(plant code, generator ID as text) has one disposition. Counts and MW
reconcile separately to each sheet in [FLEET.json](FLEET.json). Plant
counts overlap between categories. Ratings include storage discharge
power; their sum is not a simultaneous injection or a resource forecast.

| EIA-860 disposition | Components | Nameplate MW | Summer MW |
|---|---:|---:|---:|
| OP before July, retained individually | 326 | 23,774.6 | 21,840.5 |
| OP before July, included in named CA/CT blocks | 56 | 10,957.2 | 9,493.1 |
| July start, exact date unresolved | 2 | 253.0 | 253.0 |
| Earlier start, annual SB / OS / OA unresolved | 18 | 434.1 | 363.9 |
| Later start, excluded | 6 | 926.0 | 926.0 |
| Proposed, excluded | 86 | 17,521.4 | 17,502.1 |
| Retired before July or canceled/postponed, excluded | 58 | 7,710.9 | 7,169.3 |

No AZ retirement during 2024 appears in this archive. Santan ST6A and
ST6S report rating changes in April, before July. Exact commissioning,
retirement, test operation and outage hours require additional records.
Retain all 20 unresolved rows (616.9 MW summer) for connection review.

The Ownership sheet gives 116 interests in 61 generators; its keys
exactly cover the J and W records. Fractions sum to one per key; keep
them separate from the equipment ratings. For example, count all three
Palo Verde units (3,937 MW summer) without scaling to Arizona owners.
The AZ-coded Hoover records include 1,039.7 MW summer. Confirm border
plants' terminals and physical shares separately. Plant coordinates,
grid owner and up to three grid voltages are site evidence, not a named
substation or a unit connection. No buses are assigned here.

## How are the components grouped?

The 202 operating reference thermal, nuclear and hydro components total
27,229.1 MW nameplate and 24,116.6 MW summer at 49 sites, matching
the [conventional inventory check](../generator_sources/LAB_NOTES.md#2026-12-14--conventional-generation-for-a-state-boundary).
Group the 56 CA/CT components by **plant code and Unit Code**. Each of
21 blocks has one steam part and one or two combustion parts. Ten
single-shaft CS records with no unit code remain separate. Together,
these 31 combined cycles total 10,138.6 MW summer, with all 66 generator
IDs found on EIA-923 Page 4 (5,875,478.96 MWh). Other generators stay
individual, including nuclear, wind, PV, Solana solar thermal, conventional
hydro, pumped storage and batteries. Block membership does not imply
shared grid limits, common commitment or additive minimum loads.

| Red Hawk (55455) | Generator IDs | Summer MW | July net MWh | Net MWh / (744 × summer MW) |
|---|---|---:|---:|---:|
| CC1 | CT1A, CT1B, ST1 | 437 | 229,229 | 70.5% |
| CC2 | CT2A, CT2B, ST2 | 437 | 268,397 | 82.6% |

Their 497,626 MWh agree with the two Page 1 totals, 311,342 CT and
186,284 CA. Monthly production cannot establish availability. Novo
BioPower (56616) reports 17,165 MWh against 22.2 MW summer, a ratio of
103.9%; retain this discrepancy for review, without clipping.

## What does July production tell us?

Sum numeric Page 1 July net generation only. The 255 Arizona plant rows
give **12,586,148.231 MWh**. The five state-fuel rows at code 99999 add
34,075.505 MWh, all numeric net additions from PV. This reconciles to
12,620,223.736 MWh. The earlier audit's 1,211.149 GWh solar figure needs
the state adjustment: named plants alone give 1,177.074 GWh (PV plus CP).
Keep the adjustment unlocated. Ten Page 1 values are missing, eight
at named plants. Page 4 overlaps Page 1 and is never added to it.
Respondent frequency is preserved; monthly figures can include estimates.

- Babbitt Ranch (66110, wind, 163 MW) reports 34,386 MWh and
  Superstition (66333, battery, 90 MW) −1,049 MWh. These July starts
  warrant inclusion in the review, not an assumed July 1 start.
- Apache's four GTs are all SB (126.5 MW summer) yet together report
  46,677 MWh, in addition to standby ST1 (72 MW). Biosphere 2 (54594)
  has only SB units and reports 6.162 MWh. Check July operating records.
  Valencia's mixed OP/SB GT output cannot identify individual activity.
- FRB Solar Farm (57930) has no Page 1 match. El Sol BESS (62964)
  and Agave PV (67964) have missing July net MWh. West Phoenix GT has
  one missing distillate row. Withhold site/mover utilization when a
  fuel entry is missing or status is ambiguous.

## Rebuild

Place the original [2024 EIA-860 ZIP](https://www.eia.gov/electricity/data/eia860/archive/xls/eia8602024.zip)
in `results/battery_sources/eia8602024.zip` and the final
[2024 EIA-923 ZIP](https://www.eia.gov/electricity/data/eia923/archive/xls/f923_2024.zip)
in `results/generator_sources/f923_2024.zip` under the Arizona experiment.
The [reader](fleet.py) pins both archive hashes. From the repository root:

```sh
uv run --locked --extra dev --extra notebook --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.reconstruction.fleet --verify
uv run --locked --extra dev --extra notebook --with openpyxl==3.1.5 python -m pytest -q experiments/gridsfm_arizona/reconstruction/test_fleet.py
```

The first command checks the review manifest before writing the ignored
`results/reconstruction/fleet/` files. The tests allow only the two raw
archives as experiment inputs to the build. No prior device selection,
assignment, weather, dispatch or network file is needed.

- `components.csv` retains the 860 sheet and row numbers, ratings, dates,
  plant geography, status and disposition. Read generator IDs as text.
  County capitalization is normalized; blanks are missing. Proposed
  plant 68937 has no county and a suspect longitude (−100.821°).
- `owners.csv` carries the one-to-many ownership links. Never sum
  capacities after expanding a generator into its ownership rows.
- `by_sheet.csv`, `by_technology.csv`, `by_county.csv` and `by_plant.csv`
  keep the operating, unresolved and excluded populations separate.
- `blocks.csv` is an alternative accounting of the operating reference.
  The semicolon-separated mover and generator lists correspond in order.
  `page1.csv` and `page4.csv` preserve source row numbers and reporting
  levels. `production_check.csv` aligns Page 1 by plant and prime mover,
  leaving ambiguous ratios blank. The storage schedules overlap these
  totals; neither pumped generation nor battery output is counted twice.
