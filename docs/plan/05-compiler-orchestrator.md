# 05 - Compiler and Orchestration Layer

## Purpose

Convert high-level quantum operations into OPQCP packet schedules that the 4 K router can execute deterministically.

This is software we can build fully without cryogenic hardware.

## Input levels

The compiler should accept increasingly rich input:

1. simple gate list,
2. OpenQASM-like circuit text,
3. scheduled circuit JSON,
4. error-correction cycle description,
5. calibration experiment recipe.

## Output

The compiler outputs:

- macro definitions,
- macro load packets,
- run packets with absolute ticks,
- measurement packets,
- expected result schema,
- resource usage report,
- timing-risk report.

## Scheduling constraints

The compiler must know:

- qubit frequencies,
- channel groups,
- available waveform generators,
- readout lanes,
- crosstalk matrix,
- gate durations,
- cooldown/reset constraints,
- measurement conflicts,
- packet link latency distribution.

## Multi-agent orchestration concept

Use specialized software agents or modules, not vague AI magic:

| Agent/module | Responsibility |
|---|---|
| Scheduler | Places gates on the timeline |
| Resource allocator | Assigns waveform generators and lines |
| Noise critic | Scores crosstalk and frequency crowding |
| Protocol packer | Converts schedule to OPQCP packets |
| Verifier | Checks deadlines, conflicts, safety limits |
| Calibrator | Updates macro parameters after benchmarks |

These agents can be deterministic at first. LLMs are optional for explanation, not core correctness.

## Compiler pipeline

```text
circuit
  -> normalize gates
  -> map logical to physical qubits
  -> insert calibration-aware durations
  -> schedule under resource constraints
  -> allocate waveform resources
  -> emit macros and packets
  -> simulate
  -> repair conflicts
  -> export report
```

## Acceptance tests

The compiler must catch:

- two incompatible gates on the same qubit,
- line overbooking,
- readout during active drive conflict,
- late packet deadlines,
- macro version mismatch,
- frequency collision above threshold.

## Deliverables

- circuit input format,
- scheduler,
- resource allocator,
- protocol emitter,
- verifier,
- example circuits,
- compiler report template.

## Acceptance

Phase 5 is complete when:

- a 16-qubit benchmark circuit compiles to valid OPQCP packets,
- the simulator executes the packets without missed deadlines,
- the compiler rejects intentionally invalid circuits,
- the report explains each scheduling/resource decision.
