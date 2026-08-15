# 04 - Readout DSP, Classification, and Calibration Loop

## Purpose

Model the readout path and define where AI/DSP helps realistically.

AI does not magically protect a quantum state from measurement noise. The useful role is engineering control:

- classify readout faster,
- detect drift,
- update pulse parameters,
- compensate crosstalk,
- reduce raw data sent to room temperature.

## Readout chain model

```text
qubit state
  -> readout resonator response
  -> shared feedline
  -> JPA/TWPA or idealized amplifier model
  -> 4 K ADC model
  -> digital downconversion
  -> IQ integration window
  -> classifier
  -> bit + confidence + telemetry
```

## First simulator model

Use two IQ Gaussian clouds per qubit:

- state 0: center `(I0, Q0)`, covariance `S0`,
- state 1: center `(I1, Q1)`, covariance `S1`.

Add configurable effects:

- amplifier noise,
- integration time,
- frequency crowding,
- crosstalk shift,
- drift over time,
- ADC quantization,
- packet delay in result uplink.

## Classifiers

Implement in increasing complexity:

1. fixed threshold,
2. linear discriminant,
3. logistic regression or small MLP,
4. sequence-aware classifier for repeated syndrome rounds.

The first version should not require heavy dependencies. Use simple numerical code first.

## Calibration loop

The calibration engine updates:

- drive amplitude,
- phase,
- frequency,
- readout threshold,
- crosstalk matrix,
- per-line delay compensation.

Inputs:

- recent readout confidence,
- calibration shots,
- temperature telemetry,
- phase-lock telemetry,
- observed crosstalk errors.

Outputs:

- OPQCP `SET_PARAM` packets,
- updated macro versions,
- warnings when drift exceeds safe limits.

## AI safety boundary

AI may suggest parameter corrections, but the router safety monitor must enforce hard bounds.

Rules:

- AI cannot exceed maximum amplitude.
- AI cannot shift frequency outside allowed band.
- AI cannot disable synchronization checks.
- AI changes must be logged and reversible.
- AI output must be reproducible under fixed seed/config.

## Compression strategy

Raw readout traces are huge. Normal operation should send:

```json
{
  "shot": 104221,
  "tile": "A",
  "results": {"Q0": 0, "Q1": 1},
  "confidence": {"Q0": 0.991, "Q1": 0.972},
  "syndrome": "010110",
  "flags": []
}
```

Debug mode can send raw IQ windows for selected qubits only.

## Deliverables

- IQ readout simulator,
- classifier interface,
- drift generator,
- calibration update loop,
- confidence and telemetry reporting,
- raw-vs-compressed data comparison.

## Acceptance

Phase 4 is complete when benchmarks show:

- readout classification accuracy under configurable SNR,
- compression ratio for readout uplink,
- calibration loop response to artificial drift,
- safety rejection of out-of-bound AI corrections.
