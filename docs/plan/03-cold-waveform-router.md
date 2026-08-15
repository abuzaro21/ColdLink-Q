# 03 - 4 K Cold Waveform Router Model

## Purpose

Model the 4 K device that converts optical digital commands into local qubit control actions.

This is the heart of the architecture.

## Router responsibilities

The router must:

1. receive OPQCP packets,
2. verify packet integrity and timing,
3. load and cache gate macros,
4. generate local control waveforms,
5. manage shared control resources,
6. prevent unsafe overlaps,
7. collect readout data,
8. send compressed results back optically.

## Functional blocks

| Block | Function |
|---|---|
| Optical RX/TX | Digital link to room temperature |
| Clock recovery | Locks local tick timeline to global reference |
| Macro cache | Stores calibrated pulse recipes |
| Scheduler | Issues operations at exact ticks |
| NCO bank | Generates digitally controlled phase/frequency references |
| DAC/mixer bank | Produces analog microwave/baseband waveforms |
| SFQ assist path | Optional precise timing pulses for selected operations |
| Sparse crossbar | Connects waveform resources to channel groups |
| Safety monitor | Blocks invalid amplitude/frequency/timing combinations |
| Calibration engine | Applies amplitude/phase/crosstalk correction matrix |
| Readout DSP | Demodulates and classifies returned signals |

## Control-resource model

The simulator should avoid pretending there is one perfect DAC per qubit. Instead, model limited shared resources:

```text
N qubits
G channel groups
K waveform generators
R readout lanes
C crossbar connections
```

A schedule is valid only if:

- a waveform generator is available,
- the chosen line supports the required frequency band,
- no forbidden simultaneous operation exists,
- crosstalk score is below threshold,
- the operation arrives before its execute tick.

## Gate macro format

A gate macro should contain:

- macro ID,
- target qubit or pair,
- pulse envelope type,
- duration,
- carrier frequency,
- amplitude,
- phase,
- DRAG or correction parameters if used,
- allowed channel groups,
- calibration version,
- safety limits.

Example:

```json
{
  "macro_id": "X90_Q17_v4",
  "targets": ["Q17"],
  "duration_ns": 32,
  "carrier_hz": 5123400000,
  "amplitude": 0.37,
  "phase_deg": 90,
  "correction_profile": "tileA_cal_2026_08",
  "max_amplitude": 0.50,
  "allowed_groups": ["drive_group_2"]
}
```

## Crosstalk model

Represent crosstalk as a matrix:

```text
C[i][j] = influence of driving qubit i on qubit j
```

The scheduler can then estimate whether simultaneous gates are safe.

The first implementation can use a simple rule:

```text
conflict_score = sum(abs(amplitude_i) * C[i][j]) for active neighbors
```

Later versions can add frequency detuning, line impedance, package modes, and measured calibration data.

## Why SFQ remains optional

SFQ/RQL may be excellent for timing-critical digital control, but full analog microwave waveform generation is still difficult. The router model should support two modes:

1. `cryo_cmos`: NCO/DAC/mixer-based waveform synthesis.
2. `sfq_assist`: SFQ pulse trains for selected gates or timing references.

This allows research without locking into one hardware assumption.

## Deliverables

- router configuration schema,
- macro cache simulator,
- resource scheduler,
- safety monitor,
- crosstalk-aware conflict checker,
- baseline resource-utilization report.

## Acceptance

Phase 3 is complete when the simulator can run a 16-qubit circuit and report:

- which macros executed,
- which resource each macro used,
- which conflicts were avoided,
- which commands were rejected and why,
- p95 scheduler delay,
- waveform-resource utilization.
