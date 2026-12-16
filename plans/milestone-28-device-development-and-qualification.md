# Milestone 28 — Device development and qualification toolkit

**Draft · 2026-12-15.** Planning only. Command names, generated changes and
the example device are proposals, not an approved CLI or public API.

## 1. What should a device author have to write?

A researcher who knows CVXPY should be able to add a convex device without
learning how each network is assembled or deriving a dual problem. The
author supplies the physical model, its units and an independent example
of what it should do. The toolkit handles repetitive integration work and
shows what still needs verification.

[M16+](milestone-16-plus-component-adapters.md) demonstrated that a test
component can enter shared assembly. Today an author still has to get a
collection from the [public builders](../src/cvxopf/problem.py) to the
[registry](../src/cvxopf/_component_adapters.py), bind two temporal
representations and follow the result conventions. Start there. Simplify
repeated patterns in shared code before generating copies of them.

| Author supplies | Toolkit and existing library supply |
|---|---|
| Device parameters, identity, units and physical validation | Typed module skeleton, input alignment and validation hooks |
| Variables, domains, connection and injection signs | Builder-owned variable specifications, incidence and scaling conventions |
| CVXPY operating set, temporal equations, cost rates and boundary terms | Thin bindings to the same mathematics for supported layouts and networks |
| Named outputs and their meaning | Expression publication and extraction scaffolding |
| Small physical examples, expected values and intended capabilities | Reusable qualification checks and a report of gaps |

