# Plant locations and possible connections

[Map](STATION_MAP.md) · [All site screens](STATIONS.csv) · [Wind and solar registry check](REGISTRIES.csv)

Of 169 [plant codes](FLEET.md) with operating or unresolved components,
48 have an exact-voltage bus within 1 km. They account for **72.9% of
reference nameplate MW**. That makes them good candidates for checking
against station drawings, not verified connections. A site's grid
voltage need not apply to each generator. No injections have been placed.

| WGS84 distance at a reported voltage | Sites | Reference MW | Unresolved MW |
|---|---:|---:|---:|
| At most 1 km | 48 | 25,331.3 | 504.7 |
| More than 1 through 15 km | 37 | 4,848.7 | 0 |
| More than 15 km | 7 | 1,267.5 | 163 |
| Only voltages below 69 kV | 74 | 864.2 | 19.4 |
| Other unmatched voltage | 3 | 2,420.1 | 0 |

The two distances are review thresholds, not line lengths. The table
includes battery discharge MW, not a simultaneous plant export limit.
Use EIA plant coordinates throughout, retain the nearest bus at any
voltage and the nearest two distinct provisional stations with an exact
match to one of the plant's reported kV values. Break distance ties by
bus ID. No kV rounding, forcing a feeder onto transmission, or using a
nameplate fraction to split a shared limit. Missing fields are blank.

## What to check first

- All 169 sites plot in Arizona. EIA labels Poseidon Solar (57318) Gila
  and Red Rock (60467) Maricopa; both points plot in Pinal. The reverse
  screen of EIA plant coordinates inside Arizona also finds Nevada's
  Hoover record 154. Do not add it to the Arizona units (8902). Establish
  the terminals, water budget and physical share of generation first.
- The nearest same-kV state buses to Hoover and Headgate Rock are 92.1
  and 28.2 km away. Western has named buses 225 and 465 only 129 and
  89 **meters** away respectively. Western 465 connects to 65 at
  Headgate Rock, in a [group](BORDER.md) with California connections
  but no in-state path to the main component. Review those external
  paths before modeling La Paz loads at the state's lone 500 kV bus.
- Arlington Valley and Harquahala report 530 and 525 kV. Named 500 kV
  stations are within 0.3 km. Sun Streams 3 reports 525 kV; check the
  [shared Chukar line](../generator_sources/LAB_NOTES.md#proposed-bus-assignments)
  rather than choosing Redhawk solely because it is closer. Preserve
  independently documented collector evidence for utility confirmation.
- All 22 [customer-sited sales facilities](DEMAND_HOSTS.csv) in 2024
  appear among plants with operating PV. Grouping the annual sales by
  facility **before** linking to sites preserves 738,806 MWh once.
  Eleven Mile's 667,725 MWh cannot be assigned independently to its PV
  and battery. Use monthly sales and physical site metering to determine
  what actually crosses the connection.

## Wind and solar

Join by plant code and technology. Of 105 operating PV sites, 102 have a
USPVDB row, covering 4,226.5 of 4,377.2 MW **EIA nameplate**. The others
are Agua Fria, Kingman and Agave. Solana's two thermal units stay out of
PV even though its registry row is labeled PV. Do not substitute a
registry rating, summer capability or dispatch for inverter nameplate.
Retain [project-level rating evidence](../generator_sources/LAB_NOTES.md#why-keep-two-capacity-columns)
for technical review before modeling hourly availability.

USWTDB links 422 turbines to the eight reference wind plants and July
starter Babbitt Ranch. Sum turbine kW once, not the repeated project
rating. The linked sum is 1,230.96 MW versus 1,234.5 MW in EIA including
Babbitt. Another 115 turbine records have no EIA ID, two with reported
ratings and 113 without; no name-only additions. The offset column uses
the mean linked turbine coordinates or solar project center, not a
connection point. Registry vintages can postdate the study.

After the independent screen, compare the old 14 generator-based solar
placements (848 MW on the earlier project basis). Nine agree with the
closest exact-kV station, Kayenta agrees with the second; Agua Fria,
Arlington Valley Solar Energy II, Mesa Carport and Wilmot match neither.
This is a check of placement rules only. Do not import those assignments.

## Rebuild

Rebuild [network](README.md), [fleet](FLEET.md), and [demand](DEMAND.md)
first. Obtain the pinned [USPVDB wrapper](../generator_sources/LAB_NOTES.md#rebuild-and-checks)
at `results/solar_inputs/az_projects.json` and the unmodified [Arizona
USWTDB response](https://energy.usgs.gov/api/uswtdb/v1/turbines?t_state=eq.AZ&order=case_id)
at `results/reconstruction/az_turbines.json`. Both hashes are in
[stations.py](stations.py). Request archived inputs if the API changes.
Use the same county files as [the network](GEOGRAPHY.md#rebuild).

```sh
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 --with openpyxl==3.1.5 python -m experiments.gridsfm_arizona.reconstruction.stations /path/to/c_05mr24.shp --verify
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 python -m experiments.gridsfm_arizona.reconstruction.station_checks --historical
```

The first command verifies the two retained tables and writes copies,
unkeyed turbines and out-of-state plant exceptions in ignored
`results/reconstruction/`. The second requires the Western source
from [the border comparison](BORDER.md); omit `--historical` to run
without the old solar table. Neither check changes the candidate list.
