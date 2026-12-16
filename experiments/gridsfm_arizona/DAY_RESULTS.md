# Arizona, July 15, 2024: enforcing a battery energy budget

CVXOPF solved all three 24-hour AC problems from ordinary starts. In
GridSFM's generator representation, the 12 battery rows delivered 936 MW
**every hour** without having to charge. That supplied 22,464 MWh, or
14.21% of the 158,043 MWh day. With charging enabled and a cyclic energy
budget for each battery, the fleet shifted just 54.81 MWh and delivered
zero net energy. The cost of serving the same demand rose by **$309,419
(11.72%)** in both storage cases.

This compares two representations of the same equipment, not a system
with and without storage. The difference is not the economic value of a
battery or a forecast of utility costs. The prices are GridSFM bids, and
the day uses synthetic spatial allocations and a common irradiance proxy.

## What changed in the dispatch?

All times below are Arizona local interval starts (UTC−7); the day starts
at midnight. Costs are the sum of original generator polynomials on
per-unit output over 24 hours, pricing only positive battery discharge.

| Quantity | Generator | Short | Long |
|---|---:|---:|---:|
| Fleet energy capacity (MWh) | — | 2,694 | 3,369 |
| Total cost ($) | 2,639,116.82 | 2,948,535.33 | 2,948,535.33 |
| Change from generator ($) | — | +309,418.51 | +309,418.51 |
| Battery bid cost ($) | 370,656.00 | 831.13 | 831.13 |
| Other generation cost ($) | 2,268,460.82 | 2,947,704.20 | 2,947,704.20 |
| Charge / discharge (MWh) | 0 / 22,464 | 54.81 / 54.81 | 54.81 / 54.81 |
| Net battery injection (MWh) | 22,464 | 0 | 0 |
| Gas including gas turbines (MWh) | 44,858.63 | 64,339.86 | 64,339.86 |
| Coal (MWh) | 9,479.90 | 12,386.48 | 12,386.48 |
| Biomass (MWh) | 130.56 | 167.72 | 167.72 |
| Nuclear (MWh) | 53,110.35 | 53,110.35 | 53,110.35 |
| Hydro (MWh) | 11,133.60 | 11,133.60 | 11,133.60 |
| Unspecified (MWh) | 240 | 240 | 240 |
| Solar dispatched / curtailed (MWh) | 17,445.94 / 0 | 17,445.94 / 0 | 17,445.94 / 0 |
| Branch real losses (MWh) | 820.18 | 781.15 | 781.15 |

In each storage solution the fleet charged **44.65 MW at 10:00 and
10.16 MW at 11:00**, held the energy through the afternoon, and discharged
**54.81 MW at 19:00**. This was two hours after peak demand (8,100.35 MW
at 17:00), when solar output had dropped to 24.99 MW. The other hourly
net battery powers were below 0.0001 MW in magnitude. The other generators
provided an additional 22,424.97 MWh, primarily from gas. Their added cost
of $679,243 was partly offset by $369,825 less in battery bids.

The operating conditions and bids matter. The battery bids charge at
least $15 per MWh discharged, on top of what the system pays to generate
charging energy. No available solar was curtailed even in the generator
case. The observed small shift is consistent with a limited incentive to
cycle. This experiment did not vary those bids or estimate their causal
effect.

## What did the three unknown durations change?

The only difference between short and long was increasing the assumed
duration of #51, #60 and #75 from one to four hours. Their combined 225 MW
gained 675 MWh. None of the 12 units reached an energy limit in either
solution. Even in short the highest individual state of charge was 69.02%
(#51). A uniform 50% initial and terminal fraction makes the extra headroom
symmetric. Values below include all 25 energy boundaries.

| Generator ID | Short min–max (MWh) | Long min–max (MWh) |
|---|---:|---:|
| 37 | 82.00–84.03 | 82.00–84.03 |
| 40 | 52.50–52.57 | 52.50–52.57 |
| 51 | 50.00–69.02 | 200.00–219.02 |
| 57 | 15.00–16.72 | 15.00–16.72 |
| 60 | 12.50–14.01 | 50.00–51.51 |
| 63 | 25.00–28.69 | 25.00–28.69 |
| 65 | 520.00–528.56 | 520.00–528.56 |
| 71 | 200.00–203.85 | 200.00–203.85 |
| 73 | 150.00–153.85 | 150.00–153.85 |
| 74 | 180.00–186.95 | 180.00–186.95 |
| 75 | 50.00–50.20 | 200.00–200.20 |
| 84 | 10.00–13.37 | 10.00–13.37 |
| Fleet | 1347.00–1401.81 | 1684.50–1739.31 |

The independently audited short solution remained feasible in long after
adding 150, 37.5 and 150 MWh at every boundary for the three units. Its
reconstructed cost was unchanged at $2,948,535.329672. The independent
long solve returned a cost $0.00000083 higher, well inside the accounting
tolerance. After that translation the largest energy difference was below
0.000002 MWh; the largest active-power difference over all generators was
below 0.000004 MW. These conclusions concern this day, these local solutions
and these three duration assumptions. Storey's duration transfer and the
Superstition and Chirreon proxies were **not** varied.

## Network outcomes

| Quantity | Generator | Short | Long |
|---|---:|---:|---:|
| Voltage range (p.u.) | 0.97564–1.06699 | 0.97582–1.06711 | 0.97582–1.06711 |
| Highest terminal loading (%) | 96.225 | 96.230 | 96.230 |
| Smallest branch angle margin (°) | 12.28 | 16.46 | 16.46 |
| Signed interface min–max (MW) | −176.44 to +563.02 | +5.31 to +849.67 | +5.31 to +849.67 |
| Realized battery Q min–max (MVAr) | −93.64 to +94.75 | −50.76 to +83.47 | −50.76 to +83.50 |

All three had their highest loading at branch 448's from terminal at
12:00. Voltage minima were at 03:00 and maxima at 12:00. The signed
eight-branch interface reached its minimum and maximum at 10:00 and 19:00
in generator, and 11:00 and 20:00 in both storage cases. It stayed within
±2,100 MW. This statistic is not the complete interchange between the two
load groups. Battery Q is a realized dispatch under rectangular limits,
not a unique requirement or an inverter capability validation.

## Numerical evidence

| Measure | Generator | Short | Long |
|---|---:|---:|---:|
| IPOPT iterations | 43 | 47 | 47 |
| IPOPT seconds | 23.81 | 27.34 | 27.76 |
| CVXOPF solve call (s) | 24.51 | 28.01 | 28.41 |
| Worker wall (s) | 26.49 | 30.03 | 30.24 |
| Peak sampled RSS (GiB) | 2.48 | 2.39 | 2.39 |

All three returned native status 0 and CVXPY optimal from ordinary starts.
Each worker exited normally. Peak RSS was sampled about every half second.
The solve call includes compilation and saving the start. These are single
observations, not benchmark distributions. See [reviewed limits](DAY_PLAN.md).

On offline reanalysis all original graph rows and leaf bounds passed.
Worst nodal P/Q mismatches from voltages were below 6 × 10⁻⁹ MW and
1.6 × 10⁻⁷ MVAr. Per-device daily net energy errors were below 1.4 × 10⁻¹³
MWh. Independently repricing the saved physical outputs from the source
polynomials reproduced daily objectives within $0.00000033. This demonstrates
feasibility to the stated tolerances, not global optimality.

[Reproduction commands](README.md#one-day-battery-study) ·
[Data sources](data_sources/LAB_NOTES.md) · [Battery matches](battery_sources/LAB_NOTES.md) ·
[Laboratory record](LAB_NOTES.md)
