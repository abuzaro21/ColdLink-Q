# 02 - Event-Driven Simulator Core

## Purpose

Build a software simulator for the complete interface path:

```text
compiler -> protocol packets -> optical link -> 4 K router -> cold microwave lines -> qubit tile -> readout -> optical uplink
```

This simulator is the first real artifact. It lets us test architecture choices without owning cryogenic hardware.

## Core design

Use a deterministic discrete-event simulation engine.

Every event has:

- timestamp,
- source component,
- destination component,
- event type,
- payload,
- random seed context,
- trace ID.

## Main components

| Component | Role |
|---|---|
| `WarmController` | Produces OPQCP packets from schedules |
| `OpticalLink` | Adds latency, jitter, bit errors, bandwidth constraints |
| `CryoRouter4K` | Queues commands, expands macros, checks safety constraints |
| `WaveformFabric` | Models NCO/DAC/SFQ generation and shared-line conflicts |
| `ColdLineModel` | Adds attenuation, filtering, crosstalk, thermal proxies |
| `QubitTileModel` | Simplified qubit state/error model |
| `ReadoutChain` | Simulates resonator readout, amplification, IQ samples |
| `Classifier` | Produces bit/confidence outputs |
| `TelemetryRecorder` | Saves traces, metrics, and benchmark artifacts |

## Simulation modes

| Mode | Purpose |
|---|---|
| `logical` | Fast protocol and scheduler simulation |
| `signal-lite` | Adds approximate waveform timing, crosstalk, IQ readout |
| `thermal-lite` | Adds line-count and heat-load proxy model |
| `fault-injection` | Adds packet drops, jitter spikes, crosstalk faults, drift |

## Data files

Recommended input files:

```text
configs/
  tile_16.json
  tile_64.json
  baseline_awg.json
  proposed_optical_router.json
circuits/
  rb_single_qubit.json
  ghz_8.json
  surface_code_cycle_17.json
scenarios/
  optical_jitter_sweep.json
  crosstalk_sweep.json
  wire_count_comparison.json
```

## Metrics

The simulator must produce machine-readable metrics:

- line count by temperature stage,
- simulated p50/p95/p99 command latency,
- missed-deadline count,
- packet error count,
- rejected unsafe command count,
- router queue utilization,
- waveform line conflict count,
- crosstalk score,
- readout assignment accuracy in simulation,
- heat-load proxy score,
- baseline-vs-proposed reduction factor.

## Determinism

Every benchmark must be reproducible:

- fixed random seeds,
- exact config snapshot embedded in output,
- versioned simulator model,
- no hidden global state.

## Deliverables

- simulation engine,
- component interface definitions,
- JSON config format,
- trace output format,
- first 16-qubit benchmark.

## Acceptance

Phase 2 is complete when a user can run one command and receive:

1. a trace file,
2. a metrics JSON,
3. a human-readable summary comparing baseline vs proposed architecture.
