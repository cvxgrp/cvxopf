# Arizona customer demand and metering

We can account for **11,006.180 GWh of July 2024 retail sales** by sector,
including a 641.503 GWh statistical adjustment. All of that energy remains
unassigned. It is not yet a substation target. The local sources provide
neither 744 hourly customer profiles by sector nor matching reactive
measurements. Substation MW and MVAr remain unknown. No model was fitted,
no historical allocation used, and no demand assigned.

## What the county model represents

**December 15 follow-up:** [Source reconstruction and sector checks](SECTOR_CHECKS.md)
show why the archived industrial and agricultural columns overlap, and
how closely the commercial totals match the modeled building stock.
The figures below retain the original archive values.

[Source checks and statewide totals](DEMAND.json), in GWh here. Each sales
column is independent of the county model. Agriculture is combined with
industry for comparison only.

| Sector | 2018 modeled | 2018 sales | July 2018 modeled | July 2018 sales | July 2024 sales | 2024 sales |
|---|---:|---:|---:|---:|---:|---:|
| Residential | 38,271.5 | 34,660.3 | 5,004.3 | 4,700.1 | 5,793.4 | 40,434.9 |
| Commercial | 17,045.1 | 29,683.6 | 1,785.8 | 3,108.2 | 3,908.0 | 36,100.2 |
| Industry incl. modeled agriculture | 14,557.8 | 13,994.4 | 1,236.4 | 1,277.5 | 1,303.8 | 14,297.9 |
| Transportation | 0 | 8.0 | 0 | 0.7 | 1.0 | 10.3 |
| **Total** | **69,874.4** | **78,346.3** | **8,026.5** | **9,086.5** | **11,006.2** | **90,843.3** |

All 15 counties have complete 2018 UTC-hour starts. The five MW series
sum to the given total within 1e−8 MW every hour. Only residential and
commercial vary. Industry and agriculture are individually constant;
transportation is identically zero. The 2018 window uses 8,760 UTC hours
(not a local calendar year); both Julys use fixed MST starting 07Z July 1.
All counties have complete hourly temperature (°F) and relative humidity
(%) for 2018 and 2024, including **11,160 county-hours** in July 2024.
The [earlier estimator](../data_sources/county_estimate.py) saves just
one total per county-hour for a week, not sector predictions. Do not
repeat the week or assign the 21.1% July sales increase to stock growth.
Separate changes in customer counts, floor area and large facilities
from weather/calendar effects, sector reclassification and PV.

**Commercial discrepancy.** In 2018 APS and SRP alone sold 24,202.154 GWh
commercially, more than all modeled Arizona commercial load. Even dropping
every commercial sale labeled Behind the Meter (191.923 GWh) and the
entire commercial adjustment (311.345 GWh) leaves **12,135 GWh** of the
12,638 GWh annual gap. All estimated commercial small-scale PV was only
730.508 GWh. The July shortfall was 1,322.310 GWh. A clock shift,
behind-the-meter sales or reassigning the residential excess cannot
individually close this difference.

