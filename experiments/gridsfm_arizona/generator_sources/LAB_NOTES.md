# Generator inventory and July dispatch checks

## 2026-12-12 | Which devices do the Arizona generators represent?

I compared the 16:00 GridSFM model with 2024 EIA records, then checked how
the free-cyclic [July 15–21 AC run](../WEEK_RESULTS.md#free-cyclic-weekly-endpoints)
used those devices. I read the archived dispatch; no optimization or change
to the source case. The [12 battery rows](../battery_sources/LAB_NOTES.md)
have their own inventory. Below, # refers to the source generator ID.

### Unit identity and capacity

Of 66 nonbattery rows (10,403.93 MW), **45** identify distinct EIA units at
43 plants. All 45 appear as OP in the annual Operable sheet, with operating
dates before July 2024. The source EIA fuel, prime mover and nameplate
metadata agree for all 45. This checks the data copied into GridSFM;
it does not independently confirm the electrical connection, allocation to
the modeled area or hourly availability. The case includes fewer keyed
nonbattery units than EIA lists at **34 of 43** plants.

For 43 of 45 keys, the modeled rating also equals the EIA nameplate.
Coolidge #72 allows 100 MW vs 60.5 MW, but never exceeded 39.2 MW.
Palo Verde #85 (marked `eia_injected`) makes 809.73 MW available vs
1,403.2 MW and runs at that limit all week. Don't substitute full plant
totals until we know the study boundary, ownership shares and exchanges.
Palo Verde alone has a third EIA unit absent from the case.

The other 21 rows (1,911.8 MW) have four plant references and 17 without
either identifier. A shared bus or a nearby plant is insufficient to
resolve them. Three 100 MW solar rows each at buses 505 and 822 warrant
checking; repeated size and location alone do not prove duplication.

### What matters to dispatch

1. **Combined cycle and summer capability.** Eight rows totaling 2,202 MW
   identify the steam part (CA) of combined-cycle plants. They supplied
   331.02 GWh, 29.0% of the modeled 1,141.25 GWh demand. All eight plants
   also reported July combustion-turbine (CT) generation in EIA-923;
   the model has no CT rows at those plant IDs. At Arlington Valley
   (55282), for instance, the case represents STG1 alone; July net output
   was 139.55 GWh steam and 215.55 GWh combustion. Establish which blocks
   the case is meant to represent. For a continuous dispatch model, use
   one equivalent per represented block with consistent summer MW, minimum
   operating point, ramp and fuel curve, before considering explicit commitment.
   Preserve the modeled share unless there is evidence to revise it.
2. **Operating state and cost.** Copper Crossing #70 refers to plant 58413.
   Its two gas turbines (860 rows 16303–04) total exactly the case's
   99.8 MW, but the case enforces a 19.96 MW floor in every hour.
   Even that floor gives 3.35 GWh in a week. The solution delivers
   14.91 GWh; EIA-923 shows 0.887 GWh net for July for an annual
   respondent (page 1, row 9484; see correction below).
   Yucca ST1 #5 similarly supplies 3.43 GWh vs
   zero July net generation (page 4, row 45). Check offline availability,
   minimum output **conditional on operating**, and peaker heat rates.
   The monthly figures do not identify the cause or give an hourly schedule.
3. **Hydro.** All seven hydro rows run at maximum for 168 hours, supplying
   77.94 GWh. Horse Mesa HM4 alone generates 16.77 GWh, close to the 17.25
   GWh July net for the plant's reversible turbines. HM4 and New Waddell
   PG3 account for 18.45 GWh with no pumping or water balance in this case.
   Gila Gravity Canal #13 contributes another 16.80 GWh without a unit ID.
   Check site identities and water releases; distinguish generation from
   inflow and generation from previously pumped water. A scheduled profile
   or an energy budget is a useful intermediate model.
4. **Solar.** 18 of 28 rows lack unit keys (1,612 of 2,221.1 MW;
   83.39 of 114.90 GWh). The ASU Tempe reference #81 points to 2.4 MW
   across 11 EIA entries vs 100 MW modeled. The referenced Walmart #59
   and Mesa #83 sites have only retired rows (September 2023 and March
   2016, respectively; 860 Retired and Canceled rows 4933–34 and 5025).
   Identify which rows are intended as aggregated injections before
   calibrating site-level PV. Solana #14 is solar thermal with storage
   (860 solar sheet rows 82–83); the common Phoenix irradiance profile
   cannot represent that flexibility. During 63 hours with zero irradiance
   the solar rows collectively provided −211 to +70 MVAr. Verify night
   controls and inverter capability, including shared solar/battery
   interconnection limits where present.

