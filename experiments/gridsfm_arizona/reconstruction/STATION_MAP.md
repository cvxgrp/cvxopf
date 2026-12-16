# Plant connection review

![Arizona plant connection screens](STATION_MAP.png)

The colored dots are [plant locations](STATIONS.csv); short colored
leaders point to map labels. Gray lines join existing GridSFM buses.
No plant-to-bus connections have been added. Distance is to the nearest
bus at a reported grid voltage, not the nearest bus at any voltage.
The ten distant or voltage-mismatched sites are numbered 1–10.
Hoover and Headgate Rock require separate terminal and physical-share
evidence. The reported 525 and 530 kV values are not rounded to 500 kV.

Teal shows all 74 sites reporting only voltages below 69 kV, with the
four largest numbered. Some markers overlap. Review their feeder,
collector or step-up paths; a nearby transmission bus need not serve
the site. The group includes 864.2 MW of reference equipment and
19.4 MW of unresolved equipment. Values in the figure are nameplate MW
from the [fleet inventory](FLEET.md), including storage discharge where
present. They do not establish simultaneous output or connection limits.
Babbitt Ranch's start date within July remains unresolved.

After [rebuilding the network](README.md) and verifying the [station
screen](stations.py), use the same [county files](GEOGRAPHY.md) as the
network map. From the repository root:

```sh
uv run --locked --extra dev --extra notebook --with geopandas==1.2.1 python -m experiments.gridsfm_arizona.reconstruction.station_map /path/to/regrow/data/weather/c_05mr24.shp
```

[station_map.py](station_map.py) checks the station table, network and
county hashes before writing `results/reconstruction/STATION_MAP.png`
under the experiment.
