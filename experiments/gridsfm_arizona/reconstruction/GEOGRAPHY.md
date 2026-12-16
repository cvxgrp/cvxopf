# Arizona network geography

The Arizona extract has one connected component, with 730 buses at 724
distinct coordinates. Every bus is strictly inside one Arizona county.
No bus in this extract supplies an external endpoint. The right panel
uses a different model to identify potential connections for review.

![Arizona network and candidate border connections](GEOGRAPHY.png)

The left panel shows sites at their highest-voltage bus, with larger
markers for higher voltage. Lines join bus coordinates directly, so
parallel circuits overlap. The dashed mixed-voltage spans are 37
positive-length records marked as transformers. The right panel shows
the Arizona ends of [Western circuits](BORDER.csv), with dashes toward
the far ends (some outside the frame). Symbols can overlap, including
different voltage levels at one location. Neither panel shows surveyed
routes or establishes a point of interconnection. North is up; the
horizontal scale is approximate at the latitude of the bar.

## What counts as a site?

[GEOGRAPHY.csv](GEOGRAPHY.csv) keeps one row per original `bus_i`. The
`site` key is the smallest bus ID in each connected group formed using
only in-service, zero-length transformer records with `XFMR_` keys (497
records). This gives 604 provisional sites: 493 single buses and 111
groups spanning voltage levels. All groups fall within single counties.
The `component` key applies the same numbering to the full in-service
graph. Neither grouping changes the network. Equal names or coordinates
do not establish station identity; 236 names are `BUS_` placeholders.
Request a utility station crosswalk before using these groups for
equipment or service assignments.

| Nominal kV | Buses | Same-voltage line records |
|---:|---:|---:|
| 500 | 43 | 59 |
| 345 | 28 | 36 |
| 230 | 143 | 159 |
| 138 | 35 | 46 |
| 115 | 63 | 58 |
| 69 | 418 | 464 |
| Total | 730 | 822 |

For orientation, the longest reported 500 kV spans include Saguaro–BUS_52
(branch 136, 333 km), Dugas–Navajo (92, 328 km) and Coronado–Silverking
(122, 291 km). At 345 kV, note BUS_43–Liberty (89, 242 km), Greenlee–Vail
(206, 207 km) and the two Glen Canyon–Flagstaff circuits (107 and 195,
about 200 km each). These are source lengths and nominal **bus** voltages;
see the [network audit](NETWORK.json) for circuit-key disagreements.

## Coverage

| County | Buses | Provisional sites | Highest kV |
|---|---:|---:|---:|
| Apache | 8 | 6 | 500 |
| Cochise | 33 | 26 | 345 |
| Coconino | 19 | 15 | 500 |
| Gila | 8 | 8 | 345 |
| Graham | 8 | 7 | 230 |
| Greenlee | 11 | 9 | 345 |
| La Paz | 1 | 1 | 500 |
| Maricopa | 376 | 314 | 500 |
| Mohave | 39 | 30 | 345 |
| Navajo | 23 | 18 | 500 |
| Pima | 57 | 52 | 345 |
| Pinal | 101 | 79 | 500 |
| Santa Cruz | 2 | 2 | 138 |
| Yavapai | 25 | 20 | 500 |
| Yuma | 19 | 17 | 500 |

La Paz has just bus 125 (500 kV). Santa Cruz has buses 90 and 690 (both
138 kV). County membership does not establish who serves customers.

Of 40 Western interstate circuits, 28 match 18 Arizona buses. Only
**8 of those 28** have an Arizona bus within 10 km of the corresponding
border. The nearest bus to New Mexico is 198 (about 10.6 km); the
Western comparison nevertheless identifies 14 crossings there, 13
with an Arizona bus match. Distance alone is a poor tie screen.

For Mexico the triangles flag proximity only, using an illustrative
10 km band. Seven Yuma buses (171, 172, 563, 567, 568, 619, 730) and
two Cochise buses (742, 807) are at 69 kV. Santa Cruz bus 690 is at
138 kV. This check neither confirms nor rules out a crossing. Ask for
cross-border circuits, terminal IDs, voltages, normal switching states
and meter locations, including lines whose terminals lie beyond the band.

## Rebuild

First rebuild [network.json](network.py) in the experiment results
directory and verify [BORDER.csv](BORDER.csv) with [border.py](border.py).
The latter supplies only the right-panel overlay. Obtain the four
`data/weather/c_05mr24` files (.shp, .shx, .prj and .dbf) from
[REGROW at 5e1807f6](https://github.com/slacgismo/regrow/tree/5e1807f6db4afd05ec839176166ddae16d49a61a/data/weather)
with authorized access. [geography.py](geography.py) checks the SHA-256
of each file. No old bus/county, generator, load or allocation table
enters the computation.

From the repository root:

```sh
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 python -m experiments.gridsfm_arizona.reconstruction.geography /path/to/regrow/data/weather/c_05mr24.shp --verify
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 pytest -q experiments/gridsfm_arizona/reconstruction/test_geography.py
```

The first command rebuilds the CSV and PNG under
`results/reconstruction/` and checks the CSV byte for byte against the
review copy. Rendering may depend on fonts. Input longitude and latitude
are treated as WGS 84 degrees, transformed to NAD83 (EPSG:4269) for
county containment. Shared Arizona boundary segments with CA, NV, UT
and NM are extracted from the polygons. Colorado touches only at a point.
The remaining connected southern segment is taken as the Mexico border.
`km_*` gives the shortest planar distance to each segment in NAD83 /
UTM zone 12N (EPSG:26912), in km. Rounding to 0.001 km is for repeatable
comparison, not a claim of survey accuracy.
