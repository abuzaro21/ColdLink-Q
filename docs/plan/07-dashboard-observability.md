# 07 - Dashboard and Observability

## Purpose

Create a dashboard that makes the classical-quantum interface bottleneck visible.

The dashboard is not decoration. It is how researchers, investors, or collaborators understand why the architecture matters.

## Main views

| View | Purpose |
|---|---|
| Architecture map | Shows 300 K, 4 K, and 10 mK stages |
| Packet timeline | Shows OPQCP packets, deadlines, jitter, rejected commands |
| Router resources | Shows NCO/DAC/SFQ/crossbar utilization |
| Qubit tile view | Shows qubits, frequency groups, crosstalk edges |
| Thermal/routing view | Compares cable counts and heat proxy by stage |
| Readout IQ view | Shows simulated IQ clouds and classifier boundaries |
| Benchmark report | Baseline vs proposed metrics |
| Fault injection | Shows effect of jitter, packet loss, drift, crosstalk |

## Visual design principle

The user should understand this sentence within 30 seconds:

> We moved the complexity from thousands of warm analog wires into a cold digital router, while keeping the qubit plane protected by a passive noise firewall.

## Minimum dashboard data API

The simulator should export JSON files that the dashboard can load statically:

```text
runs/<run_id>/
  config.json
  trace.jsonl
  metrics.json
  line_inventory.json
  conflict_report.json
  readout_samples.json
  summary.md
```

The first dashboard can be static: load a run folder and render charts. Real-time streaming can come later.

## UX requirements

- Every chart links back to the exact config assumption.
- No hidden magic numbers.
- Baseline and proposed designs always appear side by side.
- Warnings are explicit: simulated, estimated, measured, or external source.
- Export to Markdown/PDF report.

## Suggested pages

1. Overview
2. Architecture comparison
3. Packet protocol trace
4. Router resource utilization
5. Thermal and line-count budget
6. Crosstalk/routing conflict map
7. Readout classifier results
8. Fault-injection experiments
9. Final benchmark report

## Deliverables

- dashboard wireframes,
- data schema contract,
- static run viewer,
- charts for latency, wire count, conflicts, readout accuracy,
- exportable report page.

## Acceptance

Phase 7 is complete when a non-specialist can open one benchmark run and understand:

- why optical digital trunking helps,
- where the 4 K router sits,
- how many lines are reduced,
- which constraints still remain,
- what is simulation vs assumption.
