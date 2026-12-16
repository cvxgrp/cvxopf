# Arizona hourly inputs — 2026-12-11

**Can we extend the two July 15, 2024 snapshots to a day?** Yes for
demand, with one important time choice. The two groups of loads reproduce
the published numbers at **different UTC hours**. For a storage study I
would use one synchronized clock and retain the original snapshots as
separate checks. Solar availability needs modeling.

## Recovering the demand allocation

I joined the [04h](../snapshots.py) and [16h](../inputs.py) GridSFM files
by load ID, checked bus identity, and grouped the 730 loads by the ratio
of morning to afternoon active demand. The reactive ratios give the same
partition. The `load` table is in per unit on 100 MVA; the `bus` table's
zero demands are not the loads. All eight listed interface branches cross
the partition. The groups are inferred, not labeled service territories.

| Loads | 04h/16h ratio | 04h MW | 16h MW | Reconstructed from EIA-930 |
|---:|---:|---:|---:|---|
| 668 | 0.6520408163 | 4,473 | 6,860 | AZPS at UTC hours ending 11 and 23 |
| 62 | 0.7174214418 | 689.9310 | 961.6816 | 0.1111 × PACE (6,210 and 8,656) at UTC hours ending 10 and 22 |

The [GridSFM paper, §3.5](https://arxiv.org/html/2605.04289v1#S3.SS5)
describes the census allocation and uses PacifiCorp East (PACE) for the
PACW label on this interface. The [EIA reference tables](https://www.eia.gov/electricity/930-content/EIA930_Reference_Tables.xlsx)
list Arizona time for AZPS and Mountain time for PACE. In July these are
UTC−7 and UTC−6. Matching the same local hour ending in each series
explains both snapshots. The JSON timestamps alone have no offset.
The multiplier 0.1111 is inferred from both pairs, not a verified utility
load share. Do not additionally multiply by `ba_coverage_pct` (83.6%).

I queried the [EIA-930 demand API](https://www.eia.gov/opendata/browser/electricity/rto/region-data)
and [generation by fuel](https://www.eia.gov/opendata/browser/electricity/rto/fuel-type-data)
with frequency `hourly`, data `value`, respondents `AZPS, PACE`, UTC
`2024-07-15T07` through `2024-07-16T07` inclusive, and respectively
`type=D` and `fueltype=SUN`. Both demand series returned 25 distinct hours.
[EIA's convention](https://www.eia.gov/electricity/930-content/about.html)
is hour ending: MWh divided by one hour gives mean MW. Arizona's first
interval [00:00, 01:00) ends at 08 UTC. Two reconstructions from that query:

| Choice | 04h MW | 16h MW | Day MWh |
|---|---:|---:|---:|
| Each reporting area's local hours ending 1–24 | 5,162.9310 | 7,821.6816 | 158,076.6841 |
| Both at UTC hours ending 08 through next-day 07 | 5,135.0449 | 7,830.0141 | 158,042.7986 |

For each group, multiply each 16h load's P and Q by the group's hourly
MW divided by its **published** 16h MW. This preserves the spatial shares
and Q/P = 0.4259982 (0.92 power factor). It produces a synthetic system
with two demand shapes, not statewide demand or measured substation loads.
Do not add other Arizona balancing authorities or equate the modeled
interface sum to reported interchange.

## What can supply solar availability?

GridSFM applies a common seasonal profile ([§3.5.3](https://arxiv.org/html/2605.04289v1#S3.SS5)):
all 28 online solar units have availability of 1% at 04h and 52% at 16h,
or 22.211 and 1,154.972 MW out of 2,221.1 MW. These are upper bounds,
not generation observations. No generators are labeled wind.

| Solar rows | Case nameplate MW | What I could trace |
|---|---:|---|
| 9 PV | 469.1 | EIA plant and generator IDs |
| 1 concentrating solar | 140 | Solana, plant 56812, GEN 1; thermal storage, not PV |
| 3 plant references only | 202 | `ref_us_eia` 57939, 62643, 58466 |
| 15 without either EIA field | 1,410 | Fourteen rated exactly 100 MW; no confirmed asset mapping |

All 13 candidate IDs returned Arizona facilities in the
[USPVDB query](<https://energy.usgs.gov/api/uspvdb/v1/projects?eia_id=in.(56812,57680,57795,59634,60413,60827,60964,61268,64404,64426,57939,62643,58466)&select=eia_id,p_name,p_year,p_cap_ac,p_state&order=eia_id>).
A plant match does not validate a generator rating: plant 62643 reports
2.4 MW AC versus 100 MW in this model. [EIA-930A 2024, schedule 2](https://www.eia.gov/electricity/930-content/EIA_930A_2024_with%20layout.xlsx)
lists two 140 MW Solana units and shows other represented generators
reporting under SRP, TEPC and GRID. AZPS solar generation is not the
modeled fleet's available PV. It includes 104 MWh in the last Arizona
hour; PACE has three missing solar records (UTC 04–06 next day).
Missing values are not observed zeros.

## Reusing the regional modeling work

- The regional animation illustrates the method. Its 407-county map uses
  uncalibrated August 2020 demand, and its 2019–20 comparison uses another
  archive. The inspected REGROW reconciliation inputs contain all 15
  Arizona counties (744 hourly UTC rows, August 2020), with separate gross
  demand and distributed solar. The inspected utility and distributed PV
  panels cover 2018–22. None supplies the requested 2024 day.
- For a weather-driven scenario use [NSRDB GOES CONUS](https://developer.nlr.gov/docs/solar/nsrdb/nsrdb-GOES-conus-v4-0-0-download/)
  (2024, 2 km, 5 min; UTC, include leap day) and [pvlib](https://pvlib-python.readthedocs.io/)
  to estimate available AC power. Average over the same physical hours.
  Preserve case nameplates. Flag bus-location proxies and assumed PV
  geometry; choose a separate Solana profile. Keep the published caps
  for snapshot replay only.
- If spatial diversity matters, obtain county weather and compatible
  TSGAM fits for 2024, allocate counties to buses with documented weights,
  and reconcile to the chosen group targets. [REGROW's distributed solar
  workflow](https://github.com/slacgismo/regrow/blob/main/data/EIA861M_SmallScaleSolar.md)
  can use [2024 EIA-861M](https://www.eia.gov/electricity/data/eia861m/)
  monthly estimates, not hourly meter data. Bulk demand already reflects
  behind-the-meter production: subtract distributed solar once from gross
  demand, or use bulk demand as supplied. Do not subtract it again.

**Next decision:** choose the clock and unresolved solar proxies before
freezing input versions, timestamps and a bus-level allocation table.
See also [battery inventory](../battery_sources/LAB_NOTES.md). This was
a read-only data check; I did not save API responses, fit models or run OPF.

## 2026-12-11 — Frozen inputs for the synchronized day

The [day plan](../DAY_PLAN.md) selects a single Arizona clock and a
common solar proxy. I fetched the two small responses identified by
[DAY_INPUTS.json](../DAY_INPUTS.json) into ignored `results/day_inputs/`.
For each UTC interval [t, t+1h), pair [NASA POWER](https://power.larc.nasa.gov/docs/faqs/other/)
at **t** with EIA demand at **t+1h**. This demand query contains 48 values
(two authorities × 24 hours). The two UTC calendar days of POWER data
give 48 hours, of which 24 overlap the local day. No gaps or fills.

- The 730 load IDs are not bus IDs: 719 differ. Load 611, for example,
  serves bus 12. I joined 04h/16h by load ID and sorted by numeric bus ID.
  The synchronized day has **158,042.7986 MWh** of demand. HE04 and HE16
  match the synchronized row above; the distinct local-hour checks recover
  both published group totals.
- Phoenix GHI totaled **7,854.64 Wh/m²**, peaking at 978.28 Wh/m² in
  [12,13) local. Dividing by 1,000 Wh/m² and capping at one yields
  **17,445.940904 MWh** available across all 28 solar units, including
  Solana. This assumption ignores site differences and solar thermal
  storage. Night caps are zero. The 16h solar cap is not a calibration
  target: HE16 uses 713.15 Wh/m², while [16,17) uses 522.72 Wh/m².

[load_day()](../day_inputs.py) works offline with the two verified models
and the tracked file. Array hashes use C-order little-endian float64:
time × bus for MW and MVAr, solar generator × time for per-unit caps.
The [tests](../test_day_inputs.py) check the original responses when cached,
coordinate ordering, clocks, units, fills, altered inputs and rejection of a
changed Q ratio. No solves. To inspect a fresh response independently,
download the recorded queries as `eia.json` and `power.json` into a separate
directory (supply an EIA key via the `X-Api-Key` header) and compare
`from_raw(directory)` rows and array hashes. Raw bytes may change, e.g.
POWER includes server timings. Leave the original frozen inputs intact.

## 2026-12-11 — Extending the synchronized inputs to July 15–21

I queried the same sources for the entire week rather than repeating the
first day. The [weekly record](../WEEK_INPUTS.json) contains both URLs,
raw SHA-256 values, source versions, UTC interval boundaries, the 168
joined rows, external IDs and array hashes. The original public responses
are in ignored `results/week_inputs/{eia,power}.json`. No filling was needed:
EIA returned 336 demands (AZPS and PACE, UTC hours ending July 15 08
through July 22 07); NASA returned 192 hours covering eight UTC dates,
including all 168 starts (July 15 07 through July 22 06).

| July 2024 (Arizona) | Demand MWh | Phoenix Wh/m² | Solar available MWh |
|---|---:|---:|---:|
| Mon 15 | 158,042.80 | 7,854.64 | 17,445.94 |
| Tue 16 | 161,857.20 | 7,790.58 | 17,303.66 |
| Wed 17 | 165,368.63 | 7,183.36 | 15,954.96 |
| Thu 18 | 165,798.28 | 6,458.70 | 14,345.42 |
| Fri 19 | 169,426.61 | 7,804.25 | 17,334.02 |
| Sat 20 | 168,016.33 | 7,400.17 | 16,436.52 |
| Sun 21 | 152,743.12 | 7,237.57 | 16,075.37 |
| **Week** | **1,141,252.96** | **51,729.27** | **114,895.88** |

[load_week()](../week_inputs.py) uses the first day's verified load groups
and nameplates, with the new hourly values. Every July 15 MW, MVAr and
solar cap matches the earlier day's array entry exactly. Demand peaks
at 8,838.681 MW in [17,18) on Friday. Solar availability remains a
single-location proxy, not realized dispatch. The [weekly checks](../test_week_inputs.py)
recreated the record from the original responses and rejected missing,
duplicated, filled, reordered and repeated inputs. All 16 day and week
input tests and Ruff checks passed; no optimization in this data step.

## 2026-12-14 | County shapes for the July week

**Which data did we use?** The Arizona archive listing had 60 load files
across 15 counties: R, C, sector totals and Estimate_2018 only. The
documented Maricopa 2024 estimate returned HTTP 404. The full weather
listing covered 2018–25. With owner approval, I used the local
[reconstruction](county_estimate.py) instead of substituting 2018 demand.
The bucket URL is deliberately not published here. The raw inputs, source
snapshot and county outputs are cached in ignored `results/county_inputs/`.
[File hashes, model settings and clocks](../COUNTY_INPUTS.json).

**Method.** I followed the [archive builder](https://github.com/eudoxys/archive/blob/1a60ec56e415f9581f2ed182f289ff0726ca56bc/archive/loads.py#L437-L451)
and pinned [Eudoxys estimator](https://github.com/eudoxys/loads/blob/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads/estimator.py).
The only adapters supply offline frames: use the archived hourly weather
and sum the 2018 residential, commercial, industrial and agricultural
columns (transportation is zero). Check this sum against the supplied
total. Use temperature in °F and relative humidity in percent, TSGAM with
the archive's cluster-specific yearly/weekly/daily harmonics, log demand,
no autoregression, SCS. The Python 3.12 preparation environment uses
nimish/estimator at f54d3a76 and signaldecomp at 70e73884. No change to
the AC environment. Upstream dependencies are pinned for this replay;
the producer's original installation is unknown.

All 15 × 8,760 hourly 2018 values matched the downloaded estimates exactly
after parsing (limit 1e−8 MW). Because the upstream default
`keep_actuals=True` restores the 2018 target after prediction, this checks
alignment and training demand, **not** predictive performance. The 2024
estimates use 2018 stocks and 2024 calendar/weather. Each county had 8,784
weather hours beginning at 00Z January 1, no gaps. Only the first three
January predictions needed the archive's leading-lag fill. All July 15
07Z through July 22 06Z estimates (inclusive) were positive, unfilled.
Match the hour beginning to the study's UTC start, *not* the EIA end.

The estimated total precedes explicit residential and commercial rooftop
solar subtraction. Use only relative shapes. Keep bulk withdrawals fixed
without another distributed solar subtraction. This is a spatial sensitivity
on an existing net demand series, not a county net-load calibration.

**Geography.** [Reconstruction](county_map.py) uses REGROW
`data/weather/c_05mr24` at commit 5e1807f6, the geographic coordinates of
the 16h buses, and strict point-in-polygon containment in NAD83. All 730
buses match uniquely. An independent check using the polygon coordinates
directly yielded the same sorted external bus/FIPS pairs (SHA-256
`4d9441e3b3791c13ee5c63c7940b2b5321e49735203b74223a42fad8f5bfa31a`).
The coarser display map disagrees on buses 723 and 800. Retain the detailed
map: Maricopa and Mohave respectively. A substation's county is a proxy
for its connected demand; no feeder boundaries were inferred.

**Allocation.** For each existing load group separately, multiply each
bus's week007 energy by its county's hourly fraction of weekly demand.
Alternately scale the rows to that group's hourly MW and columns to each
bus's original weekly MWh (one-hour intervals). This keeps the relative
county shapes up to one common hourly multiplier per group and constant
bus multipliers. Stop on a bus energy discrepancy below 1e−9 MWh just
after row scaling. Preserve each individual Q/P, then check both sets
of margins for P and Q. The 62 PACE-group loads are in Apache (8),
Coconino (7), Mohave (39) and Navajo (8). Coconino and Navajo also
contain AZPS-group loads. Never reassign a group based on county.

The sum over time of half the absolute bus changes is 21,073.77 MWh,
1.85% of weekly demand. At the largest shift (19:00 MST July 20), the
Maricopa share rises by 205.19 MW while Pima and Pinal drop 68.60 and
41.62 MW, respectively. See [weekly notes](../LAB_NOTES.md) for the AC comparison.

## 2026-12-14 | Solar sources investigated separately; no changed caps

The REGROW path is **USGS USPVDB sites → plant-level pvlib simulation →
geographic node aggregation**. At REGROW fa2c4728, see
`data/find_solar_in_WECC.py`, `data/assign_renewable_generators_to_nodes.py`,
`data/pv_generators_assigned.csv` and `data/run_pvwatts.py`. Assignment is to
the nearest reduced WECC PV node, not a GridSFM bus. The CSV has 101 AZ
site rows (including sites later than the modeled years) assigned to eight
node geohashes. The plant routine requests half-hourly NSRDB weather and
uses plane-of-array irradiance, angle of incidence, cell temperature and
PVWatts DC. It writes kW, takes a DC inverter limit it does not apply,
and tests for `FIXED_TILT` while the inspected assignment file has
`fixed-tilt`. Verify version, axis labels, capacity basis, and the
inverter step before reusing it. These observations concern the checked-in
script; they do not establish exactly which code produced downstream files.

The arpa-e-prep copy (`energy-research-overview/outputs/regrow/source/`)
contains 126 location-level fused files. The associated field audit
finds 93 utility solar and 108 distributed solar series. For AZ-labeled
nodes it finds utility solar at Palo Verde, Parker, Westwing, Cholla and
Coronado, and distributed solar at five locations including Moenkopi.
These are historical geographic aggregates ending around January 2023,
not July 2024 unit-level capabilities. The repository's older
`pvwatts_geopanel.csv` omits Palo Verde (9mzqxj). For the other four,
comparing the first 120 hourly forecast valid times with hourly averages
of the older half-hourly panel in UTC gave visibly different magnitudes.
Do not assume identical revisions, units, or site membership.

For a future July study, return to plant locations and use 2024 weather.
Nine case PV rows have exact EIA-860 plant/generator keys and agree on
469.1 MW AC (565.0 MW DC); eight single-axis and one fixed-tilt per the
2024 Operable solar sheet. Verify equipment metadata against plant records.
Solana #14 (140 MW in the case) is solar thermal with storage despite a
PV label in the REGROW allocation. The remaining 18 solar rows (1,612 MW)
have no confirmed exact unit match. State proxy choices separately; the
older WECC node membership cannot supply the missing bus identities.
Week008 retains week007's exact Phoenix-based solar availability.

A geometric screen against the 101 AZ rows (haversine distance from
the assigned GridSFM bus) shows why proximity is insufficient. Each of
the nine unit-keyed PV buses has a site within 0.9 km, but bus 589 has
two within 2 km; the closest to both generators #80 and #83 is Mesa
Solar Array. At buses 327 and 326 the nearest record is the same
2.4 MW Tempe campus project, while GridSFM supplies 100 MW at each
bus. For #78, Arlington Valley Solar Energy II, REGROW has 129 MW at
the project level; this model uses 28 MW. Use the generation shapes at
the appropriate model scale, not a direct replacement of unit capacities.

## 2026-12-14 | Site-specific PV for July 15–21, 2024 (week009)

[Input record](../SOLAR_INPUTS.json) · [weather](solar_weather.py) ·
[conversion](solar_pv.py) · [OPF handoff](../solar_inputs.py)

The old availability envelope scaled every solar unit by a single
Phoenix GHI series. This study estimates the AC power available to
dispatch at each generator. Preserve the topology, nameplates, bus
locations, generator IDs, reactive bounds and existing treatment of
distributed generation. There is no fitting to previous dispatch.

| How equipment is assigned | Rows | Model MW AC | Available MWh |
|---|---:|---:|---:|
| Exact 2024 EIA-860 PV generator key + USPVDB centroid | 9 | 469.1 | 29,089.09 |
| Chirreon (#56), project match at its model bus | 1 | 10 | 665.72 |
| Representative tracking PV at the model bus | 17 | 1,602 | 101,275.52 |
| Solana (#14), unchanged thermal proxy | 1 | 140 | 7,242.10 |

**Unit keys before geography.** For #21, 32, 39, 44, 49, 52, 78, 79
and 80, join GridSFM plant + generator to the [2024 EIA-860](https://www.eia.gov/electricity/data/eia860/)
Operable solar worksheet, and plant alone to the
[USGS USPVDB](https://energy.usgs.gov/uspvdb/) for site coordinates.
The file records the project and worksheet row. Keep the generator's
own DC/AC ratio even if USPVDB aggregates multiple units. For example,
#78 is the 28 MW AVSE2 unit, not the whole 129 MW project. For #80,
use Mesa Carport CPTPV's fixed 5° south-facing array rather than the
project-level tracker label. The other eight are single-axis. Treat
the reported tracker module angles as distinct from axis orientation.

For #56 the GridSFM name and 10 MW rating, with a colocated 15 MW
battery, are consistent with [Chirreon](https://www.solvenergy.com/projects/chirreon):
13 MW DC and a tracker. This is project evidence, not an EIA unit join.
For #14, preserve all 168 bounds from week008; Solana is a concentrating
solar plant with thermal storage. Its earlier proxy remains a limitation.
No attempt to transfer rooftop generation into these rows.

**Proxy population.** Among Arizona PV units of at least 50 MW AC on the
2024 Operable sheet with status OP and operating date before July,
19 of 23 report single-axis tracking. Their median unweighted DC/AC
ratio is 1.252; use 1.25. These inputs stand in for 17 model generators
without confirmed operating unit matches. Retain even the repeated
100 MW units on buses 505 and 822. Do not assign unrelated nearby
projects, sum capacities into a representative unit, or substitute
the much smaller capacity of a name match. In particular:

- #59 and #83 have references to plants 57939 and 58466. EIA's Retired
  and Canceled solar sheet lists retirement in 2023 and 2016 respectively.
- #81 refers to 62643, a 2.4 MW campus portfolio. The [ASU Polytechnic
  North](https://cfo.asu.edu/solar-tracker-1) name on #22 corresponds
  to a 500 kW inverter. Both case rows are 100 MW.

The proxy group is 77% of case PV capacity. This is a physical sensitivity
of the specified fleet, not a census of Arizona's operating PV in July.

**Weather and time.** The two public queries and normalized response
hashes are in the input record. Cache original responses under ignored
`results/solar_inputs/`; only server processing time is omitted from
the weather digest. Use ECMWF IFS via the [Open-Meteo historical API](https://open-meteo.com/en/docs/historical-weather-api)
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), with
nearest-cell selection. There are 23 requested locations and 21 distinct
weather grid coordinates. The roughly 9 km historical model resolves
regional variation, not plant measurements or subhourly cloud variation.

All 192 UTC labels in the July 15–22 query were complete. For the 168
study intervals, take mean GHI, diffuse horizontal and direct normal
irradiance (W/m²) from the **end** label 08Z July 15 through 07Z July 22
inclusive; average instantaneous temperature (°C at 2 m) and wind
speed (m/s at 10 m) at the two endpoints. Use the site coordinates
and the elevation returned by Open-Meteo. The first study interval
is Monday [00,01) MST. No missing values or inserted clear-sky data.

**Conversion and aggregation.** Following REGROW's plant-level approach,
evaluate pvlib solar geometry every five minutes at interval midpoints.
Within each hour, distribute each radiation input uniformly over
sunlit samples so the hourly mean is conserved. This handles partial
daylight at sunrise and sunset; the five-minute values are quadrature
samples, not a five-minute weather record. Model horizontal north–south
axes, ±60° rotation with backtracking and ground coverage ratio 0.4,
except for the fixed array above. Use Perez sky diffuse, albedo 0.2,
physical direct-beam incidence-angle modifier, SAPM open-rack glass/glass
cell temperature and PVWatts DC with −0.0047/°C power coefficient. These
are common assumptions rather than module-specific fits.

Use a [PVWatts inverter](https://pvlib-python.readthedocs.io/en/stable/reference/generated/pvlib.inverter.pvwatts.html)
with nominal efficiency 0.96 and rated DC input of 1/0.96 per unit AC.
Clip at AC nameplate **before** averaging. No additional availability,
soiling, degradation or auxiliary-load factors. Store AC MW at 1 W
resolution. Divide by 100 MVA once at the OPF handoff; retain each
generator separately. The existing incidence matrix adds the dispatched
powers at each bus. This differs from a regional geohash aggregation.
The available power is a ceiling, not a must-take or metered output.

**Availability checks before dispatch.** For the same 168 hours the
nine unit-matched PV generators gain 4,822.89 MWh (+19.87%) over the
common GHI proxy. The 17 bus proxies gain 18,405.23 MWh, or 78.73% of
the total increase of 23,376.55 MWh. Both groups move in the same
direction. Across all generators 11,869.92 MWh of the increase falls
before 09:00 MST and 8,511.73 MWh from 15:00 onward (87.19% combined).
The higher weekly energy coexists with a lower peak. These are weather
and model differences together; they are not measured tracking gains.

## 2026-12-14 | Reconstructing demand for an Arizona boundary

**Question.** What hourly demand could we put on the 730 buses if we
represented the generators physically in Arizona, including generation
for customers elsewhere? Start with the same 168 intervals as Week009
(July 15–21, fixed MST / UTC−7). This is a diagnostic using saved data,
not a replacement input set. No forecasting fit, power flow or OPF.

### What the county estimates contain

I used the 15 saved 2024 `weekly_mw` series, with the source, hour and
hash checks in [county_inputs.py](../county_inputs.py). The 2018 replay
above checks input alignment, not 2024 forecast accuracy. The estimator
uses weather and calendar changes without updating the underlying stock.
The available 2024 estimate is for total demand, not individual sectors.

A useful test is to go back to the source year. I summed the 15 archived
`T_elec_1h_sectors.csv.gz` tables for the common 8,760 UTC starts and
also took the 744 starts from July 1 07Z through August 1 06Z. Compare
with [EIA Arizona Tables 8 and 10](https://www.eia.gov/electricity/state/xls/SEP%20Tables%20for%20AZ.xlsx)
and [monthly retail sales](https://www.eia.gov/opendata/browser/electricity/retail-sales).
Figures in GWh, rounded separately.

| Sector | 2018 counties | 2018 retail | July 2018 counties | July 2018 retail | July 2024 retail |
|---|---:|---:|---:|---:|---:|
| Residential | 38,272 | 34,660 | 5,004 | 4,700 | 5,793 |
| Commercial | 17,045 | 29,684 | 1,786 | 3,108 | 3,908 |
| Industrial plus agriculture vs industrial | 14,558 | 13,994 | 1,236 | 1,278 | 1,304 |
| Transportation | 0 | 8 | 0 | 0.7 | 1.0 |
| Total | 69,874 | 78,346 | 8,027 | 9,086 | 11,006 |

Sales and end use have different meter boundaries, and the sector
classifications need not line up. Still, the commercial shortfall is
already 1,322 GWh in July 2018, bigger than the overall difference.
The residential estimate goes the other way. Every county's industrial
and agricultural columns are individually constant for the year; they
already contribute 1,662 MW statewide. Adding industry again would
double count it. July sales grew 21.1% between 2018 and 2024; that
includes weather effects, not just growth in customers.

Keep distributed PV implicit in a retail-based estimate pending a
metering reconciliation. The county source has no separate PV column;
its sector totals do not by themselves identify gross host use or
exports. EIA's [monthly generation data](https://www.eia.gov/opendata/browser/electricity/electric-power-operational-data)
put July 2024 small-scale PV at 503.57 GWh, distinct from utility PV
1,121.12 GWh and solar thermal 90.03 GWh. The 503.57 is production,
not measured self-consumption or net injection. Neither subtract it
wholesale from retail sales nor add it to the utility fleet. See the
[on-site and export checks](../generator_sources/LAB_NOTES.md#2026-12-14--which-solar-serves-the-modeled-load).

### What changes if we preserve geography instead of the old load shares?

Let x(c,t) be the original county estimate, X(t) its sum over counties.
Use the existing county-to-bus map and, *within each county only*, split
each hour in proportion to the Week009 bus weekly energies. I checked
the resulting 168 × 730 array in memory: all 15 county sums and the
statewide total agree at every hour within 1e-8 MW. The original weekly
bus totals and the AZPS/PACE split are no longer constraints. At equal
total energy, half the sum of absolute differences between original and
new county shares is 19.16%. This is a spatial change as well as a
change in scale.

As a second test of scale, let B(t) be the sum of the three complete
July EIA-930 demands (AZPS, SRP and TEPC). Use its **timing only**:
multiply Arizona's 11,006.180 GWh of July retail sales by B(t) divided
by the 744-hour sum of B. Split this provisional hourly total among
counties using x(c,t)/X(t), then among buses as above. The July sum of
B is 10,607.891 GWh. The study week is 22.524% of that, very similar
for AZPS (22.511%), SRP (22.525%) and TEPC (22.556%). WALC has only
656 usable July hours and covers a wider region. I did not fill the
missing hours. Neither the three-area sum nor the retail proxy measures
hourly Arizona load. In particular, retail sales are not substation
withdrawals. This calculation assumes matching calendar shapes despite
territory and meter differences.

| County | Buses | Week009 GWh | Raw county GWh | Retail proxy GWh | Raw county peak MW |
|---|---:|---:|---:|---:|---:|
| Apache | 8 | 18.47 | 17.06 | 22.44 | 120 |
| Cochise | 33 | 33.49 | 30.36 | 39.16 | 270 |
| Coconino | 19 | 35.47 | 30.70 | 39.71 | 248 |
| Gila | 8 | 5.79 | 23.24 | 30.41 | 173 |
| Graham | 8 | 15.83 | 12.01 | 15.70 | 94 |
| Greenlee | 11 | 13.70 | 7.97 | 10.55 | 57 |
| La Paz | 1 | 0.23 | 9.23 | 12.00 | 88 |
| Maricopa | 376 | 598.61 | 1,234.21 | 1,578.59 | 11,512 |
| Mohave | 39 | 86.17 | 62.26 | 79.78 | 525 |
| Navajo | 23 | 39.27 | 22.72 | 29.40 | 181 |
| Pima | 57 | 88.11 | 245.97 | 312.05 | 2,537 |
| Pinal | 101 | 156.47 | 122.76 | 158.06 | 1,167 |
| Santa Cruz | 2 | 3.00 | 7.27 | 9.22 | 73 |
| Yavapai | 25 | 28.65 | 50.56 | 64.76 | 431 |
| Yuma | 19 | 17.98 | 60.20 | 77.20 | 584 |
| Arizona | 730 | 1,141.25 | 1,936.54 | 2,479.04 | 17,953 |

With the same 2,479 GWh weekly target, using one multiplier on X(t)
instead gives a **22,982 MW peak**, 3,509 MW above the hourly proxy.
The shape difference matters most at night and around the afternoon peak:

| Demand in MW | Week009 | Raw county sum | Raw × 1.2801 | Three BAs | Retail proxy |
|---|---:|---:|---:|---:|---:|
| Mean at 03:00 MST | 5,344 | 6,899 | 8,832 | 11,075 | 11,491 |
| Mean at 16:00 | 8,244 | 17,023 | 21,791 | 17,686 | 18,350 |
| Mean at 20:00 | 7,785 | 12,848 | 16,447 | 16,371 | 16,986 |
| Maximum over 168 h | 8,839 | 17,953 | 22,982 | 18,768 | 19,473 |

Raw and uniformly scaled peaks start Thursday 16:00; the others Friday
17:00. The gap at 03:00 cannot be explained by concurrent rooftop PV.
I would not use the single multiplier. The hourly proxy is a useful
comparison while we seek metered load, not an independent validation
of the county shape.

The original mapping may be poor for individual counties: all La Paz
load would land on bus 125, a 500 kV Southern California Edison station,
and all Santa Cruz load on just two buses. Neither trial put more MW at
a bus than the sum of incident branch MVA ratings and local maximum
generation. This weak necessary check says nothing about coincident
flows, voltage, reactive support or the location of actual feeders.

### Which interchange is external?

Use positive for an export. [EIA Arizona Table 10](https://www.eia.gov/electricity/state/xls/SEP%20Tables%20for%20AZ.xlsx)
gives this **annual** accounting in MWh:

    116,026,511 net generation = 90,843,288 retail sales
        + 549,614 direct use + 4,238,707 estimated losses
        + 719,321 unaccounted + 2,384 international exports
        + 19,673,197 net interstate exports.

The unaccounted line matters; the simple generation-minus-sales residual
is not trade. The corresponding July figures are 12,620.224 GWh of
utility-scale net generation and 11,006.180 GWh retail. The 1,614.044
GWh difference still includes the other terms. Do not apply an annual
export fraction to a summer hour.

For a **different boundary**, I summed the hourly EIA-930 reports of
AZPS, SRP and TEPC for the week. Their 2,366,727 MWh generation minus
2,389,329 MWh demand gives −22,602 MWh. Reported total interchange
sums to −22,600 MWh (two 1 MWh discrepancies in SRP). The individual
areas' bilateral reports reproduce their respective hourly interchange
totals exactly. They do **not** cancel on pooling:

| Inside reporters' energy, MWh | Net outward |
|---|---:|
| AZPS with SRP: −752,782 + 721,977 | −30,805 |
| AZPS with TEPC: +1,333 − 1,333 | 0 |
| SRP with TEPC: −15,986 + 15,999 | +13 |
| Uncancelled internal reports | −30,792 |
| Remaining 15 pairs, each reported by the inside area | +8,192 |
| Sum of the three reported totals | −22,600 |

Netting the 15 outside pairs *within each hour* gives 89 hours
outward (88,683 MWh) and 79 inward (80,491 MWh), ranging from 2,210 MW
inward at the three-area demand peak to 2,304 MW outward. These are
not gross flows. LDWP's end of its AZPS pair was null for all 168 hours;
AZPS reported 49,693 MWh out. On the 14 other pairs with two complete
reports, inside reporters give −41,501 MWh and the other ends give
−9,053 MWh with signs aligned. I did not fill, average or allocate the
differences. See [EIA's reporting conventions](https://www.eia.gov/electricity/930-content/about.html)
on dynamic transfers and pseudo-ties.

**The three-area perimeter is not the state line.** SRP reports
82,715 MWh in from DEAA and 132,382 MWh in from HGMA. EIA-930A
schedule 2 places their generation at Arlington Valley and Harquahala
in Maricopa County. Represent those plants explicitly in Arizona and
their delivery becomes internal. GRID, by contrast, spans multiple
states. In the opposite direction, Four Corners units 4 and 5 in
New Mexico report under AZPS; their delivery to Arizona would cross
the state line even if it involved no change of BA. These examples
preclude using the 15 series directly as state interties.

[GridSFM](https://arxiv.org/html/2605.04289v1#S3.SS2) handles transit
separately for multi-state models. Here all 1,356 branches terminate
in the retained Arizona bus set and the eight-branch interface is
internal. A single balancing injection would hide through-flows and
alter congestion and losses. A state model needs border connections
or a documented external network equivalent, including exchanges
with Mexico if relevant. Tie schedules need their own source; a
contract, a station name or proximity to the border does not identify
a physical flow.

### Reconstructing these checks

- Use the frozen files in the county section above. For the energy
  arithmetic use [Week009 arrays](../solar_inputs.py) and the retained
  `results/week009/short/request.json`. Group by the mapped county of
  each *external bus ID*, not the internal array index. Do not run the
  estimator again. 2018 source columns use the 8,760 UTC starts; July
  totals and the 2024 week use local MST starts. EIA-930 is UTC ending
  one hour later.
- Extra source cache under `results/generator_sources/` (SHA-256
  prefixes below). `az_profile_2024.xlsx` 3617e5a9beaba106. EIA v2
  electricity `retail-sales/data/`, monthly, sales, stateid AZ, July
  2018 (`az_2018_jul.json` 0b367bc155fc022b) and July 2024
  (`az_retail_jul.json` d3502b3dfd87f577). For July 2024,
  `electric-power-operational-data/data/`, monthly, generation,
  location AZ, sectorid 99 (`az_gen_jul.json` 7273e2803538c2a5).
  Both use GWh here. Do not add subtotals to fuel or sector totals.
- EIA v2 `electricity/rto/region-data/data/`, hourly D for AZPS, SRP,
  TEPC, WALC. Combine `az_region_jul.json` 80119dbe3b41c567 with
  `az_he_20240801.json` 81745b3871c0995e. Drop the leading July 1
  07 UTC end; use exactly July 1 08 through August 1 07. Check 744
  distinct non-null hours per included BA. Compare the 168 hours to
  the [earlier cached data](../generator_sources/LAB_NOTES.md#data-trail-for-this-check).
- [PUDL v2026.12.0 hourly interchange](https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/v2026.12.0/core_eia930__hourly_interchange.parquet)
  (ETag 7ac2af19b3f7d434d923d9c020082213). The direct AZPS query was
  rate-limited and a whole-file fetch stopped early. I used PyArrow
  25.0.1 byte-range reads of Parquet row groups 22–24 (zero-based);
  the partial download is not a usable archive. Filter `datetime_utc`
  to July 15 08 through July 22 07 inclusive, retain pairs where
  either BA is AZPS, SRP or TEPC, and use `interchange_reported_mwh`.
  Check both directions and require one non-null observation per hour
  per direction for mirrored comparisons. Direct EIA-930 weekly
  `interchange-data` from SRP (`SRP_ties.json` dbbe2321c8b72a0b) and
  TEPC (`TEPC_ties.json` d0661fc13bf7b20d) matched for all 2,016 rows.
  The 21 directed inside series also close hourly against the original
  three BA total interchange series.

See the [fleet comparison](../generator_sources/LAB_NOTES.md#2026-12-14--conventional-generation-for-a-state-boundary)
for the supply side. No inputs written or selected for adoption.
