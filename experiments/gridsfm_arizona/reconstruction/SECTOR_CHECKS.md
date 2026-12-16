# What the Arizona county loads represent

**Follow-up to question 2:** [Customer records](INDUSTRIAL.md) point to
two sites in two counties. The questions below preserve the original
comparison; the utility total is not a measure of Greenlee alone.

## Questions

The public inputs reproduce the commercial and industrial totals in the
2018 hourly sector files. Five questions affect their use for 2024:

1. **Agriculture.** The same agricultural electricity appears three times:
   once in industry (NAICS 11), then twice in agriculture (subtotals
   and their detail). That's an extra 2.22 TWh statewide. Has a newer
   version addressed this? For distinct sectors, should we remove
   NAICS 11 from industry and count it once in agriculture?
2. **Morenci.** The copper/nickel mining estimate works out to 16.57 MW
   per establishment. Greenlee gets 33 MW, whereas Morenci Water &
   Electric's two industrial accounts averaged 296 MW in July 2018.
   If we model large mines separately, how do we identify the demand
   already counted in Greenlee or distributed to other counties?
3. **Commercial coverage.** ComStock and the matched floor area yield
   17.05 TWh, versus 29.68 TWh of commercial sales. What Arizona data
   could supplement the 14 building types for public facilities, street
   lighting, data centers or other loads outside the inventory?
4. **Sales and PV.** Which customer classes need combining or reassignment
   for comparison with EIA-861? Are the building series gross of on-site
   generation throughout, and where are self-use and exports counted?
5. **Product version.** Is there a later Arizona series or downstream
   calibration? Which sector, utility or regional totals does it already
   use? Check these before applying any further corrections.

## Mining follow-up

