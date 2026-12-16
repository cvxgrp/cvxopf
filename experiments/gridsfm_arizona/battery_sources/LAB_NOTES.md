# Arizona battery inventory — 2026-12-11

**Question.** Can we attach defensible MWh ratings to the 12 battery-tagged
generators for a temporal study? Six units match both EIA identifiers and
power ratings, totaling **506 MW / 1,779 MWh**. They include one-, three-
and four-hour units. Assuming four hours across the fleet would overstate
even this subset's nameplate energy by 245 MWh.

## What I checked

I compared `gen` rows with `fuel_type == "battery"` in the July 15, 2024
[04h model](https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/04h/arizona_model.json)
(local SHA-256 `054d32e6b257989e17388e93e9d92c1f5527819692778d4f0d6ee1d11503ab5b`)
and the [pinned 16h model and AC result](../inputs.py). Both models use the
same battery IDs, buses, status, EIA fields and P/Q bounds. They have empty
`storage` tables. On the 100 MVA base these generators can produce 0–936 MW
across 11 buses. At the published 16h AC point all 12 are within 0.000002 MW
of their maxima and together supply 79.19 MVAr. These are independent snapshot
models with no energy budget or charging decision. I ran no optimizer.

I downloaded the [2024 final EIA-860 archive](https://www.eia.gov/electricity/data/eia860/archive/xls/eia8602024.zip)
from [EIA](https://www.eia.gov/electricity/data/eia860/) into the ignored
`results/battery_sources/eia8602024.zip` (SHA-256
`0aaae04812cd4ab87a3e346bdf93848a3cc15053fd4dc2a4cf82d2aeac95f12b`).
I read the following sheets in memory with openpyxl 3.1.5, read-only:

- **S**: `3_4_Energy_Storage_Y2024.xlsx`, Operable, headers on row 2.
  Columns R/S/T give nameplate energy (MWh) and maximum charge/discharge
  rates (MW); P/Q give operating month/year.
- **G**: `3_1_Generator_Y2024.xlsx`, Operable, headers on row 2.
  I cross-checked battery technology, nameplate MW, status and operating date.

## Exact unit matches

Join GridSFM `(eia_plant_id, eia_generator_id)` to EIA **(Plant Code,
Generator ID)** in columns C/G, retaining IDs as text. Each pair below
occurs once in each Arizona table. All report OP, with operating dates
preceding July 2024. EIA nameplate, maximum charge and maximum discharge MW
agree with one another in each row. S/G are the original Excel row numbers.

| GridSFM gen / bus | Plant | EIA pair | GridSFM MW | EIA MW | EIA MWh | Operating since | S / G |
|---|---|---|---:|---:|---:|---|---|
| 37 / 239 | Red Rock | 60467 / RR40M | 41 | 41 | 164 | 2023-11 | 96 / 18631 |
| 40 / 566 | Foothills | 57997 / FH38M | 35 | 35 | 105 | 2023-04 | 57 / 15707 |
| 63 / 265 | El Sol | 62964 / EL50M | 50 | 50 | 50 | 2023-02 | 222 / 21455 |
| 65 / 710 | Sonoran | 66627 / SON13 | 260 | 260 | 1,040 | 2023-07 | 637 / 25490 |
| 71 / 606 | Saint II | 66716 / SB123 | 100 | 100 | 400 | 2023-09 | 646 / 25537 |
| 73 / 830 | Storey | 65956 / STOBA | **100** | **88** | 264 | 2023-09 | 562 / 24791 |
| 84 / 808 | SR McNeal | 66925 / MCBA | 20 | 20 | 20 | 2023-12 | 675 / 25680 |

The seven IDs cover 606 MW of the case versus **594 MW / 2,043 MWh** in
EIA. Storey's published dispatch exceeds the EIA discharge rating by 12 MW.
Use of the EIA rating would change the feasible set; keep that decision
separate from reproducing GridSFM.

## Other five units

- **74 / 256, Superstition, 90 MW.** Only `ref_us_eia=66333` is supplied.
  The plant has one Arizona operable storage row, BESS4 (S602 / G25096),
  90 MW / 360 MWh, operating month July 2024. [SRP's June 24 announcement](https://media.srpnet.com/two-new-batteries-on-srps-grid-will-advance-reliable-and-sustainable-power-for-srp-customers/)
  anticipated operation that week. Neither establishes availability on July 15.
- **57 / 823, Chirreon, 15 MW.** No EIA keys or matching Arizona operable
  storage name. [Trico](https://trico.coop/trico-community-scale-solar-and-battery-storage-facility-coming-to-pinal-county/)
  specifies 15 MW / 30 MWh and [NRECA](https://www.electric.coop/ariz-co-ops-third-battery-system-to-cut-carbon-manage-peaks-save-money)
  reports installation in 2022. This is a name-and-power match only.
- **51 / 681 (100 MW), 60 / 531 (25 MW), 75 / 566 (100 MW).** No name or
  EIA identifier; 225 MW unresolved. Sharing bus 566 with Foothills does
  not identify unit 75. I assigned no MWh from power or location alone.

At El Sol and SR McNeal, one hour at the case maximum consumes the entire
nameplate energy even under ideal efficiency. A temporal comparison must
account for how those units recharge between discharges.

For a first temporal sensitivity, vary only the six exact power matches,
declare the treatment of the remaining six, and replace each selected
generator once rather than adding a second injection. Account explicitly
for its reactive capability. Nameplate MWh supplies neither usable energy,
efficiencies, charging permissions nor initial or terminal state of charge.
These are study assumptions until supported separately.

## 2026-12-11 | Day audit rehearsal (no optimizer)

The [approved day plan](../DAY_PLAN.md) instead covers all 12 units,
including declared proxies, varying only the three anonymous durations
between storage arms. The [audit](../day_audit.py) reprices dispatch from
source bids, recomputes branch powers and balances from voltage, and checks
all graph rows, bounds and individual energy histories. An initial test
fixture captured the reference without assigning it to the snapshot graph,
leaving its cost undefined. Restoring the original assignment fixed the test.

Both [solver-free controls](../test_day_audit.py) passed: the repeated 16h
reference and a synthetic exchange of 10 MW by #40 and #75 at bus 566 with
opposite actions at the first and last hours. Only in the synthetic test,
extra generators supply the displaced battery MW to preserve nodal balance.
The fleet energy stays constant while both units move. Shifting all 25
boundaries of the three anonymous units into the long case preserves cost
and feasibility. Perturbations detect accumulated drift, wrong endpoints,
excess discharge charges, altered network limits and missing compensation.
These controls do not establish a chronological solution.

## 2026-12-11 | Continuous week audit (no optimizer)

Extended the same physical and accounting checks to the 168-hour short
case. Each device has 169 energy boundaries. Only the first and last
must equal half capacity. In a two-bus synthetic test, #40 and #75 held
opposite 10 MWh changes across all six internal midnights, then reversed
them in the final hour. The audit accepted that path and rejected forcing
the devices back to half capacity at midnight, even though fleet energy
never changed. The test also caught a wrong final energy and a truncated
solar profile, and located voltage extremes beyond the first day.

All three audit tests passed. Offline `day_run verify` rechecked all
three retained daily results and the translated short-to-long point at
their previous costs. This rehearsal did not build or solve the weekly AC
problem.

## 2026-12-11 | Weekly duration comparison (audit only)

Enabled the 168-hour long case with the same audit tolerances. In the
two-bus test, shifting all 169 boundaries by +150, +37.5 and +150 MWh
for #51, #60 and #75 preserved all hourly results and cost. Omitting
either endpoint shift failed the individual half-capacity check.
All three audit tests and Ruff passed. No optimizer was called.

## 2026-12-11 | EIA site candidates and a revised weekly sensitivity

The three unnamed generators have no EIA keys in either snapshot. Their
**buses** supply additional evidence. I compared bus coordinates with the
2024 EIA-860 Plant table (`2___Plant_Y2024.xlsx`, latitude and longitude
in J/K) using great-circle distances with a 6,371 km Earth radius. I also
checked the other generators at each bus. These are site inferences, not
matches on the battery's own unit ID. Row numbers below refer to the
retained 2024 archive above; S and G denote the Operable sheets.

| Generator | GridSFM bus and colocated generator | EIA candidate | Evidence |
|---|---|---|---|
| 60 | 531, Agua Fria Generating Station, 230 kV; #28 is 141/AF3 | 141/AFSB1, 0.369 km away | Plant 78, S3, G307. Operating since Sep 2021. One battery at the plant, 25 MW / 100 MWh. The case MW agree. |
| 51 | 681, Wilmot Energy Center, 138 kV; solar #49 is 64426/WIL | 64426/WILBA, 0.300 km away | Plant 11723, S374, G22988. Operating since Apr 2021. One battery, 30 MW / 60 MWh. GridSFM gives 100 MW; EIA lists 115 kV at plant level. |
| 75 | 566, Desert Sands Substation, 69 kV; #40 is 57997/FH38M | Unresolved | The sole operable storage match within 30 km, Foothills (0.112 km; Plant 6033, S57, G15707), already accounts for #40. |

Near #75, Yuma Solar + Storage (67321/BESS1, 0.713 km) was **proposed**
for March 2025 at 67 MW / 268 MWh (Plant 14389; Proposed sheets S227,
G1134). It does not establish a July 2024 operating unit. Neither that
project nor Foothills justifies assigning a duration to the extra 100 MW.

I checked REGROW's `origin/battery-data` at
`cf38a9cd48a5ece0011ee1b20be3140b380201dc`,
`data/batteries/processed/battery_units_2018_2022.csv`. In the 2022 data,
line 290 lists 141/AFSB1 at 25 MW / 100 MWh and line 400 lists
64426/WILBA at 30 MW / 60 MWh. Lines 183 and 276 report the same ratings
for 2021. These are earlier EIA records, not independent measurements.
The REGROW geohash and match distances refer to its own network mapping.

The optional weekly EIA comparison fixes #51 at ±30 MW / 60 MWh and
#60 at ±25 MW / 100 MWh in both cases. Only #75 varies: 100 or 400 MWh
at ±100 MW. Fleet totals are 866 MW and 2,729 or 3,029 MWh. GridSFM
reactive bounds and discharge bids remain in force; this is a real-power
and energy sensitivity, not a reconstruction of inverter capabilities.
Four solver-free audit tests passed, including the #75-only translation
and violations in both directions at #51. The original daily and weekly
comparisons remain available with the original ratings.
