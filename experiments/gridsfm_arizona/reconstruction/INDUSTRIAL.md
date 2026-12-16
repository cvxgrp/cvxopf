# Large industrial customers in the July 2024 Arizona model

**December 15, 2026 · Evidence for a model, not assigned loads.** Begin
with Morenci and Safford/Lone Star as separate facilities sharing a
provisional monthly energy check. Add the other sites as their meters
and supply paths become clear. Keep a residual for customers we have
not identified. Neither the GridSFM snapshot dispatch nor its loads
enter these estimates.

## What we can account for

[Freeport's 2024 sustainability tables, pp. 139–141](https://fcx.com/sites/fcx/files/documents/sustainability/2024-annual-report-on-sustainability.pdf#page=139)
give indirect energy by operation. Use the reported indirect total
(electricity), not fuel, total energy or a sum of rounded components.
[Capstone's 2024 table, p. 33](https://capstonecopper.com/wp-content/uploads/2025/10/CS-2024-Sustainability-Report.pdf#page=34)
specifically gives grid electricity. Divide GJ by 3.6 to get MWh,
then by 8,784 hours to get a 2024 average. Site accounting may span
several meters. These are neither July observations nor peaks.

| Reporting boundary | County | Reported energy | GWh | Mean MW |
|---|---|---:|---:|---:|
| Morenci | Greenlee | 8,178 TJ | 2,271.7 | 258.6 |
| Safford including Lone Star | Graham | 1,551 TJ | 430.8 | 49.0 |
| Sierrita | Pima | 2,424 TJ | 673.3 | 76.7 |
| Bagdad | Yavapai | 2,115 TJ | 587.5 | 66.9 |
| Miami smelter and rod plant | Gila | 1,902 TJ | 528.3 | 60.1 |
| Pinto Valley | Gila | 1,189,628 GJ | 330.5 | 37.6 |
| **Six operations** | | | **4,822.1** | **549.0** |

For scale, statewide industrial retail sales were 14,297.9 GWh in 2024
([EIA breakdown](DEMAND.json)). The six figures are about a third of
that amount. They are not a verified share of retail sales. In particular,
keep Miami processing separate from the Miami *mine* in the registry.

### Why Morenci Water & Electric is not Greenlee demand

The [2014 utility filing, p. 4](https://images.edocket.azcc.gov/docketpdf/0000160569.pdf#page=4)
names Freeport's Morenci **and Safford** loads. The
[2024 filing, pp. 2 and 4](https://www.azcc.gov/docs/default-source/utilities-files/electric/annual-reports/morenci-water-and-electric-company/morenci-water-and-electric-companya8a0cf12-4da0-4e07-92bf-a326a3fc684a.pdf#page=4)
lists Greenlee and two industrial customers, but does not name them.
Two checks against [industrial sales for utility 12919](DEMAND_SALES.csv):

| Year | Morenci + Safford, TJ | Converted GWh | EIA-861 GWh |
|---|---:|---:|---:|
| [2018, FCX climate report p. 74](https://fcx.com/sites/fcx/files/documents/sustainability/2022-Climate-Report.pdf#page=74) | 8,608 + 775 | 2,606.389 | 2,606.282 |
| 2024 | 8,178 + 1,551 | 2,702.500 | 2,702.496 |

Both sums agree within rounding (two whole TJ entries allow ±0.278 GWh
together). In 2024 the difference from the utility filing is **4.144 MWh**.
This supports a joint accounting boundary, not necessarily two physical
meters or independent measurements. [Freeport's 10-K](https://www.sec.gov/Archives/edgar/data/831259/000083125925000006/fcx-20241231.htm)
identifies several sources of Safford power. Confirm which are purchases,
delivery arrangements and retail sales before counting any additional load.

[Monthly sales](https://www.eia.gov/electricity/data/eia861m/) imply
297–327 MW across 2024 monthly means. July's **224,152.7 MWh / 744 h =
301.28 MW** is for both accounts. If July followed annual shares, the
means would be **253.25 MW at Morenci and 48.03 MW at Safford**. This is
a sensitivity assumption only. The sales constrain neither the actual
split nor simultaneous peaks.

The earlier [sector comparison](SECTOR_CHECKS.md) used different
geographies, but the missing load remains substantial. In 2018, Morenci
alone corresponds to 2,391 GWh against just 323 GWh of *all* Greenlee
industry plus agriculture in the archive. In July 2018 even both counties
together give 54.650 GWh, including duplicated agriculture, versus
220.230 GWh for the two accounts.

## Delivery points to verify

[Mine screen](MINE_SCREEN.csv) distances are to provisional GridSFM sites
using the July study's [network](GEOGRAPHY.md), not to authenticated
delivery points. Registry coordinates can describe the pit, office or
another part of a complex. Check the serving voltage, line and station
before proposing bus weights.

- **Morenci.** [Copper Verde authorization](https://images.edocket.azcc.gov/docketpdf/0000000575.pdf#page=3)
  describes a Greenlee supply bypassing the older Morenci station. The
  model contains two distinct routes: 202–288–289–751 and
  202–290–291–367–370. Site 288 has a compatible 345/230 kV transition.
  Neither the name at 367 nor the 1 km distance at 370 identifies the
  correct meter. Request the 2024 tie status, transformer data and load
  split; [planning material, p. 143](https://www.rd.usda.gov/media/file/download/usda-rd-ea-apache-appendices-06242025.pdf#page=143)
  discusses a normally open tie. Do not assume both routes share power.
- **Safford.** The [Hackberry project description](https://pscdocs.utah.gov/electric/08docs/08249001/59135ExhibitA.pdf#page=4)
  identifies a 230/69 kV source for the mine and a cooperative. GridSFM
  has that transformation (368/369) and a 69 kV path 369–522–812–817–816.
  Bus 817 is 0.62 km from the registry point. Check which meters serve
  crushing, pumping, leaching and electrowinning. The
  [original design](https://azmemory.azlibrary.gov/assets/displaypdf/118797#page=68)
  predates current operations.
- **Bagdad.** The nearest bus is 52.5 km away at 69 kV. Instead,
  [APS names the existing Willow Lake–Bagdad line](https://images.edocket.azcc.gov/docketpdf/0000176881.pdf#page=21).
  [October 2024 testimony, pp. 28–30](https://www.aps.com/-/media/APS/APSCOM-PDFs/About/Construction-and-Power-Line-Siting/Power-Line-Siting-Projects/Bagdad/1_01_10-28-24_READ-ONLY_APS_Bagdad_Evidentiary_Hearing_LS-238_FullSize.pdf#page=29)
  describes a roughly 50-mile 115 kV radial, voltage compensation,
  typical mine peak about 72 MW and town peak about 11 MW. Keep the
  town separate. GridSFM's Willow Lake site has 230/69 kV (96/97), with
  no 115 kV bus in Yavapai. Obtain the missing transformer, radial and
  shunt data. An equivalent at 96 could approximate upstream withdrawals
  but would not represent delivery voltage or the line's limits.
- **Sierrita.** Check the 138 kV Cyprus Sierrita station (67, 0.64 km)
  and adjacent 684 against TEP's delivery diagram. For a separate
  aggregate check, [TEP's 2024 10-K, Item 1](https://www.sec.gov/Archives/edgar/data/100122/000010012225000004/tep-20241231.htm)
  reports 1,078 GWh of mining and 1,952 GWh of other industrial sales.
  Together these match EIA's 3,029.758 GWh within rounding. The mining
  subtotal is not another load. Four average mining accounts do not
  tell us which sites to include.
- **Pinto Valley, Miami and nearby sites.** The nearest modeled bus to
  Pinto Valley (206) is 500 kV. The [Forest Service, §2.2.4.1](https://www.resolutionmineeis.us/sites/default/files/references/usfs-tonto-pinto-valley-feis-2021.pdf#page=81)
  describes SRP service to a mine-owned substation requiring at least
  115 kV and roughly 47 MW. Use the [SRP eastern mining area map](https://images.edocket.azcc.gov/docketpdf/0000159760.pdf#page=15)
  to check the missing station names, not a direct connection to 206.
  Miami mine and Carlota both point toward 725 and Moonshine (724).
  Obtain distinct delivery records for mining, processing and smelting.
  [Capstone reported ten days of Q3 mill downtime](https://capstonecopper.com/news/capstone-copper-reports-third-quarter-2024-results/);
  neither the month nor the entire site's outage follows from that.

## Which other loads matter?

The seven Arizona MSHA IDs with most operator hours in Q3 2024 were
Morenci, Safford, Sierrita, Bagdad, Pinto Valley, Mission and Ray.
Hours establish activity, not output, kWh or July operations.

- **ASARCO:** prioritize Mission and Ray metering. The [operator's 2024 report](https://www.bmv.com.mx/docs-pub/infoanua/infoanua_1460174_2024_1.pdf#page=120)
  distinguishes Ray, the Hayden concentrator processing slag and the
  suspended Hayden smelter. Ray's registry county is Gila while its point
  lies in Pinal. Silver Bell's [ADEQ permit point](https://static.azdeq.gov/pn/211105_silverbell_dp.pdf#page=1)
  is 23.1 km from its registry point. Resolve these before allocating.
  [Avalon I/II near Mission](https://docs.tep.com/wp-content/uploads/TEP-2017-Integrated-Resource.pdf#page=218)
  sell to TEP; proximity alone does not imply on-site consumption.
- **Other mines:** [Carlota](https://kghm.com/sites/default/files/2025-08/MBs%20report%20on%20activities%20in%202024.pdf#page=19)
  produced copper by leaching; [Mineral Park](https://originmine.com/mineral-park/)
  distinguishes leaching from a later mill restart and describes on-site
  generation. Check its 2024 self-use. [Florence](https://www.tasekomines.com/_resources/financials/Q3-2024.pdf#page=7)
  was under construction. Do not use future capacity or assume zero
  consumption from an absent MSHA row. Check cement plants Drake,
  Clarkdale and Rillito separately.
- **Semiconductor fabs:** [SRP testimony, 2021](https://www.srpnet.com/v3/assets/bltefc1fc708dcc94e7/blt204ecc7bea1286c8/HearingTranscript-110821.pdf#page=75)
  puts Intel Ocotillo near 230 MW then. Verify the [2024 expansion](https://www.srpnet.com/grid-water-management/grid-management/improvement-projects/high-tech-interconnect-project),
  site 738 (not the other Intel station at 478) and campus solar
  [60822](DEMAND_HOSTS.csv); neither a connection rating nor solar sales
  give July facility consumption. [TSMC](https://www.tsmc.com/static/abouttsmcaz/index.htm)
  reached volume production in Q4. Request July commissioning loads and
  verify the retail class of fabs and data centers before reclassifying
  any commercial shortfall.
- **Data centers:** [Meta's facility table, p. 74](https://sustainability.atmeta.com/wp-content/uploads/2026/08/Meta-2026-Sustainability-Report.pdf#page=74)
  gives Mesa consumption of 24,657 MWh in 2024 and 304,213 MWh in 2025.
  That twelvefold increase is a reason to ask for commissioning dates
  and monthly energy. [SRP's project schedule](https://www.srpnet.com/grid-water-management/grid-management/improvement-projects/project-huckleberry)
  describes initial 69 kV service and a 230 kV connection planned for
  May 2024. [Our inventory](GEOGRAPHY.csv) names Prickly Pear only at
  69 kV (650). Ask SRP which voltage actually served July demand and
  whether the higher voltage appears elsewhere in the network. Neither
  a construction date nor either year's average gives July load.
- **Central Arizona Project (CAP):** separate pumping plants, not one
  industrial customer. [2024 energy supply](https://library.cap-az.com/documents/departments/finance/Summary-4Q25.pdf#page=28)
  was 1.60 TWh. Reconcile self-procurement, retail coverage and Waddell
  pumping/generation before assigning it. At Lake Havasu the
  [31 July daily flows, USGS 09426650](https://api.waterdata.usgs.gov/ogcapi/v0/collections/daily/items?monitoring_location_id=USGS-09426650&datetime=2024-07-01%2F2024-07-31&f=json&limit=40)
  sum to 11,430 cfs-days × 86,400 / 43,560 = 22,671 acre-ft, consistent
  with [Reclamation Table 4](https://www.usbr.gov/lc/region/g4000/4200Rpts/DecreeRpt/2024/2024.pdf)
  (22,495 + 170; possibly the same underlying gauge). At the
  [Mark Wilmer rated ratio](https://library.cap-az.com/documents/public-information/stakeholder-meetings/May-21-2019-Water-Supply-Briefing.pdf#page=11)
  of 300 MW / 3,600 cfs this suggests about 31 MW for **just the
  first lift** in July. Daily water flow does not specify hourly pump
  schedules, head or efficiency.

## How to build explicit loads without double counting

1. **Replace the mining category before estimating the remaining demand.**
   The [county inventory](SECTOR_CHECKS.md#greenlee-a-small-weight-for-a-large-mine)
   allocates copper/nickel electricity by establishment count across nine
   counties. Filter on **`naics == 212234`**, not `subsector == 21`:
   Greenlee (04011) and Mohave (04015) show 42 in the latter field.
   Those two rows account for 580.890 GWh at source. Both are included
   in the published all-industry sum. This affects a proposed removal,
   not the existing total.
2. **Rebuild the category as named sites plus unresolved mining.**
   The statewide 2014 proxy of 3,049.7 GWh contributes 3,047.6 GWh
   over the archive's 8,760 hours. Freeport's four Arizona mines alone
   reported 3,756.1 GWh in 2018 (the pair plus 2,072 TJ for Bagdad and
   2,067 TJ for Sierrita). The proxies and operating sites have different
   vintages and potentially different processing boundaries. Redistributing
   a fixed total cannot reproduce these four figures. Keep an explicit
   discrepancy against sales, not a negative residual or hidden rescaling.
   Reconcile smelting, cement, agriculture and on-site generation under
   their own accounts. Never add the new sites on top of a trained total.
3. **Separate energy, timing and electrical location.** Ask for July
   calendar energy and coincident P/Q at each delivery, the portion of
   the facility covered, outages, fixed compensation, supply losses and
   self-generation. Match behind-meter electricity once: either model
   gross demand and generation separately or use the net meter. Check
   against the retail class only for energy in that class. Keep separate
   meters at one site if they connect to different buses.
4. **If interval data cannot be obtained**, propose a constant withdrawal
   as a reference only for known monthly energy (MWh / 744). Contrast
   with energy-preserving blocks of mill operation and maintenance,
   retaining base pumping and other continuous demand. Bound the blocks
   with equipment and outage records; vary the pair split separately.
   For annual-only sites ask for monthly production and operating hours
   before specifying July energy. No assumption of interruptibility.
5. **Use existing [CVXOPF loads](../../../docs/modeling.md#loads-and-load-shedding).**
   A fixed `Load` per delivery, positive MW withdrawal, stable
   `device_id`, and 744 aligned MST rows in `df_load_p` and
   `df_load_q` suffice. Supply **all** explicit loads, including residual
   demand. Unknown MVAr needs a measured value or a declared power-factor
   sensitivity; check capacitor banks are not counted twice. Validate
   monthly customer energy and reserve independent coincident station
   P/Q for checking placement and timing before any dispatch study.

## Reproduce the screen

Use the [verified network and demand cache](README.md), the industrial
inventory from [the sector check](SECTOR_CHECKS.md#reproduce-the-checks)
and the county shapefile from [geography](GEOGRAPHY.md#rebuild).
The [MSHA downloads](https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp)
[`Mines.zip`](https://arlweb.msha.gov/OpenGovernmentData/DataSets/Mines.zip)
and [`MinesProdQuarterly.zip`](https://arlweb.msha.gov/OpenGovernmentData/DataSets/MinesProdQuarterly.zip)
are in the experiment's ignored `results/reconstruction/demand/` cache.
They change over time. [The offline check](industrial_checks.py) pins
the snapshots by SHA-256; preserve those files for exact replay.

```sh
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.reconstruction.industrial_checks /path/to/regrow/data/weather/c_05mr24.shp
```

Stdout reproduces [the screening table](MINE_SCREEN.csv). Of 504 Q3 2024
Arizona operator subunit records (294 IDs), keep all 19 with positive
summed hours and primary or secondary SIC 1021, plus three cement IDs
(SIC 3241, at least 30,000 hours for triage). Keep leading zeros in IDs.
Names, coordinates and codes come from the later registry snapshot.
Compare county of record with the polygon at the point, then take the
nearest bus at each of the two closest distinct station groups (WGS84
geodesic, bus ID breaks ties). Diagnostics on stderr include the energy
arithmetic from transcribed reports and three network paths. No archived
county estimates are redistributed or modified.