Of 29 unit-matched thermal rows (including nuclear and biomass), 19 exceeded
[EIA net summer capacity](https://www.eia.gov/tools/glossary/index.php?id=net+summer+capacity)
by more than 0.01 MW at least once. The largest hourly sum of positive
differences was 702.16 MW. This compares model dispatch with a seasonal net
rating, not a measured hourly limit. It is neither a shortage estimate nor
an AC feasibility violation. First reconcile plant representation and
net/gross conventions, then test revised ratings.

### Evidence and reproduction

Run from the repository root with the retained `results/week005/short`
request, result and point plus [the model](../README.md) in
`results/inputs/arizona_model.json`. Save the original
[2024 EIA-860 ZIP](https://www.eia.gov/electricity/data/eia860/archive/xls/eia8602024.zip)
in `results/battery_sources/eia8602024.zip` and the
[2024 EIA-923 ZIP](https://www.eia.gov/electricity/data/eia923/archive/xls/f923_2024.zip)
in `results/generator_sources/f923_2024.zip`, relative to the Arizona folder.
The read-only [audit](audit.py) checks the archive and run digests.
It uses openpyxl 3.1.5 separately from the project environment.

```sh
uv run --no-project --with openpyxl==3.1.5 python experiments/gridsfm_arizona/generator_sources/audit.py
```

[Form 860](https://www.eia.gov/electricity/data/eia860/) workbook 3_1:
join Plant Code and Generator ID as text. Use `pmax_nameplate` for solar,
`pmax` otherwise, and multiply by 100 MVA. [Prime mover codes](https://www.eia.gov/electricity/monthly/pdf/AppendixC.pdf).
[Form 923](https://www.eia.gov/electricity/data/eia923/): page 1 totals
by plant and prime mover are separate from page 4 generator observations.
Weekly energy is the sum of 168 one-hour model outputs. Monthly production
provides context, not a target. The table uses page 4 only for exact unit
matches. A lone plant number is a site reference. A dash means no matched
value, not zero. The solar technology cross-check used the separate 3_3
Operable sheet in the same 860 archive.

## 2026-12-12 | Seasonal capability of combined-cycle equivalents

The 16:00 public snapshot serves scaled demand with a partial fleet.
[GridSFM, §§3.4.4 and 3.5](https://arxiv.org/html/2605.04289v1#S3.SS5)
describes the capacity-based demand allocation and the addition of EIA
units to reach a 30% reserve margin. The source marks Palo Verde #85
as injected. Excluding it, the 16:00 case has 9,464.072 MW available,
including 936 MW storage and the snapshot solar ceilings. The added
809.731192 MW equals 1.15 × (1.30 × 7,821.6816 − 9,464.072).
The 1.15 is an observed identity, not a documented GridSFM rule. We
do not interpret that number as a utility entitlement or continually
add generation to meet an artificial reserve target.

**First screen.** Capping each of the 29 identified thermal rows at the
smaller of the source maximum and its own EIA summer MW removes 888.50 MW.
The remaining 7,294.33 MW of non-solar, nonbattery supply plus 866 MW
of simultaneous battery discharge cannot cover 8,487.32 MW peak demand
net of solar. Nine hours fall short, up to 326.99 MW even with zero
network losses, full reservoirs and full battery inventories. Keeping
#72 and #85 unchanged still leaves seven hours short. The interface is
internal; there is no free import variable. This rules out that specific
closed, fixed-load model without a solve. It says nothing about adequacy
of the actual Arizona system. The other 18 thermal rows remain unchanged
in the approved sensitivity below.

**Block selection.** For each modeled CA or CT component, match EIA **Plant
Code + Generator ID**, recover its Unit Code, then select every operable
generator with that **Plant Code + Unit Code**. No component or block is
used twice. The 31 records consist of nine blocks with two combustion
turbines and one steam turbine and two with one of each. All have operating dates
before July and burn natural gas. The [extraction](extract_blocks.py)
retains [component-level data](BLOCKS.json), including original row numbers.
The aggregate model keeps the existing bus and number of injection points.

For each row, multiply the existing maximum MW by the ratio of summed
summer MW to summed nameplate MW for its own block. This preserves the
case's fractional representation without adding unmodeled turbines to the
network. It changes neither the quadratic curve nor the minimum MW, MVA
base, ramp assumptions or Q box. Net summer capacity is a seasonal proxy;
grid conditions and actual outages are not inferred. The equivalent does
not enforce the internal turbine coupling or start sequences.

| Source ID | EIA plant / block | Block nameplate MW | Block summer MW | Original MW | Revised MW |
|---:|---|---:|---:|---:|---:|
| 6 | 55282 / CC1 | 713.0 | 580.0 | 317.0 | 257.868 |
| 7 | 55455 / CC1 | 559.8 | 437.0 | 204.0 | 159.250 |
| 8 | 58557 / BLK1 | 691.6 | 620.0 | 321.0 | 287.767 |
| 9 | 55372 / BLK1 | 425.7 | 359.7 | 281.7 | 238.026 |
| 10 | 60768 / PB2 | 619.0 | 570.0 | 271.0 | 249.548 |
| 11 | 55124 / 1111 | 655.0 | 570.0 | 301.8 | 262.635 |
| 12 | 55129 / STG3 | 646.1 | 617.0 | 272.1 | 259.845 |
| 15 | 117 / CC2 | 569.6 | 472.0 | 200.6 | 166.228 |
| 16 | 55177 / CC1 | 708.0 | 487.0 | 236.0 | 162.333 |
| 19 | 8068 / STS5 | 622.1 | 616.0 | 314.5 | 311.416 |
| 42 | 147 / KYS7 | 292.0 | 254.0 | 170.0 | 147.877 |

Use the unrounded ratio in the model. From the repository root, after
downloading the 860 archive and model as above, this command prints
the JSON object for comparison with `BLOCKS.json` (formatting may differ):

```sh
uv run --no-project --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.generator_sources.extract_blocks
```

**Economics check.** In EIA-923 page 1, group July electric fuel input
and net generation across CA and CT at each matched plant before dividing.
The resulting plant averages span 7.01–8.06 MMBtu/MWh, compared with
7.08–8.36 in the source. For example Arlington Valley reports
(240,191 + 2,399,660) MMBtu / (139,549 + 215,545) MWh = 7.43 MMBtu/MWh,
close to the source 7.42. Dividing the steam component alone gives a
misleading 1.72. The sites may have multiple blocks; these averages do not
identify incremental costs. Keep the published cost functions for now.

**Copper Crossing correction.** The EIA-923 respondent frequency is A,
not M. [EIA's technical notes](https://www.eia.gov/electricity/annual/pdf/tech_notes.pdf#page=13)
describe estimation of monthly data. The July value above is a published
monthly estimate, not a directly observed July schedule. Even **all of
2024** had just 5,083 MWh of net output compared with 14,910 MWh in the
modeled week. The units entered service in June. A sensible separate test
would use a continuous simple-cycle equivalent with an off option rather
than an always-positive minimum, and examine how the cost curve changes.
Yucca's steam unit also merits an outage check: July zero is part of an
entire year of zero steam net generation, not evidence the whole site
was out.

### Where CVXOPF support would help

- **Highest priority: time-dependent generator limits and online state.**
  The static change above needs no library change. For hourly availability,
  [the experiment](../day_model.py) currently finds and replaces two CVXPY
  bounds by inspecting the graph. An explicit hourly generator interface
  should cover P and Q limits, positive minima, and the treatment of
  no-load cost at zero availability. An offline unit, an online unit at
  zero MW and a synchronous condenser are distinct. Start with externally
  specified states, separate from optimizing commitment.
- **Ramps and energy limits.** [Generator coupling](../../../src/cvxopf/generator.py)
  and [vectorized assembly](../../../src/cvxopf/_component_adapters.py)
  would need consistent units and boundary-state handling. A simple
  hydro release budget can first be tested with an experiment-local
  affine constraint. Reversible hydro needs inflows, pumping, spill
  and a water inventory; forcing a battery-like cycle alone is not enough.
- **Converter limits and shared sites.** CVXOPF already offers apparent
  power disks for [nondispatchable units](../../../src/cvxopf/nondispatchable.py)
  and [lossy storage](../../../src/cvxopf/storage_lossy.py). The Arizona
  case inherits generator rectangles instead. Separate real charge and
  discharge ratings from inverter MVA, specify nighttime Q availability
  and allow a shared export limit across colocated assets. Verify the
  equipment and point of interconnection before assigning any such limits.

These are design notes only; no library changes.

### Nonbattery generator crosswalk

| ID | GridSFM unit or bus | Model MW | EIA plant / unit | EIA MW | Summer MW | Week peak MW | Week MWh | July unit MWh |
|---:|---|---:|---|---:|---:|---:|---:|---:|
| 1 | Palo Verde Nuclear Generating Station | 1403.2 | 6008 / 1 (ST) | 1403.2 | 1311 | 1403.2 | 235,738 | — |
| 2 | New Waddell Pump-Generating Plant | 10 | 7164 / PG3 (PS) | 10 | 10 | 10.0 | 1,680 | — |
| 3 | APS Ocotillo Power Plant | 140 | 116 / GT3 (GT) | 140 | 104 | 140.0 | 7,939 | — |
| 4 | Davis Powerplant | 51.7 | 152 / 1 (HY) | 51.7 | 51.7 | 51.7 | 8,686 | — |
| 5 | Yucca Power Plant | 86.7 | 120 / ST1 (ST) | 86.7 | 75 | 45.6 | 3,430 | 0 |
| 6 | Arlington Valley Energy Facility | 317 | 55282 / STG1 (CA) | 317 | 255 | 317.0 | 49,337 | 139,549 |
| 7 | Redhawk Power Station | 204 | 55455 / ST1 (CA) | 204 | 157 | 204.0 | 34,272 | 85,556 |
| 8 | Mesquite Power Generating Station | 321 | 58557 / ST1 (CA) | 321 | 300 | 321.0 | 46,893 | 180,063 |
| 9 | Harquahala Generating Station | 281.7 | 55372 / CTG1 (CT) | 281.7 | 239.9 | 281.7 | 42,719 | 121,163 |
| 10 | Gila River Generating Station | 271 | 60768 / ST10 (CA) | 271 | 242 | 271.0 | 42,201 | 124,666 |
| 11 | Griffith Energy Facility | 301.8 | 55124 / STG (CA) | 301.8 | 276 | 301.8 | 48,592 | 138,637 |
| 12 | Desert Basin Generating Station | 272.1 | 55129 / STG (CA) | 272.1 | 253 | 272.1 | 44,156 | 143,179 |
| 13 | Gila Gravity Canal Hydroelectric Station | 100 | — | — | — | 100.0 | 16,800 | — |
| 14 | Solana Generating Station | 140 | 56812 / GEN 1 (CP) | 140 | 147.8 | 137.0 | 7,242 | — |
| 15 | West Phoenix Power Plant | 200.6 | 117 / C5-3 (CA) | 200.6 | 146 | 200.6 | 20,607 | 98,087 |
| 16 | South Point Energy Center | 236 | 55177 / A (CT) | 236 | 157 | 236.0 | 30,978 | 104,361 |
| 17 | H Wilson Sundt Generating Station | 173.3 | 126 / 4 (ST) | 173.3 | 156 | 173.3 | 13,031 | 101,174 |
| 18 | Saguaro Power Plant | 78.3 | 118 / GE1 (GT) | 78.3 | 69 | 40.0 | 1,016 | — |
| 19 | Santan Generating Station | 314.5 | 8068 / ST5S (CA) | 314.5 | 290 | 314.5 | 44,961 | 172,134 |
| 20 | Bus 8 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 21 | Sun Streams 1 | 160 | 60827 / GEN01 (PV) | 160 | 160 | 156.5 | 8,277 | — |
| 22 | Polytechnic Ground Mount North | 100 | — | — | — | 97.8 | 5,173 | — |
| 23 | Coolidge Generation Station | 60.5 | 56948 / 1 (GT) | 60.5 | 43.4 | 23.7 | 518 | — |
| 24 | Bus 505 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 25 | Bus 505 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 26 | Black Mountain Generating Station | 60.5 | 56482 / 1 (GT) | 60.5 | 45 | 25.7 | 537 | — |
| 27 | Bus 220 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 28 | Agua Fria Generating Station | 163.2 | 141 / AF3 (ST) | 163.2 | 181 | 148.1 | 8,942 | 36,222 |
| 29 | Springerville Generating Station | 458.1 | 8223 / 3 (ST) | 458.1 | 417 | 458.1 | 34,856 | 145,772 |
| 30 | Coronado Generation Station | 410.9 | 6177 / CO1 (ST) | 410.9 | 380 | 410.9 | 31,871 | 166,703 |
| 31 | Horse Mesa Power Station | 99.8 | 145 / HM4 (PS) | 99.8 | 119 | 99.8 | 16,766 | — |
| 32 | RE Ajo 1 LLC | 4.5 | 57795 / 1 (PV) | 4.5 | 4.5 | 4.4 | 233 | — |
| 33 | Cholla Power Plant | 312.3 | 113 / 3 (ST) | 312.3 | 268 | 245.2 | 19,378 | 167,738 |
| 34 | Sundance Generating Station | 60.5 | 55522 / CT1 (GT) | 60.5 | 40 | 60.5 | 2,375 | — |
| 35 | Glen Canyon Powerplant | 165 | 153 / 1 (HY) | 165 | 165 | 165.0 | 27,720 | — |
| 36 | Roosevelt Power Station | 36 | 149 / ROOS (HY) | 36 | 34 | 36.0 | 6,048 | — |
| 38 | Bus 476 (unknown) | 100 | — | — | — | 10.0 | 1,680 | — |
| 39 | Bonnybrooke Solar Project | 50 | 60413 / AZPV1 (PV) | 50 | 50 | 48.9 | 2,586 | — |
| 41 | Apache Generating Station | 204 | 160 / ST2 (ST) | 204 | 175 | 204.0 | 13,273 | 80,931 |
| 42 | Kyrene Generating Station | 170 | 147 / KY7 (CT) | 170 | 148 | 170.0 | 22,994 | 82,436 |
| 43 | Bus 505 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 44 | Kayenta PV Solar Plant | 28 | 61268 / PV2 (PV) | 28 | 28 | 27.4 | 1,448 | — |
| 45 | North Loop Power Station | 27 | 6088 / 1 (GT) | 27 | 25 | 8.7 | 157 | — |
| 46 | Bus 493 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 48 | South Consolidated Power Plant | 1.4 | 100 / SC1 (HY) | 1.4 | 1.4 | 1.4 | 235 | — |
| 49 | Wilmot Energy Center | 130 | 64426 / WIL (PV) | 130 | 100 | 127.2 | 6,725 | — |
| 52 | Apache Solar 1 | 20 | 60964 / AEPS1 (PV) | 20 | 20 | 19.6 | 1,035 | — |
| 53 | Novo BioPower Plant | 27.2 | 56616 / G3 (ST) | 27.2 | 22.2 | 14.6 | 1,082 | 17,165 |
| 56 | Chirreon | 10 | — | — | — | 9.8 | 517 | — |
| 58 | Bus 822 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 59 | Walmart Casa Grande | 2 | 57939 | — | — | 2.0 | 103 | — |
| 61 | Bus 34 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 62 | Bus 269 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 64 | Valencia Power Plant | 54 | 6515 / GT4 (GT) | 54 | 19.8 | 29.2 | 762 | — |
| 66 | Bus 439 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 67 | Bus 822 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 68 | Bus 822 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 70 | Copper Crossing Energy and Research Cent | 99.8 | 58413 | — | — | 99.8 | 14,910 | — |
| 72 | Bus 829 (gas_turbine) | 100 | 56948 / 10 (GT) | 60.5 | 43.4 | 39.2 | 856 | — |
| 78 | Arlington Valley Solar Energy II Project | 28 | 57680 / AVSE2 (PV) | 28 | 27.3 | 27.4 | 1,448 | — |
| 79 | Sandstone Solar | 45 | 59634 / SNDST (PV) | 45 | 43 | 44.0 | 2,328 | — |
| 80 | Mesa Carport PV | 3.6 | 64404 / CPTPV (PV) | 3.6 | 3.6 | 3.5 | 186 | — |
| 81 | Bus 327 (solar) | 100 | 62643 | — | — | 97.8 | 5,173 | — |
| 82 | Bus 326 (solar) | 100 | — | — | — | 97.8 | 5,173 | — |
| 83 | Bus 589 (solar) | 100 | 58466 | — | — | 97.8 | 5,173 | — |
| 85 | Palo Verde | 809.731 | 6008 / 2 (ST) | 1403.2 | 1314 | 809.7 | 136,035 | — |

## 2026-12-14 | Where did the sixteen 100 MW solar ratings come from?

**Finding.** The best explanation is a default rating for mapped solar
plants without a numerical capacity or a successful EIA unit match.
There is evidence for separate map objects at the two buses with three
identical ratings. That does not make them six independent utility plants.
The specific fallback code and original feature IDs remain unverified.

### Published construction versus what we can inspect

The [GridSFM paper](https://arxiv.org/html/2605.04289v1) describes
[OSM plant features](https://arxiv.org/html/2605.04289v1#S3.SS2.SSS1),
[attachment to nearby buses](https://arxiv.org/html/2605.04289v1#S3.SS3.SSS10),
[EIA enrichment and capacity additions](https://arxiv.org/html/2605.04289v1#S3.SS4.SSS4)
and [hourly limits](https://arxiv.org/html/2605.04289v1#S3.SS5.SSS3).
A provisional dispatch fraction and the July 16:00 solar multiplier
describe how much of a rating is used, not how the rating was obtained.
The [published pipeline](https://github.com/microsoft/GridSFM/blob/1ca775fd436d7ce013a1c0ab946e61ac7ef59ad6/power_grid/US/topology_solver_pipeline/PIPELINE_DETAILS.md#L7-L37)
identifies a separate topology stage (`gridsfm_topo`). The solver starts
from a topology JSON. I did not find the upstream capacity parser or
generator-to-OSM crosswalk in the release. The evidence below cannot
distinguish a literal 100 MW default from, e.g., a 1 p.u. placeholder.

Checked the original Arizona snapshots, SHA-256:

- [04h](https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/04h/arizona_model.json): `054d32e6b257989e17388e93e9d92c1f5527819692778d4f0d6ee1d11503ab5b`
- [16h](https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/16h/arizona_model.json): `708b754fe4e52ff50cf7dd7dae1d8274740cf816eeedb43abb20988f817d6965`

The 28 solar IDs agree across snapshots; only `pg`, `qg`, `pmax` and
`capacity_factor` vary. Multiply `pmax_nameplate` by 100 MVA. Nine
EIA-keyed PV units total 469.1 MW, Solana thermal 140 MW, two other
plants 12 MW and sixteen 1 p.u. rows at 12 buses 1,600 MW (72.0% of
2,221.1 MW). None of the sixteen has an EIA plant **and unit** match
or an `eia_injected` flag. Only #81 and #83 have plant references.
Their 100 MW ratings precede our weather modeling. Each has a 1 MW
04h and 52 MW 16h real-power ceiling, and ±32.87 MVAr at both hours.
Week009's 17 PV proxies include these sixteen and the 2 MW #59.

### Plausible source features

All sixteen candidates have `power=plant`, `plant:source=solar` and
**`plant:output:electricity=yes`**, which identifies electrical output
without stating its size. © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
ODbL. Links identify the objects; versions are the ones checked. Distances
are approximate, in the order of the listed features. At each triple
the rows and features match as sets; their internal ordering is unknown.

| GridSFM bus | Solar generator IDs | OSM plant / version | Distance to bus (m) |
|---:|---|---|---:|
| 8 | 20 | [329132704](https://www.openstreetmap.org/way/329132704) v12 | 69 |
| 34 | 61 | [1207813466](https://www.openstreetmap.org/way/1207813466) v1 | 400 |
| 143 | 22 | [342688405](https://www.openstreetmap.org/way/342688405) v4 | 771 |
| 220 | 27 | [361604943](https://www.openstreetmap.org/way/361604943) v3 | 263 |
| 269 | 62 | [1232485300](https://www.openstreetmap.org/way/1232485300) v1 | 924 |
| 326 | 82 | [relation 15684206](https://www.openstreetmap.org/relation/15684206) v1 | 765 |
| 327 | 81 | [relation 15684205](https://www.openstreetmap.org/relation/15684205) v1, ref 62643 | 549 |
| 439 | 66 | [1303181285](https://www.openstreetmap.org/way/1303181285) v1 | 931 |
| 493 | 46 | [907546448](https://www.openstreetmap.org/way/907546448) v2 | 330 |
| 505 | 24, 25, 43 | [343409595](https://www.openstreetmap.org/way/343409595) v3, [343409596](https://www.openstreetmap.org/way/343409596) v3, [667583502](https://www.openstreetmap.org/way/667583502) v2 | 440, 529, 431 |
| 589 | 83 | [deleted relation 15819449](https://www.openstreetmap.org/relation/15819449/history) v1, ref 58466 | 227 |
| 822 | 58, 67, 68 | [1110957623](https://www.openstreetmap.org/way/1110957623) v2, [1361057768](https://www.openstreetmap.org/way/1361057768) v1, [1361057769](https://www.openstreetmap.org/way/1361057769) v1 | 470, 574, 598 |

**How to check.** Use the OSM API 0.6 map around each bus (roughly
1 km each way) and inspect plant tags and object history, including
relations. Compare the mean of way vertices (omit the closing repeat)
or distinct member nodes for relations against the 730 bus positions,
scaling longitude by cosine of latitude. These are nearest-bus checks
against available geometry, not a replay of GridSFM's original spatial
join. Feature versions do not freeze their constituent node coordinates.
For #83 use the three former outer ways, now in the carport relation.
The incomplete statewide extract (`.partial`) contributed no data.

- **Negative controls for the default hypothesis.** The only two solar
  rows without a matched EIA unit that are *not* 100 MW have numeric
  OSM ratings: [Chirreon v4](https://www.openstreetmap.org/way/1108581092/history)
  10 MW → #56 10 MW; [Walmart Casa Grande v2](https://www.openstreetmap.org/way/1153932352/history)
  2 MW → #59 2 MW. A correct tag conversion does not establish that
  the unit operated in July 2024 (see the earlier EIA retirement check).
- **Independent equipment evidence.** #22 has the same name as the
  mapped Polytechnic Ground Mount North. [ASU lists](https://cfo.asu.edu/solar-tracker-1)
  505.68 kW DC and a 500 kW AC inverter for the north array. GridSFM
  assigns 200 times that AC rating. #81's plant ref 62643 corresponds
  to a 2.4 MW EIA campus portfolio, not 100 MW.
- **Repeated rows.** All three Bassham (505) feature centers fall on
  the [Sunshine Acres campus](https://www.openstreetmap.org/way/667583521);
  all three Black Mountain (822) centers fall inside the
  [Hayden-Udall water treatment site](https://www.openstreetmap.org/way/1054420835).
  Together the six polygons cover approximately 3.2 ha for a modeled
  600 MW, roughly 19 kW per square meter. Footprints are a sanity check,
  not a capacity estimator. [ASU](https://news.asu.edu/content/engineering-grads-skills-help-set-stage-growth-childrens-care-home)
  and [Tucson's permit record DP22-0039](https://pro.tucsonaz.gov/address_search/4401/S/TUCSON%20ESTATES/PW)
  document sub-MW projects at those sites, not complete 2024 inventories.
- **Mesa history.** #83 carries ref 58466, the same as relation
  15819449 v1. [Changeset 177399837](https://www.openstreetmap.org/changeset/177399837)
  on 2026-01-19 deleted that relation and added all three ways
  (1156097564, 1156097565, 1156097570) to
  [Mesa Carport PV v4](https://www.openstreetmap.org/relation/15626571/history),
  ref 64404. The latter already has a separate EIA-keyed 3.6 MW
  generator #80 at bus 589. These are distinct historical records;
  do not assign #80's unit to #83. EIA lists 58466 as retired in 2016.

### What the ratings mean for the existing comparison

Read `results/week00{8,9}/short/point.json.gz` only. Locate generator
rows by each request's `identity.ids.gen`, convert `primal.Pg` and
`primal.Qg` to MW and MVAr with the 100 MVA base, and sum MW over
168 one-hour intervals. The denominator includes Solana.

| Dispatched solar (MWh) | Week008 | Week009 |
|---|---:|---:|
| All 28 rows | 114,895.88 | 138,272.43 |
| Sixteen 100 MW rows | 82,766.83 | 101,149.38 |
| Of which: bus 505 | 15,518.78 | 18,909.46 |
| Of which: bus 822 | 15,518.78 | 19,071.40 |

The sixteen rows supply 73.15% of Week009 solar and 18,382.55 MWh
of the 23,376.55 MWh increase (78.64% of the energy difference,
not a share of cost savings). The two triples alone supply 27.47%
of Week009 solar. At peak demand (Friday 17:00 MST), 807.89 of
1,125.04 MW solar comes from the sixteen. They also have ±525.92 MVAr
in combined box limits and together absorbed up to 133.23 MVAr
outside 05:00–20:00 MST in Week009. Changing only active limits
would leave substantial unsupported reactive capability.

Keep both weeks as weather/profile comparisons on the published fleet.
Before interpreting Arizona operating outcomes, request the extraction
date and row-level OSM IDs, raw capacity tags, fallback flags and EIA
overrides from GridSFM. Build a separate 2024 inventory for the modeled
footprint, including missing utility plants, retirement dates, inverter
ratings and whether on-site PV is already netted against demand. Neither
deleting the rows nor combining each triple into one 100 MW generator
is a defensible reconstruction on this evidence. No input or code changes,
new OPF solves or feasibility claims.

## 2026-12-14 | Reconstructing the 2024 solar inventory

**Scope before mapping.** Build a separate statewide equipment inventory and
candidate bus crosswalk for July 15–21, not an in-place edit or an OPF run.
Use 2024 EIA-860 solar unit identity, status and dates as the census; join
USPVDB by plant ID for location. Do not sum USPVDB plant totals across
units. Keep late additions, out-of-service equipment, and unrepresented
plants visible. Compare against all 28 GridSFM solar rows and distinguish
other equipment at a site from a match to a solar unit. Keep the old
ratings and results intact.

Three separate questions: what was built, where could it connect on this
reduced network, and how much of its output belongs on the supply side of
this demand model? Use published interconnections and identifiable station
paths ahead of geographic proxies. Preserve alternative buses and conflicts.
Keep annual EIA-930A visibility and EIA-923 direct use separate from the
July screen. Carry the original nameplates alongside any proposed
equipment corrections. No blanket summer derating or automatic change to
the demand, battery, reactive capability or interchange models.

### Statewide inventory and reconciliation

[Units](SOLAR_UNITS_2024.csv) contain the 2024 EIA-860 Solar Operable
sheet for AZ (150 generators / 109 plants). Retain generator IDs as text;
join to [plants and proposed bus locations](SOLAR_PLANTS_2024.csv) by
`plant`, not name. For July filter units on `july=in_scope`, or plants
on `july_units>0`. Sum plant MW **once per plant**, never after a
one-to-many join to units. All bus numbers are external GridSFM IDs.
Blank means unreported, unassigned, or no corresponding record, not zero.

- The EIA-860 Generator and Solar sheets agree on keys, status, prime
  mover, operating dates, nameplate and summer MW. Year-end OP: 147 units,
  5,336.2 MW. Three additional ASU Tempe units (0.3 MW) are OA in the
  annual file; their exact July availability is uncertain. No Arizona solar
  retirements in 2024 and no July commissioning dates. White Wing (179 MW,
  October), Brittlebush (200 MW, November) and McFarland B (300 MW,
  December) have bus candidates but contribute zero to July.
- July filter: OP and operating before July 2024. This is a vintage
  screen, not an hourly availability check. **106 plants, 144 units,
  4,657.2 MW**: 142 PV units (4,377.2 MW, 5,173.19 MW DC) and two
  concentrating solar generators at Solana (280 MW). Keep Solana outside
  pvlib, including its second 140 MW unit absent from GridSFM.
- [USPVDB](https://www.usgs.gov/data/united-states-large-scale-solar-photovoltaic-database-ver-40-april-2026)
  returned 110 distinct AZ plant IDs. Of 109 EIA plants, 106 join by
  ID. Use the project coordinates of 102 July PV sites; use EIA plant
  coordinates for Agua Fria, Kingman 1 and [Agave](https://newsroom.aps.com/clean-energy-week-2023-new-aps-solar-power-plant-in-service/)
  (no USPVDB match), and for Solana (USPVDB calls it PV). Do not add
  USPVDB-only IDs 57939 and 58466 (retired) or 67291 and 67321 (2025).
  Flag EIA/USPVDB site distances over 5 km and annual AC discrepancies
  over 0.1 MW; neither discrepancy is a reason to duplicate a plant.

| July comparison with the 16h case | Units | EIA MW | Proposed MW |
|---|---:|---:|---:|
| Ten plants with an exact solar unit match, including missing siblings | 17 | 878.4 | 848.4 |
| Plants without a keyed solar generator (96) | 127 | 3,778.8 | 3,457.1 |
| Arizona total, before assignment or load screening | 144 | 4,657.2 | 4,305.5 |

The ten exact matches account for 609.1 MW. The remaining 269.3 MW at
those sites are seven units at Solana, Arlington Valley II, Kayenta
and Mesa Carport. At Sonoran (#65) and Storey (#73) the original keyed
devices are **batteries**, not the missing panels. An entry in
`other_gens` denotes equipment at the plant, never an additional
solar match.

The remaining original 18 solar rows are not additive to the census.
Of the sixteen 100 MW rows above, #81 has a plant-only ASU reference
(62643, direct use), #83 a retired reference, and fourteen have no
unit-level evidence. #59's 2 MW site is also retired. Keep #56
[Chirreon](https://www.solvenergy.com/projects/chirreon) at bus 823 on
the separate project-only list: a credible 10 MW installation, but no
2024 EIA solar key or USPVDB match. Nearest EIA solar coordinates
are over 15 km away. This is a reconstruction of the published
inventory, not an assertion that unlisted generation does not exist.

### Why keep two capacity columns?

`july_nameplate_mw` is the unmodified EIA sum.
`july_equipment_mw` is a proposed project-level AC rating for the next
model. In four cases independent project evidence supports a different
rating. Preserve both; the proposed figure is not a measured export limit.

| Plant | EIA MW | Proposed MW | Evidence |
|---|---:|---:|---|
| Sonoran 66627 | 490 | 260 | [SRP](https://www.srpnet.com/grid-water-management/grid-management/solar-energy), EIA summer 260, DC 261 |
| Storey 65956 | 122 | 88 | Same SRP table, EIA summer 88, DC 89 |
| Wilmot 64426 | 130 | 100 | [TEP](https://www.tep.com/wec/) identifies 100 MW PV plus 30 MW storage |
| Agua Caliente 57373 | 347.7 | 290 | [Clearway's 2024 gross rating](https://investor.clearwayenergy.com/static-files/0ff4ee5c-34ed-4e1a-b1aa-d9d7812df544) and USPVDB agree; use once across three units |

The difference is 351.7 MW. No general substitution of summer MW for AC
nameplate, no automatic subtraction of battery MW, no invented split of
Agua Caliente's reported plant rating among its three units. Other
disagreements remain flagged, including Hyder (32 vs 16 MW) and Gray Hawk
(55 vs 46). [TEP](https://www.tep.com/red-horse-solar/) supports the EIA
51 MW at Red Horse 2 rather than the USPVDB 55 MW. No new inverter MVA
or reactive limits inferred: 132 of the 144 rows lack nameplate power
factor and the available values do not establish nighttime capability.

### Proposed bus assignments

These are hypotheses on a reduced 730-bus network. `nearest` and
`second` always report the geographic alternatives (great-circle km,
Earth radius 6,371 km, ties ordered by external bus ID). `bus` is the
candidate, not a verified connection. The following rules apply in order:

| Rule | July sites | Proposed MW |
|---|---:|---:|
| Named station or supported grid path, checked against an in-service edge | 13 | 2,207.5 |
| Retain the existing keyed solar bus | 9 | 688.4 |
| Other keyed equipment at the same plant, matching a reported voltage | 5 | 159.6 |
| Nearby matching voltage | 16 | 752.2 |
| Geographic proxy only | 61 | 450.4 |
| Unassigned | 2 | 47.4 |

For the last three rules, use the closest voltage match within 1 km
of the closest distance, otherwise the closest bus. Do not assign by
distance alone beyond 15 km. These are screening choices, not GridSFM's
original algorithm. The nearest distances jump from 10.5 km or less to
29.38 km (OE_AZ1, 32.5 MW) and 52.53 km (Bagdad, 14.9 MW). Retain those
two without a bus. Flag alternatives within 0.5 km of the nearest distance
and any mismatch to all listed grid voltages. 62 of 106 sites report only
voltages below the model's 69 kV minimum; missing distribution connections
cannot be inferred from a coordinate. 104 plants have candidate assignments
on 74 buses, totaling 4,258.1 MW on the proposed basis.

**Station and line evidence.** The first rule is an explicit list in
[solar_fleet.py](solar_fleet.py). It includes related project phases
by inference, not just individual documented ties. Distances and the
original assignments remain visible where these differ.

- Agua Caliente: 555 → 176 (Hoodoo Wash). GridSFM circuit key
  `963357_395363010_500.0_0` refers to the [named tie](https://www.openstreetmap.org/way/395363010).
  McFarland A and later B: 771 → 176, consistent with the
  [McFarland interconnection](https://www.caiso.com/Documents/Jan24-2022-CertificateofConcurrence-LargeGeneratorInterconnectionAgmtLGIA-McFarlandSolar-ER22-875.pdf).
- Sun Streams 1 and 2: use 518 → 105, the [Chukar–Hassayampa 500 kV line](https://www.openstreetmap.org/way/345641698),
  rather than #21's original 69 kV bus 769. The
  [agreement, pp. 111 and 119](https://www.caiso.com/documents/dec3-2021-revisedlargegeneratorinterconnectionagrmt-lgia-sdge-sunstreamssolar-er22-540.pdf#page=111)
  describes a shared tie. Apply that location provisionally to Sun Streams
  3 too; its 525 kV EIA value is not an exact match. Map data ©
  [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
- Mesquite 1–5: 495 → 179 on the 230 kV collector side, not the
  nearest unrelated 500 kV plant. The case connects onward via 181/180
  to 105. [CAISO](https://www.caiso.com/documents/jun23_2016_letterorder_lgia-mesquitesolar3_er16-1584.pdf)
  describes the Mesquite 230/500 kV connection to Hassayampa. Treat
  shared siting of the later phases as an assumption.
- Sonoran: 710 → 106, colocated with #65 and consistent with
  [the proposed Jojoba connection](https://www.azcc.gov/docs/default-source/arizona-power-plant-files/siting-hearing-calendar/09-13-11amendednoticeofhearing-162.pdf).
- Eleven Mile and East Line: use Pinal Central 230 kV bus 608, checking
  its transformer to 607. This is a receiving-bus proxy, not a new
  collector line. See [SRP, p. 44](https://www.srpnet.com/assets/srpnet/pdf/about/governance-leadership/district-meetings/20240408_DB_packet.pdf#page=44)
  and [ACC §4.1.13](https://www.azcc.gov/docs/default-source/utilities-files/electric/biennial-transmission-assessment/11th-bta-report.pdf#page=55).
- A lower-confidence example: Red Rock's original **battery** #37
  is on 500 kV bus 239. The voltage rule suggests 115 kV bus 218
  for the PV. Check the common connection before adopting that split.
  Agave (147), West Line (81), Central Line (828) and Saint (391)
  are also voltage proxies, not documented interconnections.

### Load, imports and on-site use

The [county shape experiment](../data_sources/LAB_NOTES.md)
redistributed a synthetic bulk demand (AZPS plus 0.1111 × PACE).
Geographic location, grid connection and accounting area are different.
The 2024 EIA-860 plant balancing areas break down as follows:

| Area | July plants | EIA MW | Proposed MW |
|---|---:|---:|---:|
| AZPS | 40 | 1,199.2 | 1,199.2 |
| SRP | 16 | 1,474.9 | 1,210.9 |
| TEPC | 35 | 492.2 | 462.2 |
| WALC | 7 | 160.7 | 160.7 |
| CISO | 8 | 1,330.2 | 1,272.5 |

No PACE solar keys. Neither physical location in Arizona nor the EIA
area label settles deliverability to the modeled loads. For example,
2024 EIA-930A schedule 4 lists Sun Streams 1 as a CISO dynamic import
and GRID records an APS relationship. Keep the export question open.
See [EIA's conventions](https://www.eia.gov/electricity/930-content/about.html).

- Schedule 2 matches 130 of 144 July units (4,496.5 MW nameplate)
  by plant and unit. Its accompanying EIA-860 fields use the preliminary
  August 2025 inventory; use only the BA reporting association here.
  Absence (including Kayenta and Apache) does not establish on-site use.
- 23 units have a net-metering agreement, 21 of those appear on schedule 2.
  Mesquite 4 reports only 0.6 MW DC net-metered versus 66.15 MW DC;
  its EIA-923 plant reports 134,359 MWh of annual resale. Do not exclude
  the whole installation on that flag alone.
- In EIA-923 schedules 6/7, ASU Tempe (1,085 MWh) and Mesa Carport
  (5,922 MWh) report all gross generation as direct use with no incoming
  electricity or sales/transfers. Flag their combined 6.7 MW for exclusion
  from an independent bulk supply model pending the demand decision.
  A blank disposition means no record, not zero direct use. These are
  annual, plant-level accounting checks; no hourly netting inferred.

Before another week: choose the accounting boundary and treatment of
exports, validate the large voltage-only candidates and proxy collectors,
resolve PV/storage shared export and reactive limits, then prepare new
availability series. Do not apply a second rooftop subtraction or add
the inventory to the original 28 rows. The 4,305.5 MW is a geographic
estimate, not an OPF-ready supply limit or a feasibility claim.

### Rebuild and checks

From the repository root. Keep the original 16h
[model](../README.md#reproduce-from-a-clone) in `results/inputs/`. Relative
to the Arizona folder, use the [2024 EIA-860 archive](https://www.eia.gov/electricity/data/eia860/archive/xls/eia8602024.zip)
at `results/battery_sources/eia8602024.zip`, [EIA-923](https://www.eia.gov/electricity/data/eia923/archive/xls/f923_2024.zip)
at `results/generator_sources/f923_2024.zip` and
[EIA-930A](https://www.eia.gov/electricity/930-content/EIA_930A_2024_with%20layout.xlsx)
at `results/generator_sources/EIA_930A_2024.xlsx`. The first command
caches the [Arizona USPVDB query](https://energy.usgs.gov/api/uspvdb/v1/projects?p_state=eq.AZ&order=eia_id,case_id)
as `results/solar_inputs/az_projects.json` if absent. Omit `--fetch` for
offline reconstruction. All inputs are hash checked. If the API changes,
retrieve the original cache rather than treating a new release as the
same source. The two CSVs can be read without source files or Python.

```sh
uv run --no-project --python 3.12 --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.generator_sources.solar_fleet --fetch
uv run --frozen --extra dev --with openpyxl==3.1.5 pytest -q experiments/gridsfm_arizona/test_solar_fleet.py experiments/gridsfm_arizona/test_solar_inputs.py
```

Default is compare-only; `--create` writes missing tables, never replaces
them. The offline rebuild matched both files byte-for-byte. Independent
review reconciled all units and plant totals to EIA. Six focused tests
passed including original Week009 inputs, source reconstruction, duplicate
key and missing tie rejection. Ruff lint and format checks passed.

- Plant CSV SHA-256: `66a4d19c8ea1b08e91c84ae2cbf6e16ca0a2bbbad6364b2394fa8157a3c66585`.
- Unit CSV SHA-256: `038df973e47c7964aa0deb6d694512a50e4308aa0fd2328fbbb31cc1158fb5f4`.

No solver invocation, new hourly profiles or changes to the case or
earlier experiments.

## 2026-12-14 | Which solar serves the modeled load?

**Decision pending.** The July inventory describes equipment in Arizona.
The study load describes two pieces of balancing-area demand. They do
not cover the same customers. A plant can be physically connected in
Arizona, sell its output to California and still contribute to flows on
Arizona lines. A customer installation can reduce the measured load
before the optimizer ever sees it. The remedies are different.

### Reconstructing the load boundary

For July 15–21 MST, [week_inputs.py](../week_inputs.py) uses hourly
AZPS demand plus 0.1111 times PACE. The latter factor reproduces the
GridSFM snapshots, not a measured Arizona share. The [county
allocation](../county_inputs.py) changes the intra-area hourly split,
preserving each area's hourly total and each bus's weekly energy. It
uses TSGAM shapes upstream of rooftop subtraction as *weights*.
All 336 source demands match the fresh EIA query. In the saved Week009
point, `100 * (sum(Pg[:,t]) - sum(p[:,t]))` (generation including
signed storage minus net bus injections) recovers each hourly target
within 4e-11 MW.

| EIA-930, MWh | Demand | Net generation | Net interchange (+ out) |
|---|---:|---:|---:|
| AZPS | 1,006,399 | 593,809 | −412,590 |
| PACE (whole area) | 1,213,807 | 1,185,020 | −28,787 |
| SRP | 1,009,376 | 1,435,016 | +425,642 |
| TEPC | 373,554 | 337,902 | −35,652 |

The resulting **1,141,252.96 MWh** peaks at **8,838.681 MW** on Friday
July 19, 17:00–18:00 MST. For scale, AZPS + SRP + TEPC sum to
2,389,329 MWh, peaking at 18,768 MW in the same hour. That sum is
neither a state total nor a proposed substitute. SRP alone serves
about as much energy as AZPS, yet its 1,210.9 MW of solar is in the
reconstruction without an explicit SRP load target.

[EIA defines demand](https://www.eia.gov/electricity/930-content/about.html)
as metered net generation less net exports. This closes hourly for AZPS
and PACE. AZPS was a net **importer in all 168 hours**, even while
delivering energy to CAISO over the week. The GridSFM 2,100 MW
interface is internal to the two load groups; there is no external
California withdrawal or import source in Week009. The archived AC
balance is approximately 1,148,908 MWh nonbattery generation =
1,141,253 bus withdrawals + 5,689 branch losses + 1,966 net battery
charging. Treating BA demand as bus load is a modeling choice. For a
historical balance, first reconcile losses and storage already included
in the metered demand with the losses and storage modeled explicitly.

### The California evidence

I compared both reports of each EIA-930 interchange pair, negating the
CISO side so both columns below are **positive toward CAISO**. Each
pair has 168 hours on each side. PACE, TEPC and GRID did not return
bilateral CISO series in these queries; absence is not a zero reading.

| Net energy, MWh | Other BA reports | CISO reports, sign reversed |
|---|---:|---:|
| AZPS → CISO | +103,504 | +73,332 |
| SRP → CISO | +74,940 | +118,415 |
| WALC → CISO | −26,406 | −7,399 |
| Three pairs, full week | +152,038 | +184,348 |
| Same pairs, 00:00–05:00 MST (35 h) | +80,070 | +65,420 |
| Same pairs, 11:00–16:00 MST (35 h) | −15,295 | +9,477 |

Even the **sign** of the pooled midday exchange differs. These are
all-fuel net exchanges for three BA pairs, not Arizona's state-border
flows, the whole California market, or generator deliveries. EIA
describes differences in reporting pseudo-ties and dynamic schedules.
The data do not identify the cause of this particular discrepancy.
Do not average the reports or use either to scale the solar curves.

Annual purchases tell us more about the intended customers. I matched
four 2024 FERC Form 1 schedule 326 sellers by name to EIA-923 page 1
SUN annual net generation. MW below are the July equipment estimates.

| Plant (EIA ID) | MW | Purchaser | Nonstorage purchases, MWh | Plant net generation, MWh |
|---|---:|---|---:|---:|
| Agua Caliente (57373) | 290 | PG&E | 653,151 | 656,051 |
| Mesquite 1 (57707) | 170 | PG&E | 400,769 | 401,380 |
| Mesquite 2 (60307) | 100 | SCE | 276,765 | 276,649 |
| Arlington Valley Solar II (57680) | 129 | SDG&E | 339,917 | 341,155 |
| Total | 689 | | 1,670,602 | 1,675,235 |

The sums agree within 0.3%. Mesquite 2 purchases slightly exceed
reported generation. These are corroborating annual records, not
exact fractions of hourly generation. Arlington Valley II is especially
instructive: its EIA-860 area and EIA-930A schedule 2 units say AZPS,
but schedule 4 lists a CISO pseudo-tie for 127 MW and
[SDG&E lists the contract](https://www.sdge.com/sites/default/files/regulatory/2019_Final%20RPS%20Plan%20Public%20Version.pdf#page=76).
Keep 129 MW of equipment distinct from that 127 MW arrangement.

Three more projects bring the California-linked group to **1,051.5 MW**
on the same basis: [Mesquite 3, WAPA / Navy](https://www.energy.gov/sites/prod/files/2016/03/f30/3.22.16%20WAPA%20Final%20Budget%20Testimony.pdf#page=6)
(60308, 150 MW), [Mesquite 4, Modesto](https://efiling.energy.ca.gov/GetDocument.aspx?DocumentContentId=91241&tn=255421#page=22)
(65962, 52.5 MW) and [Sun Streams 1, SCE](https://docs.cpuc.ca.gov/PublishedDocs/Published/G000/M163/K193/163193331.PDF#page=2)
(60827, 160 MW). The latter is a CISO dynamic import on schedule 4.
These are project or contract links, not a claim that their full
ratings were exported. Do not apply one rule across a shared collector:
[Mesquite 5](https://www.sec.gov/Archives/edgar/data/764622/000076462225000023/pnw-20241231.htm)
and [Sun Streams 3](https://www.longroadenergy.com/portfolio/sun-streams-3/)
have APS arrangements.

Two further CISO plants, **350 MW**, need a separate decision.
[Sun Streams 2](https://www.longroadenergy.com/portfolio/sun-streams-2/)
(63440, 150 MW) has a Microsoft arrangement; a
[resource adequacy contract](https://docs.cpuc.ca.gov/PublishedDocs/Efile/G000/M548/K970/548970011.PDF#page=20)
does not locate energy deliveries. [McFarland A](https://www.aes.com/sites/vault/files/2025-05/2024-annual-report-wrap-10-K-FINAL.pdf#page=28)
(66636, 200 MW) lists BP. The SCE and SDG&E McFarland A entries
have demand charges but zero purchased energy. Neither plant is
assigned a California energy quantity here.

### On-site use and the risk of counting generation twice

- The strongest on-site evidence is the two direct-use-only records
  above (62643 and 64404, **6.7 MW**). The 7,007 MWh is from the annual
  disposition table, not inferred hourly output. Keep them out of the
  bulk fleet pending a meter-level reconciliation. A plant appearing
  in a BA inventory does not establish how host consumption is metered.
- Screen EIA-923 schedules 6/7 for positive retail sales with no resale,
  tolling or other outgoing energy. Retain [Eleven Mile](https://media.srpnet.com/rsted-and-srp-celebrate-commencement-of-largest-co-located-solar-and-battery-storage-project-on-salt-river-project-power-grid/)
  (66263, 300 MW) as grid-connected. The other 22 sites total 45.3 MW;
  21 appear on EIA-930A schedule 2. Retail sales alone do not establish
  behind-the-meter use. IDs: 57524, 58037, 58292, 58293, 58516, 58517,
  58539, 58543, 58632, 58708, 58709, 60230, 60684, 60685, 60822, 61104,
  62075, 63531, 64384, 64580, 65185, 68623.
- Six more sites (23.8 MW) have host or low-voltage indications despite
  outgoing sales: [Arizona Western College](https://www.azwestern.edu/about/history)
  (57765), [Davis-Monthan](https://www.dm.af.mil/Media/Press-Releases/Article/314634/d-m-awards-solar-photovoltaic-utility-contract-to-sunedison/)
  (59779), and 61199, 67821, 67824, 68433 (0.48 kV). Check meters before
  assigning these. Neither host type nor a net-metering flag is enough
  to remove a wholesale generator.

The old result shows why this matters. Using the Week009 request's
ordered generator IDs and `100 * sum(Pg[g,:])` in the saved point,
#21 (Sun Streams 1) and #78 (one Arlington unit) supplied 10,124 and
1,952 MWh. #80 (Mesa) and #81 (the 100 MW ASU reference) supplied
152 and 6,188 MWh. The last exceeds the Tempe site's entire reported
2024 direct use in one simulated week. This comparison diagnoses the
old proxy; it does not measure a historical export or a cost saving.

### A candidate accounting screen, not a change to the case

Apply these disjoint groups to the July rows of the plant CSV, using
`july_equipment_mw`. The first two together are the eight CISO plants
plus Arlington. The small-site groups are independent of those nine.

| Treatment for a conservative benchmark sensitivity | Sites | Units | MW |
|---|---:|---:|---:|
| Hold: California purchaser or project link | 7 | 24 | 1,051.5 |
| Hold: other CISO, energy destination unresolved | 2 | 2 | 350.0 |
| Hold: missing credible bus (57790, 63349) | 2 | 2 | 47.4 |
| Hold: annual direct use only | 2 | 10 | 6.7 |
| Review: retail screen | 22 | 24 | 45.3 |
| Review: other host / low voltage | 6 | 10 | 23.8 |
| Remaining candidate equipment | 65 | 72 | 2,780.8 |
| Geographic total | 106 | 144 | 4,305.5 |

Holding the four better-defined groups leaves 2,849.9 MW. Setting
aside the 69.1 MW still under meter review leaves **2,780.8 MW**
(2,500.8 PV and 280 solar thermal at Solana). These are alternative
screens, not bounds on local capacity. Of the latter, just **1,018.8 MW**
is AZPS-coded; 1,202.2 SRP, 431.6 TEPC and 128.2 WALC remain.
Thus even the conservative screen is a synthetic supply pool. Applying
a scalar ratio of modeled to regional load would not correct this.

Availability is a separate check. On the 65 sites, EIA-923 page 1
SUN net generation for July is missing for FRB (57930, no SUN row)
and Agave (67964, dot); La Senita (57556) and Rio Rico (59044)
report zero. Resolve these before using July energy for calibration.
A monthly zero is not proof of a particular weekly outage.

### Recommended next step

1. Keep Week009 as the controlled benchmark. Before another run, build
   a **168-hour ledger** for the territory of interest, with each plant,
   load, storage resource and interchange assigned once. For a utility
   study, ask for the served loads, contracted shares, scheduled tie
   deliveries and the metering conventions for embedded generation,
   losses and storage. Reconcile the rest of the fleet and imports too;
   do not simply substitute the three-BA load into this reduced network.
2. With net demand fixed, leave embedded production implicit. To model
   it explicitly, first add back the same historical embedded profile
   at the host, then inject the modeled production once. For example,
   a 10 MW host supplied by 3 MW on site withdraws 7 MW. Use 7 alone
   or 10 with 3 supplied, never 7 with another 3 supplied. Verify the
   reactive load and inverter assumptions separately. Do not subtract
   a rooftop profile from the current totals.
3. For external sales, omit the external share and its delivery from
   a local-only comparison, or include both the plant injection and
   the corresponding delivery at a justified boundary bus if line
   loading matters. Excluding both loses through-flows. Do not reduce
   local demand for an export. Account for shared interconnection
   limits, co-located storage and any imports backing the schedule.
   If using measured interchange, check which deliveries it already
   contains. Check hourly generation + battery discharge + imports =
   customer load + network losses + charging + exports, reporting the
   residual separately rather than forcing it into PV.

### Data trail for this check

Use the EIA-860, 923 and 930A files and inventory hashes above.
[Form 1, PUDL v2026.12.0, schedule 326](https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/v2026.12.0/out_ferc1__yearly_purchased_power_and_exchanges_sched326.parquet)
SHA-256 `87dddbc3ef2d37eaa5ccc7bc9a8eb2dab2f7052374385e52cd25c19acc720a22`.
Select `report_year = 2024`, `purchased_other_than_storage_mwh`,
`utility_name_ferc1` and `seller_name`: agua caliente solar, mesquite
solar, mesquite solar 2, llc, and arlington valley solar ii llc (four
records; Mesquite 1 attribution by seller and energy, not a plant ID).
Do not join the generic “sun streams” seller to every project.

[EIA-930 hourly API](https://www.eia.gov/opendata/browser/electricity/rto/interchange-data),
`/v2/electricity/rto/{dataset}/data/`, hourly, value, length 5000,
UTC hours **ending** 2024-07-15T08 through 2024-07-22T07 inclusive.
Caches under `results/generator_sources/{key}_20240715-21.json`.
Set B = AZPS, PACE, SRP, TEPC, WALC, CISO, GRID. Require unique
reporter/series/hour keys; check row count against API total and
all 168 hours before using a series. GRID has no D; some SUN series
are incomplete. Do not fill gaps with zeros.

| Key | Dataset and facets | Rows | Raw SHA-256 prefix |
|---|---|---:|---|
| region | region-data, respondent B, type D/NG/TI | 3,360 | 502201c4e06213e2 |
| sun | fuel-type-data, respondent B, fueltype SUN | 1,165 | 3dcac476eab38703 |
| ca | interchange-data, fromba B except CISO, toba CISO | 504 | aeca14cf533de1a7 |
| rev | interchange-data, fromba CISO, toba B except CISO | 504 | 8bd2f2135af0c2c5 |
| grid | interchange-data, fromba GRID, all destinations | 672 | 8313216b8ded4920 |

Source checks and historical point arithmetic only. No OPF runs,
new hourly input arrays, dispatch changes or edits to the inventory.

## 2026-12-14 | Conventional generation for a state boundary

The [county demand check](../data_sources/LAB_NOTES.md#2026-12-14--reconstructing-demand-for-an-arizona-boundary)
requires revisiting **how much of each plant is represented**, not just
where to locate missing sites. This is a physical inventory; it makes
no claim on the output for particular customers.

### Which capacity is missing?

In the 2024 EIA-860 generator workbook above, filter the Operable
sheet to AZ, status OP, operating date before July 2024 and prime movers
CA, CS, CT, GT, IC, ST, HY or PS. Include nuclear and biomass; separate
conventional and pumped hydro from thermal generation. This intentionally
excludes wind, solar, batteries and standby units. Match on plant code
and generator ID, not plant name or closest bus. MW, rounded:

| July operating inventory | Units | Nameplate | Net summer |
|---|---:|---:|---:|
| Thermal including nuclear and biomass | 163 | 24,318.2 | 21,182.7 |
| Conventional hydro | 33 | 2,716.8 | 2,717.6 |
| Pumped hydro | 6 | 194.1 | 216.3 |
| Total, 49 sites | 202 | 27,229.1 | 24,116.6 |

Of 38 non-solar, nonbattery GridSFM rows, 35 have exact unit keys
at 33 sites. The other three are #13, #38 and #70 (299.8 MW combined).
Compare the **same EIA ratings** for coverage, not the source case's
8,182.831 MW or Week009's 7,795.923 MW limits:

| EIA unit relationship to case | Units | Nameplate MW | Summer MW |
|---|---:|---:|---:|
| Direct plant and unit match | 35 | 8,437.0 | 7,533.8 |
| Other units at those same sites | 127 | 14,799.8 | 12,844.0 |
| All remaining sites, including plant-only references | 40 | 3,992.3 | 3,738.8 |

Exact keys cover 31.2% of the summer capacity; they do not establish
that other rows represent zero equipment. Some are aggregates. Trace
#70 and the other unkeyed rows before replacing or adding equipment.
The largest gap by far is at known sites. For example, Springerville's
#29 has 458.1 MW vs 1,619 MW summer across the site's thermal units.
Glen Canyon #35 has 165 MW vs 1,312 MW at the plant. The Arizona
portion of Hoover (8902) has 1,039.7 MW summer without an exact key.
These are not dispatch recommendations; check allocations and water
budgets, including pumping, separately.

**Combined cycles are the first tractable correction.** All 31 component
IDs in [BLOCKS.json](BLOCKS.json) have July EIA-923 page 4 records.

| Scope | Nameplate MW | Summer MW | July net MWh |
|---|---:|---:|---:|
| 11 directly keyed components | 2,889.7 | 2,463.9 | 1,389,831 |
| 20 other components of those blocks | 3,612.2 | 3,118.8 | 1,869,377 |
| 11 complete blocks | 6,501.9 | 5,582.7 | 3,259,208 |

Week009 applied each block's summer/nameplate **ratio** to the original
row. Its 11 resulting limits total 2,502.792 MW, distinct from both
EIA columns. Even running at those limits for 744 hours yields at most
1,862,077 MWh. That is consistent with representing only part of each
plant; it cannot reproduce the combined output of the whole blocks.
For a state model, replace each component proxy with a documented block
equivalent **once**. Rebuild the minimum, commitment assumption, fuel
curve, ramp and reactive capability; do not scale the active MW limit
alone. A full block may also need a different collector connection.

An independent July energy check uses EIA-923 page 1, not page 4 plus
page 1. Sum numeric July net MWh by AZ plant and prime mover across
fuel rows (exclude 99999). This reporting population includes a standby
site (54594, 6 MWh) and estimates; one West Phoenix GT distillate entry
is missing. The above mover groups give 10,676.687 GWh thermal,
502.850 conventional hydro and 37.896 pumped hydro. The resulting
11,217.433 GWh plus 1,211.149 utility solar, 217.657 wind and −26.016
other agrees within rounding with EIA's published July 12,620.224 GWh.
The current case has no wind category. EIA-860 has eight operating WT
units (1,071.5 MW) and 28 BA battery units (1,774 MW) with the same
date/status filter, compared with 12 modeled batteries (866 MW).
Battery MW is not extra net generation over a cyclic week. Check which
storage shares a connection with wind or solar before mapping it.

### Ownership is a cross-check, not an hourly schedule

- Palo Verde (6008) has 3,937 MW summer. APS and SRP own 29.10%
  and 17.49% respectively; the case allows 2,212.931 MW from two rows.
  Neither the APS + SRP share (about 1,834 MW) nor the case limit
  determines actual Arizona deliveries. The July nuclear total is
  2,922.919 GWh. EIA-930A schedule 4 lists El Paso Electric and LADWP.
- Conversely, APS, SRP and TEP each own shares (63%, 10%, 7%) of
  Four Corners 4 and 5 (2442) in New Mexico. These units are on
  AZPS schedule 2 but outside a geographic Arizona production total.
- The EIA-860 Ownership sheet rows 670–690 and 379–388 document those
  interests. EIA-930A schedule 4 rows 45, 62 and 75 also list CISO
  dynamic imports from Arlington Valley gas (565 MW), Griffith (570)
  and Mesquite (625). None of these MW entries is an hourly export.
  Count the in-state generator and its external delivery consistently.

### Supply screen before any new run

For each hour I added all 38 Week009 limits (including summer-adjusted
combined cycles), all 866 MW of battery discharge regardless of SoC and
the archived 28 solar ceilings from [solar_inputs.py](../solar_inputs.py).
This is an intentionally generous upper bound on the existing case,
before line, voltage and loss constraints. The following is arithmetic
on the trial load series, not observed unserved energy or evidence of
a shortage in Arizona.

| Trial withdrawals | Hours above limit | Max gap MW | Minimum weekly energy gap, GWh |
|---|---:|---:|---:|
| Week009 | 0 | 0 | 0 |
| Raw county estimates | 109 | 8,098 | 489 |
| Retail timing proxy | 168 | 10,016 | 1,031 |

Weekly column: positive part of total demand less 168 × 7,795.923 MWh
and 138,272.434 MWh solar. A cyclic battery cannot supply net energy,
so the weekly column is **not** the sum of the hourly excesses. The
hourly calculation permits impossible sustained discharge as a check
in favor of the existing fleet. Even granting **all 4,305.5 MW** of
reconstructed solar at every hour, including night, in place of the
original solar, the current conventional and battery limits would
still leave 66 raw or 109 proxy hours above that ceiling. This rules
out a solar-only correction for either in-memory load trial.

Do not backfill these differences with assumed imports. They include
missing in-state production and a change in the population served.
The statewide EIA inventory likewise cannot be substituted at full
availability and interpreted as a feasible supply. No OPF run or
change to the existing limits.