The pinned public [ComStock reader](https://github.com/eudoxys/loads/blob/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads/comstock.py#L110-L258)
covers 14 building types; it can return zeros for a missing type. It
treats 15-minute timestamps as ending in fixed EST, shifts to starts,
converts to UTC, sums normalized interval consumption hourly and wraps
year-end hours. The [commercial builder](https://github.com/eudoxys/loads/blob/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads/commercial.py#L217-L293)
scales to county floor area excluding apartments and unmatched stock,
converts W/ft² × ft² to MW, and replaces the supplied electricity total
with selected end uses. Its default DG collection is empty. This is a
building model; [EIA-861](https://www.eia.gov/electricity/data/eia861/)
also counts uses such as street lighting as commercial.

**Producer check pending.** Obtain the actual build revision and cache
vintage, stock counts and unmatched ft² by type, missing-file log, units
and time basis, end-use sum versus source electricity total, PV treatment
and account-class crosswalk. Verify coverage of large nonbuilding loads
and data centers. The public code can read a prebuilt cache; it does not
prove how these archived values were generated. No cause is established.

## Which customers can we place?

[Service territory](DEMAND_TERRITORY.csv) records equipment by utility and
county, not service polygons. In 2024 there are 91 pairs across 42 utilities.
La Paz lists 3990, 12191, 17609 and 27000; Santa Cruz lists 803, 18280,
19189 and 19728. Do not assign them to the one or two local model buses
without feeder evidence. Five short-form utilities lack a matching AZ
territory record in 2024 (202.255 GWh). Cross-county service remains open.

Morenci Water and Electric (12919) lists only Greenlee, but the
[customer and energy checks](INDUSTRIAL.md) point to Morenci in Greenlee
**and** Safford in Graham. In July 2018, its two industrial accounts
bought 220.230 GWh; both counties' archived industry plus agriculture
together totaled just 54.650 GWh. Subtracting sales from that estimate
would make the remainder negative. Use July 2024's 224.153 GWh as a
provisional two-site check. Obtain the individual meter boundaries and
reconcile the underlying county estimates before assigning point loads.

## What the meter sees

[Sales by provider and sector](DEMAND_SALES.csv) reconcile to the state
totals. Keep annual EIA-861 rows (utility × BA; O observed, I imputed)
separate from July [861M](https://www.eia.gov/electricity/data/eia861m/)
rows (utility × state; Final is a release status). Retain dots as
unreported, not measured zeros. The annual and monthly utility samples
differ. In July 2024:

| Sales group | GWh |
|---|---:|
| 11 providers other than Behind the Meter | 10,212.026 |
| 11 Behind the Meter providers | 152.651 |
| State adjustment, utility code 0 | 641.503 |
| **Retail sales** | **11,006.180** |

The annual adjustment (99999) equals [short forms](DEMAND_SHORT.csv)
plus [customer-sited sales](DEMAND_HOSTS.csv) exactly by BA in each year.
In 2024: 1,469,226 + 738,806 = 2,208,032 MWh. These are **already included**.
Of 22 customer-sited facilities, Eleven Mile Solar Center (66263) alone
accounts for 667,725 MWh. Verify physical delivery and host accounting
against the independent fleet. This is neither an hourly contract
schedule nor the distinct annual 549,614 MWh of direct use.

[Arizona profile](https://www.eia.gov/electricity/state/xls/SEP%20Tables%20for%20AZ.xlsx)
Tables 18–19 say EIA-861 sales include third-party-owned small PV, not
other small PV. July's 2,813.786 MW produced an estimated 503.572 GWh:
152.542 third-party, 351.030 other. Residential third-party PV matches
residential BTM sales (136.075 GWh); commercial BTM sales exceed estimated
commercial third-party PV by 109.630 MWh, equal to Ahana's reported sales.
That numerical coincidence does not justify deleting a row. The annual
totals differ too (1,406.888 GWh BTM sales vs 1,436.702 GWh third-party PV).

[July 861M net metering](DEMAND_PV.csv) supplies 23.544 GWh of PV sold
back across seven respondents with sector entries. APS lists 1,967.780
MW DC with dots in every sold-back sector despite a zero total. Do not
assume zero exports or sum mixed AC/DC capacities ignoring the adjustment.
Neither this partial sample nor all production identifies self-use.
Do not subtract 503.572 GWh from sales.

For future gross profiles, compute **signed** P and Q for each customer:
gross consumption minus embedded injections and compensation plus
distribution losses to the station only. Apply power factors to gross
loads. For net measurements keep embedded generation implicit and obtain
Q separately. For comparing to sales, apply the actual customer grouping,
billing periods, export credits and netting rules *before* pooling;
request import and export registers separately. Keep transmission losses
and shunts out of customer demand. [Tests](test_demand.py) check hourly P/Q
conservation, including a net exporter, against synthetic assignments.
Unplaced sources retain full P/Q. Missing values are rejected. There is
no measured allocation to validate yet.

## Validation design for review before a fit

- **Calibration candidates:** eligible 2018 county sector inputs and 2024
  monthly utility-sector sales only where the billing basis can be
  reconstructed. Treat those sales as approximate checks until uncertainty
  and bounds on gross scales/offsets are documented. Hold independently
  modeled distributed generation fixed. Exclude overlapping state totals,
  annual peaks, unresolved adjustments and BA demand as training targets.
- **Reserve all July 2024 utility substation P/Q series** for validation.
  Before seeing their values, freeze the eligible station IDs, physical
  metering ends, signs, common clock, independent feeder crosswalk, loss
  conventions and exclusions from metadata. Exclude from calibration
  every meter-derived feature or aggregate that uses these readings.
  Where customers overlap a sales target, comparisons test shape and
  location conditional on that target, not independent energy accuracy.
  If no independent meters arrive, validation remains unavailable.
- Use actual unflagged hours only; exclude ambiguous clock labels, duplicate
  readings and estimates. Report counts by station. Use consecutive valid
  pairs for one-hour ramps and complete series for daily and monthly
  peaks, timing and energy. Report signed bias and MAE in MW/MVAr by
  station and overnight (00–05 MST starts), sector energy residuals and
  changes to the unadjusted shapes. Learn preprocessing and select models
  from calibration data alone. Freeze tolerances before unblinding; any
  post-validation tuning needs a new holdout. No fit approved.

## Rebuild

[SHA-256 manifest](DEMAND_SOURCES.json) paths are relative to ignored
`results/`. Obtain the 15 sector files and 30 weather files through the
authorized [county archive process](../data_sources/LAB_NOTES.md#2026-12-14--county-shapes-for-the-july-week).
Do not publish these inputs, credentials or private endpoints. The
[existing EIA cache instructions](../data_sources/LAB_NOTES.md#reconstructing-these-checks)
identify the Arizona profile and two AZ monthly retail sales responses.
Keep the original versions; changed bytes require review.

```sh
uv run --locked --extra dev --extra notebook --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.reconstruction.demand --fetch --verify
uv run --locked --extra dev --extra notebook --with openpyxl==3.1.5 python -m pytest -q experiments/gridsfm_arizona/reconstruction/test_demand.py
```

`--fetch` only adds missing **public** 2018 and 2024 EIA archives,
2024 net metering and two pinned GitHub source files for inspection.
Omit it for offline use. [Rebuild](demand.py) checks the 55 source hashes,
compares the six compact outputs here and writes copies in ignored
`results/reconstruction/demand/`. CSV row numbers are one-based on the
first sheet of each identified workbook. Code 88888 is a monthly check
total only. The 12 monthly totals match annual sales by sector within
0.5 MWh; July matches the API to its 0.01 MWh reporting resolution.
