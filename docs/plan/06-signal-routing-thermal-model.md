# 06 - Signal Routing and Thermal-Budget Model

## Purpose

Build a software model that compares classical coax-heavy control against the proposed optical-plus-cold-router architecture.

This is not a replacement for finite-element thermal simulation or real cryogenic measurement. It is a transparent first-order engineering model.

## Model scope

Track line inventory across stages:

```text
300 K -> 50 K
50 K -> 4 K
4 K -> 100 mK
100 mK -> 10 mK
```

For each line:

- type: coax, twisted pair, superconducting flex, optical fiber, power rail,
- count,
- temperature span,
- thermal anchor points,
- signal role,
- bandwidth,
- noise risk,
- crosstalk group.

## Baseline design

Baseline assumptions should be explicit and editable:

- one room-temperature microwave drive line per qubit,
- shared readout lines in groups,
- DC/flux lines where needed,
- room-temperature AWG and digitizer infrastructure.

## Proposed design

Proposed assumptions:

- WDM optical fibers from 300 K to 4 K,
- small number of DC power/sync lines,
- 4 K local waveform generation,
- superconducting/flex microwave links from 4 K to mK,
- shared readout feedlines,
- local readout classification and compressed uplink.

## Metrics

| Metric | Meaning |
|---|---|
| `rt_penetrations` | Number of room-temperature feedthroughs |
| `mK_lines` | Number of lines reaching base stage |
| `line_reduction_factor` | Baseline divided by proposed |
| `thermal_proxy_score` | Weighted line-count heat proxy |
| `routing_congestion_score` | Cable and feedthrough congestion proxy |
| `emi_surface_score` | Electrical line exposure proxy |
| `crosstalk_group_score` | Shared-line conflict estimate |
| `debug_access_score` | How much observability remains |

## Example 64-qubit line-count model

| Design | Room-temperature penetrations |
|---|---:|
| Baseline: 64 drive coaxes + 8 readout coaxes | 72 |
| Proposed: 2 optical fibers + 4 DC/sync lines | 6 |
| Reduction factor | 12x |

This is only an illustrative line-count calculation. Real systems include bias, flux, pump, and diagnostic lines. The simulator must make all assumptions visible.

> **Superseded in part by Phase 3b** (`coldlink-q/src/coldlinkq/budget.py`).
> The "2 optical fibers" above is a constant while the baseline scales linearly
> with qubit count, so the reduction factor is the assumption restated as
> arithmetic. Sizing the trunk from the measured OPQCP packet rate gives 4
> fibers at 256 qubits and 28 at 1024, dropping the 1024-qubit reduction from
> `192x` to `36x`. Still a large win, but sublinear - and the reduction is not
> the binding constraint anyway. See the next section.

## Missing term: the router's own dissipation

The metrics table above counts passive cable conduction only. For the proposed
architecture that is not the dominant heat term - the 4 K router's active
dissipation is, and it is absent from `thermal_proxy_score` entirely.

Phase 3b adds it (`evaluate_power_budget`). Under realistic per-block
assumptions with a standard 1.5 W 4 K stage the router exceeds its share of the
cooling budget at **17 qubits**; with literature-anchored optimistic figures,
**260**; stacking every favourable assumption plus the largest published 4 K
cooling capacity (3.6 W, ProteoxLX), **1959**. Cooling is the binding constraint
in every case - the optical feedthrough count never becomes the limit once the
cryostat figure is one a vendor actually sells - and at scale the dominant power
term is SerDes data movement rather than waveform synthesis.

Any thermal claim made from `thermal_proxy_score` alone is therefore not a
thermal claim. Use `compare_architectures(n, derive_fibers=True)`, which carries
the active-power verdict alongside the passive proxy.

## Noise firewall model

The proposed design wins only if the 4 K electronics do not leak noise into the 10 mK qubits.

Model the firewall as staged attenuation/isolation/filtering:

```text
4 K source noise
  -> cold attenuator/filter stage
  -> isolator/circulator where applicable
  -> package filter
  -> qubit/resonator input
```

The first version can use a symbolic attenuation budget and a pass/fail threshold.

## Crosstalk and routing conflicts

Represent shared lines as resources. A conflict occurs when:

- two operations require the same exclusive line at the same time,
- two frequencies are too close under the configured guard band,
- simultaneous pulses exceed crosstalk threshold,
- readout tones collide in the same resonator band.

## Deliverables

- line inventory schema,
- baseline/proposed architecture configs,
- thermal proxy calculator,
- routing congestion report,
- conflict checker,
- charts/tables for dashboard.

## Acceptance

Phase 6 is complete when the model can produce a reproducible comparison for 16, 64, and 256 qubit tiles and explicitly lists all assumptions used in the result.
