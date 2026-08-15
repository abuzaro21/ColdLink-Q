# Phase 5 Readout Discrimination and Calibration Loop

Every number below is produced by this run. Read the claim boundary at the
end first: this is a statistical model of IQ discrimination and nothing else.

## Baseline discrimination

- shots: 8000 (balanced, 4000 ground / 4000 excited)
- assignment fidelity: 0.9900 (analytic recompute 0.9904)
- accuracy: 0.9900
- error rate given ground: 0.0077
- error rate given excited: 0.0123
- SNR (separation / sigma): 4.682
- mean confidence: 0.9612 (minus accuracy: -0.0288)
- clipped fraction: 0.003125
- same geometry with the quantizer off (`adc_bits = 0`): 0.9901

Confusion matrix, rows = prepared state, columns = assigned state:

| prepared | assigned 0 | assigned 1 | row total |
|---|---:|---:|---:|
| 0 | 3969 | 31 | 4000 |
| 1 | 49 | 3951 | 4000 |

The analytic column is an independent recompute (`math.erfc`, no sampling) of
the same midpoint rule the classifier applies, so a disagreement between the two
columns is a bug in one of them rather than a modelling choice.

## Negative control: overlapping clouds

This configuration is deliberately bad. A model that cannot report a bad readout
as bad cannot report a good one as good.

- separation 0.3 a.u. against sigma 0.8139 a.u. (SNR 0.369)
- assignment fidelity: **0.5739** (analytic 0.5731)
- mean confidence: 0.7798, i.e. the confidence proxy is 0.2059 above the accuracy it claims to describe

## Fidelity versus cloud separation

| separation (a.u.) | sigma | SNR | analytic fidelity | measured fidelity | mean confidence |
|---:|---:|---:|---:|---:|---:|
| 0.25 | 0.4272 | 0.585 | 0.6151 | 0.6058 | 0.7853 |
| 0.50 | 0.4272 | 1.170 | 0.7208 | 0.7123 | 0.8012 |
| 1.00 | 0.4272 | 2.341 | 0.8791 | 0.8725 | 0.8574 |
| 1.50 | 0.4272 | 3.511 | 0.9604 | 0.9613 | 0.9163 |
| 2.00 | 0.4272 | 4.682 | 0.9904 | 0.9935 | 0.9606 |
| 3.00 | 0.4272 | 7.022 | 0.9998 | 1.0000 | 0.9944 |

## Calibration loop

`nominal` means nothing was wrong. `inconclusive` means the loop could not tell
whether it helped - it is NOT a success, and it is reported separately for that
reason. `failed` means it could not recover, or was refused permission to try.

| scenario | status | baseline | degraded | after | rounds | applied | rejected |
|---|---|---:|---:|---:|---:|---:|---:|
| no_drift | **nominal** | 0.9925 | 0.9850 | n/a | 0 | 0 | 0 |
| recoverable_drift | **recovered** | 0.9875 | 0.8500 | 0.9900 | 1 | 1 | 0 |
| unrecoverable_width_growth | **failed** | 0.9950 | 0.7175 | 0.7675 | 3 | 3 | 0 |
| oversize_drift_refused_at_default_bound | **failed** | 0.9900 | 0.7100 | n/a | 1 | 0 | 1 |
| safety_bound_refuses_correction | **failed** | 0.9900 | 0.8800 | n/a | 1 | 0 | 1 |
| too_few_calibration_shots | **inconclusive** | 0.9875 | 0.8650 | n/a | 1 | 0 | 0 |

- `no_drift`: fidelity 0.9850 at or above floor 0.9700; no correction attempted
- `recoverable_drift`: fidelity 0.8500 -> 0.9900 after 1 applied update(s), improvement above the 0.0343 measurement resolution
- `unrecoverable_width_growth`: fidelity 0.7675 after 3 applied update(s) is still below the recovery target 0.9500; recentring cannot restore lost separation-to-noise
- `oversize_drift_refused_at_default_bound`: round 1: proposed centroid move 1.7742 a.u. exceeds safety bound 1.5000 a.u.; update refused - the loop refused the correction rather than applying a partial one
  - safety: round 1: proposed centroid move 1.7742 a.u. exceeds safety bound 1.5000 a.u.; update refused
