# What the Arizona extract leaves out

The [40 candidate interstate circuits](BORDER.csv) come from the Western
GridSFM model. None is in the standalone Arizona model. Twelve touch
Arizona buses that **also** are absent from that model. Adding the circuits
alone would leave those ends unresolved. No extension or transfer limit
is adopted here.

To see which missing ends connect back to the state network, restrict
Western to in-service branches with **both** ends in Arizona. The main
component has 738 buses, including all 730 matched buses. It reaches
31 crossings: 28 at matched buses (`direct`) and three through additional
equipment (`via_extra`, Western branches 91, 112 and 231). The remaining
nine (`separate`) touch seven other components with 13 buses in total.
For example, Western bus 875 connects to both Nevada and Utah but has
no in-state path to the main network. A state-only study needs to account
for these areas explicitly before assigning customers or trade. This is
model connectivity, not evidence of actual service or a physical island.
The CSV's `az_component` is the minimum Western bus ID in each Arizona-only
group and `az_component_buses` its size.

| Far end | Western circuits | Attach to existing AZ bus | Missing AZ end | Also in Desert SW | One nearby same-kV bus in state extract |
|---|---:|---:|---:|---:|---:|
| CA | 15 | 8 | 7 | 0 | 9 |
| NM | 14 | 13 | 1 | 0 | 5 |
| NV | 8 | 6 | 2 | 8 | 6 |
| UT | 3 | 1 | 2 | 3 | 2 |
| Total | 40 | 28 | 12 | 11 | 22 |

Count each Western circuit once. Desert Southwest covers AZ, NV and UT;
its 11 crossings recur with the same keys, jurisdictions, kV and A ratings
in Western. There are 35 Western bus pairs: five have two circuits each
(branches 5/96, 133/735, 137/139, 142/842 and 160/161). Retain both keys
pending utility verification. Shared endpoints alone do not establish
duplicate records. No regional DC link touches Arizona.

All eight extracts' bus coordinates lie inside US counties. No candidate
ends in Colorado or Mexico. The [pinned US release](https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/tree/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/16h)
has no Mexico extract. This screen cannot exclude actual international
ties or recover line routes that cross a boundary and return. Ask utilities
for the physical circuits, terminal meters, operating status, ratings,
metering conventions and agreements, including those with Mexico.
The internal AZPS–PACW interface is not part of this count.

## What can be matched

[border.py](border.py) locates **all** bus coordinates in each extract
using the [same verified county polygons](geography.py) as the map,
transforming WGS84 points to NAD83 before testing polygon interiors.
An interstate candidate has exactly one endpoint in Arizona. Each
standalone state extract (AZ, CA, CO, NM, NV, UT) has only in-state buses;
none of the five neighbors shares an Arizona circuit key.

Both regional extracts include all 1,356 standalone Arizona keys. Restrict
each regional graph to those keys, then match buses by identical sets of
incident keys, ignoring endpoint order. All 730 signatures are unique and
match at the same nominal kV. Local row numbers and coordinates can
change; 35 lines in Desert Southwest and 38 in Western reverse direction.
No transformer reverses.

| Extract | Geographic AZ buses | Extra internal lines | Extra internal transformers |
|---|---:|---:|---:|
| Arizona | 730 | — | — |
| Desert Southwest | 733 | 0 | 15 |
| Western | 751 | 8 | 31 |

Seven extra transformers in each region join existing Arizona bus pairs
14–15, 58–59, 70–71, 83–84, 288–289, 290–291 and 720–721. Each pair has
three circuits already. All other extra internal branches have at least
one unmatched end.

Both regional extracts use the same 100 MVA base as Arizona but **double
every shared A, B and C rating**. Series resistance is one third throughout;
reactance is one third on 1,302 circuits, unchanged on 25 and different
from both on 29. Both ends' nonzero charging susceptances triple on all
822 lines. These are comparisons of synthetic parameters, not independent
measurements. Neither the regional limits nor their sum establishes
transfer capability. Do not splice regional values into the state case
or infer a correction factor for missing circuits.

## Reading and reproducing the evidence

Each row gives Western branch and bus IDs, endpoint coordinates, nominal
kV, circuit key and model rate A (per unit times 100, MVA). `az_end`
identifies the Western from or to end, not a meter or flow direction.
Blank `az_bus` means no standalone Arizona match; blank `desert_sw_branch`
means no corresponding crossing there. `neighbor_candidates` lists
standalone far-state bus IDs and WGS84 geodesic distances in meters as
`id:meters` separated by semicolons. The exploratory 250 m same-kV screen
finds one candidate for 22 circuits, two for four and none for 14.
No nearest-bus assignment is made.

From the repo root, supply REGROW's `data/weather/c_05mr24.shp` and its
.dbf, .prj and .shx companions (commit
`5e1807f6db4afd05ec839176166ddae16d49a61a`):

```sh
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 python -m experiments.gridsfm_arizona.reconstruction.border /path/to/c_05mr24.shp --fetch
```

The command fetches missing model JSONs only, checking the SHA-256 pins
in [border.py](border.py) and [inputs.py](../inputs.py). All use the
`2024-07-15T16:00` label. Arizona uses `results/inputs/`; comparison
files use `results/reconstruction/border/`. Omit `--fetch` for local-only
verification. The command reports graph comparisons and verifies the
CSV byte-for-byte, or creates it if absent. It uses no legacy operating
points, devices, or assignment tables.
