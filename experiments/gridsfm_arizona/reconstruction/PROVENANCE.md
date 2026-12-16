# What the Arizona network fields represent

The [16:00 model][pm] supplies the candidate network. The [04:00 model][am]
is a cross-check. July 15, 2024 dates the two scenarios; it does not date
the equipment survey or establish July service status. Both files match the
hashes pinned in [inputs.py](../inputs.py) and [snapshots.py](../snapshots.py).
The [release schema][schema] defines units. The [methods paper][paper]
describes the pipeline, not the history of each Arizona row. None of these
sources independently verifies an Arizona equipment rating or control setting.

| Source fields | Evidence and decision for the [extract](network.py) |
|---|---|
| Bus IDs, names, lat/lon, nominal kV; circuit keys, ends, lengths, status | GridSFM [reconstructs topology][topology] from OpenStreetMap, infers missing voltages, clusters sites and [adds bridges and prunes components][pruning]. Preserve source IDs, parallel rows and direction. A mapped bus is a voltage level, not necessarily a distinct substation. The connected graph and in-service flags are model properties, not a completeness or outage check. |
| Series `br_r`, `br_x`; terminal `g_fr/to`, `b_fr/to` | Keep per-unit values on 100 MVA and local kV bases, including charging at **each** end. [Line estimates][lines] use route length and conductor assumptions; [parallel-circuit factors][scaling] change impedance and charging to aid convergence. Do not scale a second time or count charging as bus compensation. |
| `transformer`, winding kV, `tap`, range, `shift` | [Inferred connections][transformers] and [voltage-pair parameters][pairs]. Preserve high-to-low orientation and from-side tap. Taps 0.97–0.99, bounds 0.90–1.10 and zero phase shift (radians) on the 534 transformers are model settings, not evidence of installed controls or switching authority. |
| `rate_a/b/c` | Multiply by 100 for MVA. A is a candidate apparent-power bound at **both** terminals. B and C are 1.10 and 1.25 times A throughout; retain for audit only. The schema labels A long-term but [§3.4.1][lines] describes a 10% short-term uplift. Do not assume a continuous July rating or undo an unverified multiplier. |
| `angmin/max` | Radians, from minus to. [Class defaults][bounds] match Arizona: ±45° at 69 kV, ±30° for other lines, ±60° for transformers. Preserve for review; these are not circuit stability studies. |
| `vmin/max`, bus roles and starts | The [role rule][bounds] explains the 0.95 p.u. floor and ceilings of 1.05 (663 buses) and 1.10 (all 67 type 2/3 buses). Separate the bounds; omit old roles and starts. Choose voltage controls with the new fleet. An angle datum supplies no power. |
| Shunt table `gs`, `bs`, joined by `shunt_bus` | Both raw files report `_warm_start.n_dc_shunts = total_shunts = 667`. These are [DC-derived feasibility adjustments][shunts]. At unit voltage, positive `bs` injects `100 × bs` MVAr. Keep both settings for review; [all change](../morning/LAB_NOTES.md). None qualifies as fixed equipment. This leaves actual compensation unresolved. The [six additional reactors](../shunts.py) belong only to the replay. |
| `interface["1"]` | AZPS–PACW lists eight of twelve cross-area branches. The [solver][interface] bounds their signed sum of from-end active powers at ±2,100 MW. The schema describes `known` as NERC/WECC-based, but the row gives no path ID, directional metering crosswalk or effective date. Keep separate pending verification. This internal grouping does not measure interstate exchange. |

## Checks that matter before adopting limits

- **Voltage mismatch.** Lines 280, 282 and 348 join 69 kV buses but have
  `_230.0_` keys, 825 MVA ratings and per-km impedance and charging matching
  typical 230 kV rows. The other 461 lines at 69 kV have 288.75 MVA.
  Separately, 37 transformers have positive lengths and line-like keys despite
  the schema's zero-length convention. All span more than 10% voltage
  difference, consistent with [line reclassification][transformers]. Keep
  these records intact pending station and circuit crosswalks.
- **Published defaults do not reproduce every number.** For 230 kV overhead
  lines, [Table 10][ratings] gives 600 MVA, [Table 5][scaling] gives two
  unit factors and the stated uplift gives 660 MVA, versus 825 MVA in the
  file. [Merged regions][regional] use additional scaling, so matching a
  route does not establish matching electrical limits.
- **Strict is a solver label.** Arizona's [16:00 L0 result][strict] allows
  the synthetic inputs above. The [reactance cap][cap] would not trigger
  on the released rows (maximum `rate_a × abs(br_x)` = 1.1923, below π/2).
  Separately, 25 lines share the minimum `br_x` of 0.0001 p.u., consistent
  with a floor; its origin is unconfirmed.

[pm]: https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/16h/arizona_model.json
[am]: https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/blob/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/04h/arizona_model.json
[schema]: https://huggingface.co/datasets/microsoft/GridSFM_US_power_grid/raw/2d770f48cb79cd8e5eae662a780edcb3ecec6c14/README.md
[paper]: https://arxiv.org/html/2605.04289v1
[topology]: https://arxiv.org/html/2605.04289v1#S3.SS3
[pruning]: https://arxiv.org/html/2605.04289v1#S3.SS3.SSS12
[transformers]: https://arxiv.org/html/2605.04289v1#S3.SS3.SSS9
[lines]: https://arxiv.org/html/2605.04289v1#S3.SS4.SSS1
[pairs]: https://arxiv.org/html/2605.04289v1#S3.SS4.SSS2
[scaling]: https://arxiv.org/html/2605.04289v1#S3.SS4.SSS3
[bounds]: https://arxiv.org/html/2605.04289v1#S3.SS4.SSS5
[shunts]: https://arxiv.org/html/2605.04289v1#S3.SS6.SSS3
[regional]: https://arxiv.org/html/2605.04289v1#S3.SS6.SSS5
[ratings]: https://arxiv.org/html/2605.04289v1#A1.T10
[strict]: https://arxiv.org/html/2605.04289v1#S4.T7
[interface]: https://github.com/microsoft/GridSFM/blob/f09034d8f3e3274d1759967932e290f79f5c2e60/power_grid/US/topology_solver_pipeline/run_opf_relaxation.jl#L994-L1038
[cap]: https://github.com/microsoft/GridSFM/blob/f09034d8f3e3274d1759967932e290f79f5c2e60/power_grid/US/topology_solver_pipeline/run_opf_relaxation.jl#L488-L506
