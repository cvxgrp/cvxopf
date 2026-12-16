# July 2024: where the accounting boundary matters

The [state account](EXCHANGE.json) reports **12,620.224 GWh** net
generation and **11,006.180 GWh** retail sales. The difference, 1,614.044
GWh, includes other terms besides trade. Statewide sales include some
customer-sited energy. The three-area demand series below covers different
customers, losses and generation. We cannot assign either difference to
the [40 candidate crossings](BORDER.md).

## What the balancing authorities report

[July clock](july.py): 744 consecutive hourly intervals in fixed UTC−7,
beginning July 1 at 07Z, first UTC hour ending 08Z, last ending August 1
at 07Z. The July 15–21 subset has 168 hours. PUDL reported values only,
without adjusted or imputed series. All energy below is in MWh; positive
interchange means outward from the reporter.

| AZPS + SRP + TEPC | July | July 15–21 |
|---|---:|---:|
| Net generation | 10,392,369 | 2,366,727 |
| Demand | 10,607,892 | 2,389,329 |
| Reported total interchange | −215,513 | −22,600 |
| Generation − demand − total interchange | −10 | −2 |
| External pairs, reported by inside areas | −62,333 | +8,192 |
| Both ends of internal pairs, signed sum | −153,547 | −30,792 |
| Total interchange − all reported pairs | +367 | 0 |

The last three rows sum to reported total interchange **each hour**.
The internal residual is dominated by AZPS–SRP (−153,233 MWh). The
total-minus-pairs discrepancy occurs for SRP on July 29, all 24 hours,
reaching 931 MWh in absolute value. That discrepancy has no identified
cause here. The three-area production balance differs by −1 MWh in
ten hours. Keep these differences separate.

In all 744 hours some outside pairs show inward transfers and others
outward. Their positive reports sum to 2,020,122 MWh and negative
reports to −2,082,455 MWh. Across the perimeter, 375 hours net outward
and 369 inward. These are sums of signed bilateral reports, not gross
physical flows. The [pair table](EXCHANGE.csv) gives both ends on
overlapping hours, reversing the other end's sign. LDWP reports only
223 of 744 hours with AZPS. No zero fill or averaging. Internal pairs
appear twice, once per reporting authority; count only one direction
when measuring disagreement.

For example, SRP reports 355,097 and 582,420 MWh inward from DEAA
and HGMA respectively. Their generation is in Arizona. Four Corners
in New Mexico is partly within AZPS. See the [plant and delivery
examples](../generator_sources/LAB_NOTES.md#ownership-is-a-cross-check-not-an-hourly-schedule).
A physical state account needs meters, tie losses, pseudo-tie and
dynamic schedule adjustments. The internal AZPS–PACW path is not
a border. Do not use a balancing injection to close the difference.

## State and time controls

Arizona [Table 10](https://www.eia.gov/electricity/state/xls/SEP%20Tables%20for%20AZ.xlsx)
closes separately in annual MWh: 116,026,511 net generation equals
90,843,288 sales + 549,614 direct use + 4,238,707 losses + 719,321
unaccounted + 2,384 international exports + 19,673,197 net interstate
exports. No annual term was allocated to a month or hour. For future
hourly state accounting, retain generation net of station service,
storage discharge/charge counted once, substation withdrawals, physical
imports/exports and transmission losses at consistent ends. Missing
physical series leave the residual unknown.

One of 5,760 comparisons to the archived direct API values differs:
SRP demand at July 14 12Z ending is 4,838 MWh in the API versus 4,839
in the PUDL release. These comparisons include overlapping series;
they check hour alignment and source revisions, not independent meters.
All study-week controls agree.

## Rebuild

From the repository root, with the cached [direct EIA series and state
profile](../data_sources/LAB_NOTES.md#reconstructing-these-checks)
and [July week region file](../generator_sources/LAB_NOTES.md#data-trail-for-this-check)
under `results/generator_sources/` (see [source pins](exchange.py)):

```sh
uv run --locked --with pyarrow==25.0.1 --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.reconstruction.exchange --fetch --verify
```

[The reader](exchange_data.py) fetches the footer and complete row
groups covering the interval in PUDL v2026.12.0
[operations](https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/v2026.12.0/core_eia930__hourly_operations.parquet)
and [interchange](https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/v2026.12.0/core_eia930__hourly_interchange.parquet),
checking ETags and four range hashes. Omit `--fetch` to repeat offline.
No partial file from an earlier investigation is used. The hourly
table, including both UTC endpoints and local starts, is regenerated
under `results/reconstruction/exchange/three_area_hourly.csv`. The
compact report pins its hash. For direct API archive discrepancies,
use the original response bytes or review the new vintage separately.