[MW&E's filing, p. 4](https://images.edocket.azcc.gov/docketpdf/0000160569.pdf#page=4)
names both Morenci and Safford, so the comparison must include Graham County.
[Freeport's 2018 figures, p. 74](https://fcx.com/sites/fcx/files/documents/sustainability/2022-Climate-Report.pdf#page=74)
for those two mines add up to 2,606.4 GWh, almost exactly MW&E's
2,606.3 GWh of industrial sales. Adding just Bagdad and Sierrita brings
the four mines to 3,756 GWh. The 2014 inventory used for the 2018 series
has 3,050 GWh for copper/nickel mining in the entire state.

One option is to remove NAICS 212234 before constructing the county
totals, then represent the large sites individually and keep a remainder
for smaller operations. In [the source file](https://data.nlr.gov/system/files/97/County_industry_energy_use.gz),
Greenlee and Mohave show up under `naics=212234` but `subsector=42`,
so use the six-digit code. Check where the substitution belongs and
whether any downstream step already adjusts the mining allocation or
adds individual customers.

## Commercial: the archive matches the building calculation

I independently reconstructed each county's annual use from 6,014
Arizona baseline models in the 2021 ComStock AMY2018 release. Within
each county I divided weighted annual electricity by weighted floor
area, then multiplied by the 2019 inventory area excluding apartments
and unmatched buildings. This follows the [commercial calculation](https://github.com/eudoxys/loads/blob/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads/commercial.py#L217-L293)
using annual building records instead of the [quarter-hour profiles](https://github.com/eudoxys/loads/blob/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads/comstock.py#L74-L114).

| Arizona, 2018 | GWh |
|---|---:|
| Weighted ComStock before county floor-area adjustment | 15,131.592 |
| With matched area, using source electricity totals | 17,045.103 |
| With matched area, summing eleven electrical end uses | 17,045.105 |
| Archived hourly commercial series | 17,045.106 |
| EIA commercial retail sales | 29,683.550 |

The largest absolute county difference from the archive was 0.82 MWh
using totals and 0.66 MWh using end uses. A dropped electrical end use
or an interval conversion error in our aggregation is unlikely to
explain the 12.64 TWh gap. This checks annual energy, not hourly timing.
Coverage was 55.1–59.6% of sales for January–November in fixed MST.
The UTC archive ends seven hours short of a full local December. The
annual comparison uses all 8,760 archived hours.

The [DOE guidance for this release](https://www.energy.gov/sites/default/files/2022-12/bto-eulp-120722.pdf#page=21)
distinguishes the modeled building stock from total commercial demand.
One local example: Greenlee's commercial shape rests on a single strip
mall model. The county estimate is 2.66 GWh for the year; Morenci
alone reports 18.72 GWh of commercial retail sales.

The Arizona inventory includes 1,105.7 million matched ft², 226.9 million
unmatched ft² and 617.5 million apartment ft². At each county's modeled
intensity, even including all unmatched space would add only 3.50 TWh
(28% of the gap). That's a sensitivity calculation, not a bound; the
mix and intensities are unknown. [Apartment space was deliberately
excluded](https://github.com/eudoxys/loads/pull/18) because the residential
model already covers apartments. The [sales and metering review](DEMAND.md)
also rules out the reported small-scale PV volume as a complete explanation.
The remaining difference cannot yet be assigned to particular customers.

## Greenlee: a small weight for a large mine

The [industrial inventory](https://data.nlr.gov/submissions/97) describes
**2014**, published in 2018. [County Business Patterns](https://www2.census.gov/programs-surveys/cbp/datasets/2014/cbp14co.zip)
lists 21 copper/nickel mining establishments (NAICS 212234) in nine Arizona
counties. Each county's electricity in that category equals its count
times 0.495470525 TBtu, or 16.567 MW per establishment under the source
conversion. This matches the [allocation by establishment share](https://github.com/NatLabRockies/Industry-Energy-Tool/blob/a7f9d93c73c9392dc4e26e13b36fab9146196a43/data_foundation/Calculate_Mining.py#L33-L78).
Greenlee's two establishments fall in the 1–4 and 1,000+ employee classes.
The allocation gives no extra weight to the larger site.

In **2014 itself**, the inventory assigns 290.445 GWh to that mining
category and 301.349 GWh to Greenlee across all industries including
agriculture. [EIA-861](https://www.eia.gov/electricity/data/eia861/)
reports 2,179.258 GWh of industrial retail sales for Morenci Water &
Electric alone (12919, observed, two customers; only Greenlee listed).
The utility's listed county does not establish where it delivers this energy.
The 2018 monthly sales imply 285–308 MW on average, including 296 MW in
July. These are sales divided by calendar hours, not measured peaks.

In [2024 the utility](https://www.azcc.gov/docs/default-source/utilities-files/electric/annual-reports/morenci-water-and-electric-company/morenci-water-and-electric-companya8a0cf12-4da0-4e07-92bf-a326a3fc684a.pdf#page=2)
lists Greenlee, two industrial customers, 2,702.496 GWh of industrial
retail sales and no wholesale sales (pp. 2, 4). [Freeport's annual report](https://www.sec.gov/Archives/edgar/data/831259/000083125925000006/fcx-20241231.htm)
identifies the utility as the mine's supplier. The two establishments
are not necessarily the two accounts. We still need the delivery
points, meter boundaries and time series. Adding the full sales volume
on top of the distributed estimate would risk counting mining twice.

## A separate issue: agriculture enters the total three times

The [industrial calculation](https://github.com/eudoxys/loads/blob/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads/industry.py#L258-L268)
sums all industry codes, including NAICS 11. The [agriculture calculation](https://github.com/eudoxys/loads/blob/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads/agriculture.py#L136-L146)
sums every end-use row. For **each of 168 Arizona county × industry keys**
in NAICS 11, the two Direct Uses subtotals sum to the NAICS 11 entry,
and the remaining detail rows independently sum to the same entry.
[Total](https://github.com/eudoxys/loads/blob/c7409aedec51e539ae20ebca3d04bbe29d2ad2e3/loads/total.py#L191-L222)
adds both series. Converting each source TBtu to 293,100 MWh and
dividing by 365.2425 × 24 reproduces both flat MW columns in every
county within 1e−10 MW over all hours.

| Accounting check | AZ over 8,760 h (GWh) | Greenlee in July (GWh) |
|---|---:|---:|
| Industry, including one copy of agriculture | 12,336.870 | 25.577 |
| Separate agriculture, two additional copies | 2,220.899 | 1.826 |
| Archived sum | 14,557.769 | 27.403 |
| EIA industrial sales (state / MW&E, two counties likely) | 13,994.441 | 220.230 |

The July sales figure in the last row covers a different geography
from the three Greenlee rows. The duplicated agriculture explains why
the statewide industrial comparison looked much
closer. The overlap enters our [training target](../data_sources/county_estimate.py#L42-L54)
before TSGAM. The 2.22 TWh is a duplication in those inputs; it does
not measure the error in a later forecast. No series was changed.

## Reproduce the checks

Start with the [verified demand cache](DEMAND.md#rebuild). Put these
additional public files in `results/reconstruction/demand/` within the
experiment. [The offline check](sector_checks.py) verifies the source
hashes. It prints diagnostics only. No archive credentials or solver
are required once the inputs are present.

- [ComStock annual building metadata](https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/end-use-load-profiles-for-us-building-stock/2021/comstock_amy2018_release_1/metadata/metadata.parquet)
  as `comstock_amy2018_metadata.parquet`; [2019 West building inventory](https://data.openei.org/files/906/2019%20Commercial%20Building%20Inventory%20-%20West.xlsb)
  as `west2019.xlsb` (County sheet).
- [County_industry_energy_use.gz](https://data.nlr.gov/system/files/97/County_industry_energy_use.gz)
  and [agriculture_EndUse.gz](https://data.nlr.gov/system/files/97/agriculture_EndUse.gz).
- [cbp14co.zip](https://www2.census.gov/programs-surveys/cbp/datasets/2014/cbp14co.zip)
  and [f8612014.zip](https://www.eia.gov/electricity/data/eia861/archive/zip/f8612014.zip)
  (Sales_Ult_Cust row 1203 and Service_Territory row 5846).

From the repository root:

```sh
uv run --locked --extra dev --extra notebook --with pyarrow==25.0.1 --with python-calamine==0.6.2 --with xlrd==2.0.2 --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.reconstruction.sector_checks
```
