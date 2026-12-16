# Milestone 26 — Free cyclic boundaries for ideal and lossy batteries

**Status:** Implemented in `397bf4dba`. See the [modeling guide](../docs/modeling.md#starting-and-ending-energy) for examples.

## 1. When should the model choose the starting energy?

For a representative day or week, we often know that the batteries should
finish where they started, but have no reason to specify how full they are at
midnight. Let each battery choose its own starting energy and restore that
energy at the end of the horizon. This makes a schedule repeatable without
borrowing inventory from the next period.

In the Arizona AC comparison for July 15–21, 2024, fixing both endpoints at
50% led to 998 MWh of net charging in the final two hours. With free cyclic
boundaries, all 12 batteries chose to start and finish effectively empty.
The late charge disappeared, while the fleet power schedules agreed to
within a watt throughout Tuesday–Saturday. The weekly cost difference was
only 0.0125%. These are two audited local solutions from an experiment-specific
builder. The result motivates a public option; it supplies neither a default
starting level nor a required daily cycle.

Choose a horizon that covers whole cycles of the operation being modeled.
A week may capture daily cycling while cutting off a longer weather-driven
storage cycle. Where the starting inventory is measured, keep it fixed.
Repeated operation also assumes that any other intertemporal conditions
are compatible across the boundary.

## 2. Public interface

Use the existing fields on both device classes. Keep `initial_soc` a required
argument, widening its type to `float | None` without moving it or changing
any defaults. One example of each:

```python
ideal = StorageUnitIdeal(
    bus=1, apparent_power_rating=10, capacity=40,
    initial_soc=None, terminal_constraint="cyclic",
)
lossy = StorageUnitLossy(
    bus=2, apparent_power_rating=10, capacity=40,
    initial_soc=None, terminal_constraint="cyclic",
    charge_efficiency=0.95, discharge_efficiency=0.95,
    self_discharge_per_month=0.02,
)
```

| Starting energy | Terminal policy | Meaning |
| --- | --- | --- |
| Numeric | None | Known start, free finish (unchanged). |
| Numeric | Equality, shortfall or soft target | Existing [M12](milestone-12-storage-terminal-soc.md) behavior. For a known return level, set the equality target to the starting energy. |
| `None` | `"cyclic"` | Free start, same finish, no numeric target or penalty. |

Require `None` and `"cyclic"` together. Reject a missing initial value
under any other policy, a numeric start with `"cyclic"`, and any cyclic unit
with a non-`None` `terminal_soc`, `terminal_cost` or `terminal_weight`.
Validate in the shared storage validator before expression construction. Name
the device and the conflicting fields in the error. Keep all other validations,
including the strictly positive throughput price for lossy units.

This is a per-device choice. Allow mixed policies within either fleet and
both families together, even at the same bus. Use the existing `storage=`
and `lossy_storage=` arguments of both public builders, across `singlenode_dc`, `lossy_dc`,
`socp` and `ac`. No network option, new solve mode or solver change.

## 3. Equations

For one battery, $e_t$ is energy in MWh at boundary $t=0,\ldots,T$,
$E$ is capacity, and $\Delta$ is the interval duration in hours. Positive
real power $b_t$ denotes injection into the grid. For $t=0,\ldots,T-1$
the [ideal model](milestone-5-storage.md) uses

$$
e_{t+1}=e_t-\Delta b_t.
$$

The [lossy model](milestone-18-lossy-storage.md#111-device-and-energy-dynamics)
uses nonnegative charging and discharging powers $c_t,d_t$ in MW, with
$b_t=d_t-c_t$. For monthly self-discharge fraction $\ell$, let
$r=(1-\ell)^{\Delta/730}$. Then

$$
e_{t+1}=r e_t+\Delta(\eta_c c_t-d_t/\eta_d).
$$

Keep these transitions and $0\le e_t\le E$ at every boundary. Replace
the prescribed initial and final values by one affine equality per cyclic
device:

$$
e_T=e_0.
$$

Closure applies once over the entire horizon, never to a fleet sum or to
each day separately. It adds no objective term. Retain the existing
time-integrated cycling costs, net power limits, reactive capabilities and
lossy split-operation diagnostic. The device equations remain DCP; only
full AC network physics needs DNLP.

For the ideal battery, closure implies zero net energy delivered over the
horizon. For the lossy battery, summing the transitions instead gives

$$
\Delta\sum_{t=0}^{T-1}(c_t-d_t)
=\Delta\sum_{t=0}^{T-1}\big((1-\eta_c)c_t+(1/\eta_d-1)d_t\big)
 +(1-r)\sum_{t=0}^{T-1}e_t.
$$

The grid supplies conversion and standing losses. Use this identity as an
independent check, not an extra constraint. For $T=1$, ideal real power
must vanish, but a lossy battery may charge to replace standing losses.
Even a unique dispatch need not identify a unique starting energy.

## 4. Implementation sequence

### A. Express the boundary once in the storage layer

Share policy validation and boundary selection in `src/cvxopf/storage.py`.
Reuse them in `storage_lossy.py`; each module still owns its transition.
Use the existing horizon hooks in `_component_adapters.py`. Do not construct
extra variables in adapters, change formulation builders or discard
constraints by their position in a returned list.

- **Vectorized:** the state leaf already has shape `(n, T+1)`. Pin column
  zero on fixed rows only. Equate columns zero and T on cyclic rows only.
  Keep the recurrence over all T intervals and skip empty selections.
- **Stepwise and single-step:** the model stores only post-interval states.
  For a cyclic row use the final state itself as the predecessor in the
  first transition. For fixed rows use the prescribed number. Thereafter
  use the previous post-interval state as usual. This substitution works
  at T=1 and needs neither a new leaf nor a tautological terminal equality.
- In both layouts the bounded final state bounds the cyclic start. Preserve
  the existing boxes, including any native boundary bounds. Keep ordinary
  hard and soft policies on their own rows. Preserve the all-fixed graph
  construction, ordering, numerical preparation and result schema.

### B. Distinguish requested from solved energy

Keep `build.data["storage_initial_soc"]` and `build.data["ls_initial_soc"]`
as numeric **inputs**. Mark cyclic entries with NaN, as for absent numeric
terminal targets; use the family's terminal-constraint array to identify
cyclic rows. Select fixed entries before building expressions. Never pass
a sentinel to CVXPY, an initializer or a loss calculation.

In `results.py`, keep `soc` and `ls_soc` as post-interval values. For a
family containing cyclic units, add `storage_initial_soc` or `ls_initial_soc`
to the **result**, a length-n MWh vector in that family's device order,
or `None` without a usable primal. Return the prescribed starts for fixed
rows and the solved starts for cyclic rows. Read the actual first column
before vectorized projection; use the aliased final value only where the
model made that substitution. Do not round, clip or manufacture closure.
Keep target deviations conditional on numeric targets, with NaN for cyclic
rows in a mixed target vector. Use the resolved start for the first
`ls_self_discharge` entry. Keep the existing split exception and its results.

### C. Carry the start through audits and initialization

- In `socp_diagnostics.py`, validate the supplied initial vector's shape,
  device alignment, finiteness, bounds and agreement with any fixed entries.
  Reconstruct every transition independently from the physical inputs and
  compare the last state with the reported start on cyclic rows. Include
  the initial vectors in the recovered candidate's device fields. Retain
  rejection of donors flagged for simultaneous operation at extraction.
- In `_socp_initialization.py`, seed cyclic rows of a vectorized AC build
  with the donor's solved starts. Keep prescribed starts on fixed rows.
  Validate all channels before assignment. The shared `_complete_start`
  in `_hierarchical_solver.py` also serves standalone prepared AC via
  `_ac_preparation.py`: overwrite only fixed rows, preserving finite cyclic
  guesses, including any supplied donor values. Cover both ordinary and
  supported [prepared](lossy-storage-numerical-preparation.md) paths.
- A rollout starts from known inventory. Reject free cyclic units when
  constructing `HierarchicalInputs` and repeat the check on the execution
  snapshot because the contained batteries remain mutable. Before calling
  `float(unit.initial_soc)` or building a plan, require a finite numeric
  start and a noncyclic policy. Raise a `ValueError` naming the device and
  explaining that the controller requires a known starting energy.
  Preserve the controller's restriction on lossy storage. Fleet-sum signposts
  belong to [M25](milestone-25-hierarchy-model-pairs-and-aggregate-signposts.md).

## 5. Verification and acceptance

Start with small deterministic tests that need no Arizona data. Use the
existing storage, temporal assembly, SOCP diagnostics and initialization,
numerical preparation and hierarchy suites. Keep the full matrix of
formulations and layouts for construction checks; reserve solves for
cases that settle a specific question.

1. **Construction and validation.** Exercise both families separately and
   together in single-step, stepwise and vectorized builds, including
   single-period multistep builds. Mix cyclic, fixed, hard and soft rows,
   reorder colocated devices by ID, and reject every conflicting field.
   Check individual device constraints and costs for DCP, the three convex
   problems for DCP and AC for DNLP. Check unchanged fixed-only builds and
   absent families. No nonfinite constants or starts. Test both rejection
   of a cyclic unit at `HierarchicalInputs` construction and rejection at
   execution after changing a contained battery from fixed to cyclic.
   Both must give the device-specific error before any solve.
2. **Boundary arithmetic.** Assign non-half schedules with different initial
   energies, including 0 and capacity. Check all T transitions, initial
   bounds, per-device closure and the summed loss identity at non-unit
   `delta`. Include unequal efficiencies, positive leakage, the lossless
   limit and a one-step charging example that exactly replenishes leakage.
   Reject opposite endpoint errors that cancel at fleet level. For each
   battery model, assign a vectorized cyclic trajectory with distinct,
   in-bounds first and last columns that satisfies every transition.
   Verify that extraction reports both values unchanged and that the
   independent SOCP audit flags the cyclic mismatch, not a transition
   error. Also test missing or corrupted initial results, first-interval
   losses, split rejection, donor transfer and prepared starts.
3. **Hand-checkable economic example.** Use two one-hour intervals on a
   single bus with demands (4, 0) MW, one generator with range [0, 4] MW
   and cost rate $g^2$, and a 1 MW / 1 MWh ideal battery with cycling
   price 0.01 per MWh. Free cyclic dispatch discharges 1 MW then charges
   1 MW: energy (1, 0, 1) MWh, generation (3, 1) MW, cost 10.02. Fixing
   both ends at 0.5 MWh gives cost 12.51. Reverse the two hours: the
   cyclic cost stays 10.02 but the chosen start becomes zero. These cases
   catch both a hidden half-full pin and an accidental free finish.
4. **Rotation and inclusion.** For both families, rotate all time-indexed
   inputs and a feasible schedule together, wrapping the T distinct
   boundary states and appending the rotated start. Verify feasibility
   and cost, including standing losses across the seam. Compare optimal
   values on a small convex example with no other anchored conditions.
   Any schedule fixed to equal endpoints must also pass unchanged in the
   free cyclic model. A cyclic solution pinned at its own start and finish
   must replay at the same cost. Check objective and residuals within the
   existing tolerances, not equality of nonunique optimizer outputs.
5. **Integration.** Use small matched `build.solve()` cases to compare
   stepwise with vectorized results and exercise SOCP-to-AC initialization.
   Check bounds, recurrence, closure, split and cost in engineering units.
   A local AC solve need not return the same objective after rotation.
   Run the project suite with both dev and notebook extras before release.

Document both modes in `docs/modeling.md`, public docstrings and the project
guide, including how to prepend the starting state to extracted trajectories.
Cross-reference the new boundary option from M12 and M18 §11 when implemented.
No Arizona rerun, historical archive migration, change of defaults, or
controller extension is required for acceptance.

## 6. Qualification results

The [cyclic storage tests](../tests/test_storage_cyclic.py) reproduce the two-hour costs above: 10.02 with a free cyclic start and 12.51 with both ends fixed at half capacity. For both battery models, rotating demand and the battery schedule together preserved feasibility and cost, including self-discharge across the new boundary. Fixing both endpoints to the starting energy chosen by the cyclic model reproduced its optimal cost on the single-bus example.

On a two-bus AC case with both battery types, stepwise and vectorized builds and a prepared build initialized from SOCP agreed on cost within the test tolerance. The tests reconstruct power balance, battery dynamics and operating cost in physical units and check that both SOCP starting energies reach the AC solver. The [controller tests](../tests/test_hierarchical_solver.py) verify that a rollout still requires known starting energies.
