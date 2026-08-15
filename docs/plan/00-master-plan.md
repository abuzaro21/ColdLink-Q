# 00 - Master Plan: Optical Packet Trunk + Cryogenic Waveform Router

## Mission

Design a software-verifiable architecture that reduces the classical-to-quantum interface bottleneck in scalable superconducting quantum computers.

The practical target is not to build a dilution refrigerator or cryogenic chip today. The target is to build the engineering layer that can be tested now:

1. a network protocol for warm-to-cold command transport,
2. an event-driven simulator for the full interface,
3. a waveform-router model for a 4 K controller,
4. a readout/DSP/classification pipeline,
5. a compiler that maps circuits into deterministic control packets,
6. a routing and thermal-budget model,
7. a dashboard that makes the bottleneck visible,
8. benchmark reports that prove wire-count and latency advantages under stated assumptions.

## Core architecture

```text
300 K control computer
  -> WDM optical digital packet trunk
  -> 4 K optical receiver and cryo-CMOS/SFQ waveform router
  -> superconducting filtered microwave/control links
  -> 10 mK qubit tile
  -> multiplexed readout feedline + JPA/TWPA
  -> 4 K digitization/classification
  -> optical compressed result uplink
```

## Design principle

Use optics for what optics is good at:

- long-distance high-bandwidth digital transport,
- low EMI coupling,
- low cable bulk,
- high fanout through WDM.

Do not use optics for the dangerous part unless future hardware proves it safe:

- no high-power optical injection into the 10 mK qubit plane,
- no assumption that optical-to-microwave transduction at mK is ready,
- no direct laser-per-qubit control path.

## What we can build now

| Buildable now | Description | Hardware needed |
|---|---|---|
| Protocol spec | Packet format, timing, error handling, synchronization | Normal PC |
| Simulator | Warm controller, optical link, 4 K router, qubit tile, readout chain | Normal PC |
| Routing model | Counts cables, heat proxies, crosstalk conflicts, fanout limits | Normal PC |
| Compiler | Converts quantum circuits or gate lists into packet schedules | Normal PC |
| DSP/readout model | Simulates IQ clouds, noise, classification, confidence | Normal PC |
| Dashboard | Visualizes packets, qubits, latency, heat, conflicts | Normal PC |
| Benchmark suite | Reproducible scenarios and reports | Normal PC |

## Minimum viable demonstrator

A software demo should simulate a 16-qubit tile and compare two interface designs:

1. Baseline: room-temperature AWG/coax-style control.
2. Proposed: optical packet trunk + 4 K waveform router.

Acceptance target:

- at least 10x reduction in room-temperature penetrations under the stated line-count model,
- deterministic packet scheduling with no missed deadlines in simple circuits,
- measurable p50/p95/p99 latency in simulation,
- crosstalk/conflict reports for shared control/readout lines,
- reproducible benchmark JSON and human-readable report.

## Phase map

| Phase | Deliverable |
|---|---|
| Phase 1 | OPQCP protocol specification |
| Phase 2 | Event simulator kernel |
| Phase 3 | Thermal and routing budget model |
| Phase 4 | 4 K waveform router model |
| Phase 5 | Readout DSP and calibration loop |
| Phase 6 | Compiler and orchestration layer |
| Phase 7 | Dashboard and observability |
| Phase 8 | Benchmark suite and reports |
| Phase 9 | Paper draft and open-source package |

## Claim policy

Every future report must separate:

- measured simulator result,
- analytical estimate,
- assumption,
- external prior art,
- unverified hypothesis.

Do not claim novelty without a dedicated prior-art check. The current novelty status is inconclusive: the system combination may be valuable, but the building blocks already exist as research directions.
