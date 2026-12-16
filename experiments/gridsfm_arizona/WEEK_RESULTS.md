# Arizona, July 15–21, 2024: joint 168-hour AC dispatch

The first run assumed one hour of storage for the three unidentified
units. A [four-hour sensitivity](#four-hour-sensitivity) changed their
dispatch substantially but reduced total weekly cost by just 0.0015%.
Using [EIA site evidence](battery_sources/LAB_NOTES.md) for two units,
the [revised fleet](#revised-fleet) isolates the remaining unknown, #75.

## One-hour baseline

One full AC solve on the 730-bus case passed the [day study's physical
and cost checks](DAY_PLAN.md) in **6 min 29 s** including compilation,
archiving and audit. Peak sampled worker RSS was **7.44 GiB**. This
week's dispatch used the entire 2,694 MWh energy range of the short
fleet. On [Monday alone](DAY_RESULTS.md), under the same inputs but
with each battery required to return to half full that night, the
fleet moved only 54.81 MWh and reached neither energy limit.

## Where the energy went

The fleet began with 1,347 MWh. Over Monday it accumulated **774.71 MWh
net** to carry into Tuesday. It reached full charge at noon Tuesday,
and between Thursday morning and Saturday night it drew down the
energy built up earlier in the week. The Friday and Saturday 19:00
hours had nearly identical demand less available solar, about 8,487 MW.
The fleet discharged 459 MW in each. By Saturday 21:00 it was empty.
On Sunday it charged 1,347 MWh with essentially no discharge: each unit
had to finish the week at its starting level.

All times are Arizona local (UTC−7); each row covers midnight to midnight.
Charge and discharge sum positive magnitudes across batteries. The final
column is the sum of the 12 states at the **following** midnight.

| July | Demand (MWh) | Solar (MWh) | Charge (MWh) | Discharge (MWh) | End energy (MWh) |
|---|---:|---:|---:|---:|---:|
| Mon 15 | 158,043 | 17,446 | 797.39 | 22.68 | 2,121.71 |
| Tue 16 | 161,857 | 17,304 | 572.29 | 590.90 | 2,103.10 |
| Wed 17 | 165,369 | 15,955 | 391.12 | 330.34 | 2,163.88 |
| Thu 18 | 165,798 | 14,345 | 90.58 | 748.34 | 1,506.12 |
| Fri 19 | 169,427 | 17,334 | 500.60 | 1,195.77 | 810.94 |
| Sat 20 | 168,016 | 16,437 | 332.84 | 1,143.78 | 0.00 |
| Sun 21 | 152,743 | 16,075 | 1,347.00 | 0.00 | 1,347.00 |
| Week | 1,141,253 | 114,896 | 4,031.81 | 4,031.81 | 1,347.00 |

All 12 batteries deviated from 50% at all six internal midnights.
Every unit reached both energy bounds (within 0.0001 MWh), and none
reached a charge or discharge power limit. The three unmatched units
#51, #60 and #75 have assumed one-hour capacities totaling 225 MWh.
They delivered 451, 100 and 294 MWh over the week, respectively. The
day's insensitivity to duration is a poor basis for extrapolation here.
A bound being reached does not establish its economic value. Both weekly
cases allow energy to move across days; neither uses seven daily resets.

## Cost, network and computation

The source polynomials give **$22,031,339.60**, including $62,584.68
for battery discharge. The fleet supplied zero net energy. Branch losses
were 5,643.35 MWh. Essentially all available solar was dispatched under
the [Phoenix irradiance proxy](data_sources/LAB_NOTES.md). Voltage
magnitudes ranged from 0.97582 to 1.06710 p.u.; branch 448's from end
at Monday noon again set the maximum loading (96.23%). The smallest
branch angle margin was 15.70°. The signed interface ranged from 21.70
to 893.56 MW within the ±2,100 MW limits.

| Single observed run | Mon 15, short | Full week, short |
|---|---:|---:|
| IPOPT iterations | 47 | 58 |
| IPOPT time (s) | 27.34 | 375.58 |
| CVXOPF solve call (s) | 28.01 | 381.63 |
| Worker wall (s) | 30.03 | 388.85 |
| Sampled peak worker RSS (GiB) | 2.39 | 7.44 |

The week took 12.95 times the worker time and 3.11 times the sampled
resident memory. A stack sample located expensive startup work in the
sparse linear solver; see the [lab notes](LAB_NOTES.md). These are
individual observations, not a scaling law. RSS excludes swapped or
compressed pages. The solver returned a local solution for a reconstructed
network with ideal storage and perfect foresight. Independent reconstruction
gave maximum nodal mismatches below 6 × 10⁻⁹ MW and MVAr, cumulative energy
errors below 5 × 10⁻¹³ MWh per unit, and agreement with the solver objective
within $0.000002.

## Four-hour sensitivity

Changing only the assumed durations of #51, #60 and #75 from one to
four hours adds 675 MWh with no change in power ratings. The extra
capacity was used, but the net change in weekly cost was **−$333.06**.

| Measure | 1 h | 4 h |
|---|---:|---:|
| Fleet energy capacity (MWh) | 2,694 | 3,369 |
| Three units discharged (MWh) | 845.48 | 1,043.56 |
| Other nine discharged (MWh) | 3,186.34 | 3,080.43 |
| Fleet discharged (MWh) | 4,031.81 | 4,123.98 |
| Peak fleet discharge (MW) | 459.23 | 463.72 |
| Peak fleet charge (MW) | 309.37 | 336.94 |
| Cost of nonbattery generation ($) | 21,968,754.91 | 21,966,967.08 |
| Battery discharge bids ($) | 62,584.68 | 64,039.46 |
| Total cost ($) | 22,031,339.60 | 22,031,006.54 |
| Branch losses (MWh) | 5,643.35 | 5,642.62 |
| Peak terminal loading (%) | 96.2304 | 96.2306 |
| IPOPT iterations | 58 | 59 |
| Worker wall (s) | 388.85 | 380.43 |
| Sampled peak worker RSS (GiB) | 7.44 | 7.11 |

Both fleets filled at noon Tuesday and reached peak discharge Saturday
at 19:00. The four-hour fleet had 116.21 MWh left at the start of Sunday,
versus zero in the baseline. Each battery had to return to 50% by the end
of Sunday, so the larger fleet had 337.5 MWh more at **both** endpoints.
Relative to those starting levels, the four-hour fleet accumulated up to
337.50 MWh more and later drew down up to 221.29 MWh further. The largest
absolute change in fleet injection was 41.40 MW (more charging Tuesday
at 09:00). The mean absolute change across the 168 hours was 6.65 MW.

The short dispatch remained feasible and equally priced when translated
to the new starting levels. Its centered operating ranges for #51, #60 and
#75 were [150, 250], [37.5, 62.5] and [150, 250] MWh. The new schedule
went beyond both ends of every range: [0, 400], [0, 100] and [105.02, 400]
MWh respectively. #60 reached its 25 MW charging limit Sunday at 06:00.
The extra 198.08 MWh discharged by these three partly displaced 105.91 MWh
of discharge from the other nine.

GridSFM's gas-turbine and biomass outputs fell 58.34 and 4.03 MWh,
respectively, while its separate gas category rose 61.65 MWh. Solar
dispatch was unchanged. The $1,787.84 reduction in other generation costs
was largely offset by $1,454.78 more in battery discharge bids. Branch 448
still set peak loading. The signed interface ranged from 27.58 to 893.56 MW
versus 21.70 to 893.56 MW.

For this week and these bids, duration matters more for the schedules of
individual units than for total operating cost. These are two audited local
solutions. Their cost difference is neither a guaranteed marginal value of
storage nor an annual savings estimate.

[Reproduction](README.md#one-continuous-week) · [Weekly inputs](WEEK_INPUTS.json)
· [Comparison and line plots](week_comparison.py)

## Revised fleet

The 2024 EIA records and earlier EIA data in REGROW support two candidate
sites. We modeled #51 as Wilmot (30 MW / 60 MWh) and #60 as Agua Fria
(25 MW / 100 MWh). The Wilmot rating differs from GridSFM's 100 MW.
Neither match is a confirmed unit ID. Both runs kept GridSFM's discharge
bids and reactive limits. At Desert Sands, the identified battery is
already represented by #40. We kept the additional #75 at 100 MW and
varied only its duration. Total fleet power was 866 MW in both runs.

| July 15–21, 2024 | #75 at 1 h | #75 at 4 h |
|---|---:|---:|
| Fleet capacity (MWh) | 2,729 | 3,029 |
| #75 energy range (MWh) | 0–100 | 57.11–400 |
| #75 discharged (MWh) | 304.25 | 342.89 |
| Other 11 discharged (MWh) | 3,713.40 | 3,706.45 |
| Fleet discharged (MWh) | 4,017.65 | 4,049.34 |
| Peak fleet discharge (MW) | 458.46 | 459.72 |
| Peak fleet charge (MW) | 311.31 | 322.94 |
| Nonbattery generation ($) | 21,969,020.03 | 21,968,426.66 |
| Battery discharge bids ($) | 62,390.14 | 62,877.92 |
| Total cost ($) | 22,031,410.17 | 22,031,304.58 |
| Branch losses (MWh) | 5,643.39 | 5,643.83 |
| IPOPT iterations | 58 | 57 |
| Worker wall (s) | 364.19 | 358.33 |
| Sampled peak worker RSS (GiB) | 8.65 | 7.83 |

The additional 300 MWh changed **when #75 stored energy**. Both
schedules start and finish half full. Adding 150 MWh to every boundary
of the one-hour schedule gives a feasible four-hour schedule with the
same cost, confined to [150, 250] MWh. Instead, the four-hour solution
filled #75 to 400 MWh by noon Tuesday and drew it down to 57.11 MWh by
Sunday morning. Compared with that translated schedule, it went above
250 MWh at 104 boundaries and below 150 MWh at 16 of the 169 boundaries.
Neither run needed the full 100 MW from #75. In contrast, #51 reached its
revised 30 MW charge or discharge limit in eight and seven hours, respectively.

The additional 38.64 MWh of discharge from #75 displaced 6.95 MWh from
other batteries. The two fleets' hourly net injections differed by
2.89 MW on average in absolute value, at most 17.57 MW. In both runs
branch 448 peaked at 96.23% loading, the interface peaked at 893.56 MW
and essentially all available solar was used.

Nonbattery generation cost fell $593.37, offset by $487.78 in additional
discharge bids. The net **$105.59 reduction (0.00048%)** compares two
audited local solutions for one week with ideal batteries and perfect
foresight. The earlier $333.06 comparison changed three durations on
a different fleet; subtracting the two savings does not isolate the
value of any one unit.

[Reproduction and figures](README.md#revised-fleet-vary-only-75) ·
[Research notebook](LAB_NOTES.md)

## Battery pricing

The revised 866 MW / 2,729 MWh fleet (#75 at one hour) shifted from
carrying energy across days to a regular daily cycle when we replaced
the twelve GridSFM discharge bids with CVXOPF's $0.01/MWh charge on each
direction of battery power. The new fleet reached full charge every day
and was empty at all six interior midnights. With the original bids it
was still 80% full at the end of Wednesday. In both cases each battery
started and finished the week at 50%, with no daily targets or resets.

| July 15–21, 2024 | GridSFM schedule | Throughput schedule |
|---|---:|---:|
| Energy discharged (MWh) | 4,017.65 | 19,995.49 |
| Discharge / fleet capacity (equivalent cycles) | 1.47 | 7.33 |
| Peak net discharge (MW) | 458.46 | 816.78 |
| Peak net charge (MW) | 311.31 | 781.00 |
| Net discharge at Friday's 5 p.m. demand peak (MW) | 145.42 | 510.70 |
| Peak nonbattery generation (MW) | 8,732.20 | 8,649.83 |
| Branch losses (MWh) | 5,643.39 | 5,709.95 |
| IPOPT iterations | 58 | 64 |
| Worker wall (s) | 364.19 | 409.01 |
| Sampled peak worker RSS (GiB) | 8.65 | 8.06 |

Tuesday through Saturday each saw 2,729 MWh discharged and the same
amount charged. Only 21.23 MWh over the week was discharged while an
equal amount was being charged at other batteries. Both schedules used
essentially all available solar. Branch 448 still reached 96.23% loading.
On Sunday the final three hours of charging bring the fleet back to its
prescribed terminal energy; the peak charging rate occurs in the last hour.

**Reading the costs.** Each row below prices the two dispatches on the
same basis. The first three rows separate the common generation-cost
calculation from the two alternative battery charges. Differences use
unrounded amounts.

| Weekly dollars | GridSFM schedule | Throughput schedule | New minus old |
|---|---:|---:|---:|
| Nonbattery generation | 21,969,020.03 | 21,798,659.96 | −170,360.08 |
| Batteries at GridSFM bids | 62,390.14 | 324,773.14 | +262,383.00 |
| Batteries at $0.01/MWh | 80.35 | 399.91 | +319.56 |
| Total at GridSFM bids | 22,031,410.17 | 22,123,433.09 | +92,022.93 |
| Total at $0.01/MWh | 21,969,100.39 | 21,799,059.87 | −170,040.52 |

Repricing the original schedule alone removes $62,309.78 from its cost.
The additional $170,040.52 (0.774%) comes from changing dispatch under
the new prices. At the original bids the extra battery charges more than
offset the reduction in generation cost. With ideal efficiency and equal
endpoints the new fee is equivalent to $0.02 per MWh discharged. This
comparison changes both the price level and the curvature of the bids;
it does not isolate symmetry. These are two audited local AC solutions
for one modeled week, not estimates of actual utility savings.

[Reproduction](README.md#revised-fleet-battery-pricing) ·
[Offline comparison and line plots](weekly_pricing.py)

## Lossy batteries

The daily storage cycle survived conversion and standing losses. **Both
schedules reached full charge each day and empty at all six interior
midnights**, to numerical tolerance. No daily energy targets were imposed.
Across the 121 hourly boundaries from Tuesday 00:00 to Sunday 00:00, the
mean absolute fleet SoC difference was 0.32 percentage points (maximum
1.97). The full-week mean was 2.44 points and the maximum was 34.44.
The ideal solution drew on Monday's initial inventory before sunrise and
then recharged. The lossy solution largely held that inventory until
morning charging. Both had to return to 50% at the end of Sunday.

The two runs use the same 866 MW / 2,729 MWh fleet and $0.01/MWh fee
each way. We modeled lithium-ion storage with 95% charge and discharge
efficiency and 2% self-discharge per 730 hours. These are assumptions at
the converter terminals, not site measurements. See
[DNV, Table 26](https://www.faraday.ac.uk/wp-content/uploads/2021/10/TEA_Report_Faraday_BESS_FINAL.pdf#page=191)
and the [technology evidence and qualifications](LAB_NOTES.md#2026-12-12--week004-lithium-ion-storage-assumptions-before-the-run).

| July 15–21, 2024 | Ideal | Lossy |
|---|---:|---:|
| Electricity drawn for charging (MWh) | 19,995.49 | 19,673.75 |
| Electricity delivered (MWh) | 19,995.49 | 17,750.06 |
| Peak net charge (MW) | 781.00 | 692.67 |
| Peak net discharge (MW) | 816.78 | 800.92 |
| Fleet discharge at Friday's 5 p.m. demand peak (MW) | 510.70 | 470.84 |
| AC branch losses (MWh) | 5,709.95 | 5,706.14 |
| Nonbattery generation ($) | 21,798,659.96 | 21,864,786.80 |
| Battery cycling ($) | 399.91 | 374.24 |
| Total cost ($) | 21,799,059.87 | 21,865,161.04 |
| IPOPT iterations | 64 | 64 |
| Worker wall (s) | 409.01 | 417.73 |
| Sampled peak RSS (GiB) | 8.06 | 7.04 |

The lossy fleet delivered 88.77% of the ideal schedule's discharge. Its
own discharge-to-charge ratio was 90.22%. The 1,923.69 MWh net withdrawal
consisted of 1,917.90 MWh of conversion losses and 5.79 MWh of standing
losses. Nonbattery generation increased by 1,919.88 MWh, with 3.81 MWh
less lost on branches. Solar remained effectively uncurtailed. Maximum
same-device simultaneous charge and discharge was below 0.000001 MW.

The $66,101.18 increase (0.303%) compares two audited local AC solutions.
It includes redispatch as well as the energy needed to cover losses.
The daily pattern here is conditional on this week's known inputs, costs
and endpoints; it does not justify imposing daily resets in other weeks.

[Reproduction and figure](README.md#revised-fleet-lossy-batteries)

## Free cyclic weekly endpoints

Every battery chose to start and finish effectively empty. With only
weekly closure imposed, the fleet still filled every day and was empty
at every local midnight. The fixed-half condition had changed the first
and last days, not the pattern between them. From Tuesday through Saturday
the two fleet power schedules agreed to within 0.000001 MW at every hour.

| July 15–21, 2024 | Fixed 50% | Free cyclic |
|---|---:|---:|
| Fleet energy at each weekly endpoint (MWh) | 1,364.50 | 0.00 |
| Net charge in the final two hours (MWh) | 998.05 | 0.00 |
| Weekly charge (MWh) | 19,673.75 | 20,111.61 |
| Weekly discharge (MWh) | 17,750.06 | 18,145.67 |
| Conversion and standing losses (MWh) | 1,923.69 | 1,965.95 |
| Total cost ($) | 21,865,161.04 | 21,862,430.67 |

Starting empty required 1,435.91 MWh more charging on Monday, raising
Monday's cost by $40,332.57. On Sunday the fleet could deliver another
395.60 MWh and skip the late 998.05 MWh recharge. Sunday's cost fell
by $43,062.94. The net savings were $2,730.37 (0.0125%) despite the
additional conversion losses. Both solutions passed the same AC and
storage checks with their respective boundary conditions. These are local
solutions for a known week; choosing the initial inventory makes sense
for a repeating week but a dispatch starting from observed energy would
need to respect that inventory.

[Reproduction and figure](README.md#revised-fleet-free-cyclic-weekly-endpoints)