- `safety_bound_refuses_correction`: round 1: proposed centroid move 1.4607 a.u. exceeds safety bound 0.0500 a.u.; update refused - the loop refused the correction rather than applying a partial one
  - safety: round 1: proposed centroid move 1.4607 a.u. exceeds safety bound 0.0500 a.u.; update refused
- `too_few_calibration_shots`: round 1: 1 calibration shot(s) could not support a centroid estimate (a prepared state had fewer than 2 shots)

Applied corrections are emitted as real OPQCP `SET_PARAM` packets, so their wire
cost is measured by this repository's own encoder rather than assumed: 4 packets / 392 bytes in the recoverable scenario.

## Frequency-multiplexed crowding

N tones share one feedline. `shared power` applies the fixed-total-power premise
(separation falls as 1/sqrt(N)); `crowding only` switches that premise off and
leaves the spectral-overlap penalty alone.

| qubits | tone spacing (MHz) | max crowding | mean fidelity, shared power | worst | mean fidelity, crowding only |
|---:|---:|---:|---:|---:|---:|
| 1 | 400.00 | 0.0000 | 0.9875 | 0.9875 | 0.9875 |
| 2 | 400.00 | 0.0000 | 0.9537 | 0.9475 | 0.9900 |
| 4 | 133.33 | 0.0005 | 0.8900 | 0.8750 | 0.9931 |
| 8 | 57.14 | 0.0034 | 0.7934 | 0.7475 | 0.9928 |
| 16 | 26.67 | 0.0170 | 0.7177 | 0.6725 | 0.9906 |
| 32 | 12.90 | 0.0748 | 0.6569 | 0.6100 | 0.9891 |
| 64 | 6.35 | 0.3007 | 0.5994 | 0.5475 | 0.9806 |

Compare the last two columns before quoting anything from this table. Where they
differ only slightly, the N dependence is coming from the fixed-total-power
premise - an assumption - and not from the crowding model.

## Uplink compression

- raw IQ window: 800 samples, 16000 bits/shot
- classified result: 4 bits/shot (1 state bit + 3 confidence bits)
- ratio: 4000.0x
- debug mode, 10 percent of shots shipping raw IQ: 10.0x

Payload only. Packet framing, CRC and HMAC are counted in `budget.py` and are
deliberately not counted again here, so this ratio is an UPPER BOUND on the real
uplink saving.

## Claim boundary

Statistical model of IQ discrimination, NOT a simulation of quantum measurement. No qubit state, no resonator, no amplifier chain, no decoherence and no measurement back-action appear anywhere in this module. Every cloud-geometry, noise, drift and crowding constant is an assumption in arbitrary units; only the ratio separation/sigma carries meaning, and no fidelity here predicts hardware performance.

Specifically:

- The two clouds are an ASSUMED geometry in arbitrary units. Absolute fidelities
  here describe that geometry, not any hardware.
- `assignment_fidelity` is `1 - (P(1|0) + P(0|1))/2` over simulated draws. It is a
  property of a model, and it is reported as `null` rather than as a number
  whenever a prepared state was not exercised.
- Confidence is a PROXY: a logistic function of the distance from the decision
  threshold. It is monotone in margin and is not a calibrated posterior; the
  `mean confidence minus accuracy` column above is how far off it is.
- `prepared_state_error_rate` is a statistical label flip that creates an
  irreducible error floor. It is NOT a T1, decoherence or measurement-induced
  transition model, and must not be read as one.
- The crowding model is a screening heuristic with the same Lorentzian shape used
  by `waveform.py`. It ignores the resonator response, amplifier intermodulation
  and every frequency-dependent property of the feedline.
- The calibration loop re-estimates centroids from LABELLED shots. It cannot fix a
  loss of separation-to-noise, and it reports `failed` when asked to, which is the
  only reason its `recovered` verdicts mean anything.