Keep the closed repository registry. No dynamic discovery, second modeling
language, generated solver code or new requirement for existing components.
The first workflow covers a single-bus continuous device with affine
injections. Decline unsupported templates (e.g., a two-terminal converter)
with guidance to the [manual extension path](../CLAUDE.md#extending-components-and-formulations).

## 2. Proposed contributor workflow

Run from the repository root in the project development environment, as a
[developer tool](../scripts/README.md), not an installed runtime command:

```bash
uv run --extra dev python scripts/device.py new FlexibleLoad
uv run --extra dev python scripts/device.py new FlexibleLoad --apply
# Complete the model and independent examples, then:
uv run --extra dev python scripts/device.py check FlexibleLoad
uv run --extra dev python scripts/device.py check FlexibleLoad --solve
```

### `new` — preview, then apply

Ask for the class and collection names, connection, P/Q channels, variable
and time-series shapes, temporal coupling versus internal state, stage and
terminal costs, outputs and formulation capabilities. Allow the same answers
noninteractively for reproducible tests. Show the proposed diff and list
of author decisions. Default to preview; applying requires explicit consent
to the displayed changes. Never stage, commit, run a solver or register
devices dynamically on import.

- Generate the component and test skeletons. Propose narrow edits to the
  typed adapter and `component_requests()`, both public build entry points,
  formulation input forwarding, exports and new result fields as needed.
  No device mathematics in network builders or extraction. Use the
  [existing hooks](../src/cvxopf/_component_adapter.py), including paired
  vectorized hooks, rather than an alternative registry.
- Mark unfinished physics, missing controls and unreviewed capabilities
  explicitly. An unfinished active model must fail visibly when requested;
  never substitute zero injections, empty constraints or passing test stubs.
  Omission of the new collection must preserve existing behavior.
- Validate the entire change set before writing. Reject invalid identifiers,
  name collisions, existing targets and ambiguous or changed integration
  sites. Leave unrelated edits alone. Repeating the command cannot overwrite
  authored work or insert duplicate registrations. Test failed application
  without leaving a half-registered component.

### `check` — what works, and what remains?

Default to construction and structural checks without an optimizer.
`--solve` adds the small declared numerical cases through `build.solve()`
and public extraction. Report each check by formulation and layout, with
the relevant field, units, expected and observed values or failure reason.
Distinguish passed, failed, unsupported, not run and review required.
Fail the requested suite on a missing or failed required check. A structural
pass alone says nothing about numerical behavior or certification.

1. Check each constraint and minimized cost for DCP and injections for
   affinity, **including AC devices**. Only AC network physics may use DNLP.
   Check every formulation's `ACTIVE`, `NULL` or `UNSUPPORTED` declaration.
   Require a physical reason for `NULL`; unsupported supplied devices must
   be rejected, not dropped.
2. Check single-step against $T=1$, then stepwise against time-last
   vectorized horizons. Include non-unit base MVA and interval duration,
   reordered IDs, colocated devices and an absent collection. Check signed
   P/Q, reactive absence in DC, box faces, temporal equations, boundary
   indexing, once-only integration and terminal accounting. Verify public
   result shapes, units and unavailable-primal behavior.
3. Compare each numerical case with independent physical controls under
   predeclared tolerances. Compare representations of the **same** network;
   different networks need not dispatch identically. Require coordinate
   agreement only for identified quantities. Exercise failed controls too.
4. Report optional features separately. Numerical preparation, SOCP
   diagnostics, initialization, hierarchical use and AC certification do
   not follow from a successful ordinary build. Compare the participating
   components with each feature's declared coverage. An uncovered device
   requires an explicit unsupported or incomplete result from the feature
   itself; a CLI warning cannot cure a false claim of completeness.

**Negative coverage test.** On the generated tree, leave the load out of
the qualified set for [SOCP audit and voltage recovery](../src/cvxopf/socp_diagnostics.py).
Exercise both with the component absent, present with zero consumption
($E=0$), and present with positive required energy. Preserve the original
behavior when absent. In both present cases the ordinary SOCP must still
include the device, but neither diagnostic may claim complete coverage or
AC feasibility. Check identity and participation, not just numerical
residuals: omitting zero load could leave the balance unchanged. A shared
coverage check suffices; no new load-specific diagnostic is required.

## 3. Shared flexible-load fixture

Use one test-only `FlexibleLoad` for this milestone and
[M27c.2](milestone-27-ac-optimality-certificates.md#m27c2--extensibility-gate-a-held-out-flexible-load).
It can shift consumption in time but cannot shed energy. It is additional
demand, not a replacement for existing `Load` or a second count of the
same demand. Use a fixture with that demand excluded from the base case.

For one device let $x\in\mathbf{R}^T$ be consumption in MW, $r$ its
preferred profile and $\bar x$ its upper limits, both in MW. Let
$\delta>0$ be the interval in hours, $E$ the required MWh, $\kappa$ the
fixed MVAr/MW ratio and $a>0$ the cost rate per squared MW. The device
contributes

$$
 0\leq x\leq \bar x,\qquad \delta\mathbf{1}^T x=E,\qquad
 f_t(x_t)=a(x_t-r_t)^2.
$$

The grid injections are $-x_t$ MW and $-\kappa x_t$ MVAr in AC and SOCP;
DC uses only the real channel. Supply $f_t$ as a **rate**; shared assembly
integrates it. The energy equality belongs to the device horizon hook,
once per device, even at $T=1$. No state variable or terminal cost.
Report consumption, delivered energy and integrated discomfort cost.

Use this exact control before network integration: $T=3$, $\delta=1/2$,
$\bar x=4\mathbf{1}$, $E=4$, $r=(0,2,4)$, $a=1$, $\kappa=1/4$.
The energy equality requires $x_0+x_1+x_2=8$. At real and reactive nodal
prices $p,q\in\mathbf{R}^T$ the isolated priced cost in M27's sign
convention is

$$
 \delta\left(a\|x-r\|_2^2+(p+\kappa q)^T x\right).
$$

| Prices | Unique consumption schedule (MW) | Discomfort | Priced total |
|---|---|---:|---:|
| Both zero | $(1,3,4)$ | 1 | 1 |
| $p=(0,3/2,0)$, $q=(0,2,0)$ | $(3/2,5/2,4)$ | $5/4$ | $15/4$ |
| $p=0$, $q=(0,8,0)$ | $(3/2,5/2,4)$ | $5/4$ | $15/4$ |
| $p=(2,0,0)$, $q=0$ | $(1/2,7/2,4)$ | $5/4$ | $7/4$ |
| $p=(0,0,2)$, $q=0$ | $(1,3,4)$ | 1 | 5 |

Check by projecting $r-(p+\kappa q)/(2a)$ onto the box with the required
sum. The last two controls reverse only the price order, keeping the
physical profile fixed. M27c.2 and M28d require their distinct values in
both isolated and combined dual recovery to catch reversed interval
indexing. These are references for the **priced device**, not predictions
of the AC dispatch. For the single-interval comparison use
$E=1$ MWh and the same half-hour duration, fixing consumption at 2 MW.
Separately test an impossible energy request and two colocated loads
whose combined energy is correct but individual deliveries are wrong.

## 4. Delivery and acceptance

The [shared PR sequence](milestone-27-ac-optimality-certificates.md#5-delivery-sequence-and-acceptance-gates)
starts with private certificate foundations (PR 1: M27a → M27b).
All four toolkit stages belong to **PR 2**, with a separate review and
commit for each stage:

**M28a → M27c.1 → M28b → M28c → M27c.2 → M28d**

M28a checks existing devices before M27c.1 freezes the generic certificate
rules. Wait for that freeze before generating wiring or implementing the
example. M28c tests ordinary onboarding, M27c.2 tests automatic certification
independently of the CLI, and M28d tests the two together. PR 3 then adds
native storage (M27d) and gates the first public certificate release.
M27e and M27f follow separately.

1. **M28a — Qualification first.** Reuse the
   [M16+ extension test](../tests/test_component_assembly.py) and
   [vectorized contract](../tests/test_vectorized_component_contract.py).
   Exercise existing components and an intentionally broken adapter before
   writing templates. Prove the report catches a missing interval, wrong sign,
   double scaling and an undeclared formulation.
2. **M28b — Generate the wiring.** Exercise preview, apply, conflicting
   edits, repeat invocation and incomplete author work in disposable test
   trees. Include the corresponding update to the
   [registry-order regression](../tests/test_component_assembly.py),
   preserving the order of existing entries and the explicit HVDC capability
   check. Inspect the resulting Python diff. Keep only ordinary source and
   tests; contributors need no generator to build or run CVXOPF.
3. **M28c — Onboard the example.** Start from `new` in a test tree, add
   only the author-owned pieces and run `check` through the actual public
   entry points on all four networks. Run the negative coverage test,
   check the isolated device against section 3 without certificate machinery
   and audit the network solutions independently. Record what was generated,
   what the author wrote and every manual integration edit. Require no hand
   edits to network builders, generic assembly, extraction or the toolkit.
   Review the final diff for duplicated device mathematics. Run project
   typing, lint and regression checks on the completed example.
4. **M28d — Certificate checks on request.** After M27c.2 passes, expose
   its checks on explicit request. Repeat the full M27c.2 extensibility gate
   on M28c's generated implementation through the public builder, without
   injecting requests or substituting the standalone fixture adapter.
   Toggle only test certificate admission, leaving ordinary registration
   intact. M27 owns canonicalization, dual recovery, physical transfer,
   automatic upper-witness construction, verification and replay. M28
   invokes and reports these checks, including fallbacks and missing
   coverage. Never infer certification from DCP or solver status.

M28c supplies the shared test data, reference checks and authored device
logic. Reuse them in M27c.2 and M28d without copying the mathematics into
the template or verifier. M28a–c require no certificate machinery. M28d
is required to close PR 2, but certificate checks remain opt-in for
contributors. Keep test registration out of the installed package.
Neither milestone admits a public `FlexibleLoad` by default. Public device
semantics, CLI spelling and any expansion beyond the pilot need owner review.
