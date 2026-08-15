# Phase 8 Fault Injection

Every point is run at multiple seeds. A point passes only if EVERY seed passes. A breaking point is reported only when the axis is monotone; an axis that never fails reports `None`, which is not the same as safe.

**This sweeps the model, not the architecture.** A breaking point
here is where this repository's assumptions stop meeting a criterion
this repository chose. It is not a hardware tolerance.

## Breaking points

| Axis | Criterion | Breaking point | Monotone |
|---|---|---:|---|
| `jitter_ticks` | every sent packet is executed | 80 | yes |
| `packet_error_rate` | every sent packet is executed | 0.01 | yes |
| `router_queue_depth` | no packet is rejected for queue overflow | 128 | yes |
| `crosstalk_scale` | the Phase 4 schedule remains valid | 3.5 | yes |
| `drift_scale` | calibration reports nominal or recovered | 1.5 | yes |
| `readout_snr_scale` | assignment fidelity stays at or above 0.95 | 0.6 | yes |

### `jitter_ticks`

first value at which any seed violates 'every sent packet is executed'; the last fully passing value is 40.0

| jitter_ticks | execution_rate (mean) | min | max | pass fraction |
|---:|---:|---:|---:|---:|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 1 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 2 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 5 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 10 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 20 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 40 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 80 | 0.9990 | 0.9950 | 1.0000 | 0.80 |
| 160 | 0.9980 | 0.9950 | 1.0000 | 0.60 |

### `packet_error_rate`

first value at which any seed violates 'every sent packet is executed'; the last fully passing value is 0.0

| packet_error_rate | execution_rate (mean) | min | max | pass fraction |
|---:|---:|---:|---:|---:|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 0.01 | 0.9910 | 0.9750 | 1.0000 | 0.20 |
| 0.02 | 0.9850 | 0.9750 | 1.0000 | 0.20 |
| 0.05 | 0.9490 | 0.9300 | 0.9750 | 0.00 |
| 0.1 | 0.8910 | 0.8550 | 0.9150 | 0.00 |
| 0.2 | 0.7890 | 0.7800 | 0.8100 | 0.00 |
| 0.4 | 0.6070 | 0.5950 | 0.6300 | 0.00 |

### `router_queue_depth`

first value at which any seed violates 'no packet is rejected for queue overflow'; the last fully passing value is 168.0

| router_queue_depth | execution_rate (mean) | min | max | pass fraction |
|---:|---:|---:|---:|---:|
| 256 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 192 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 176 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 168 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 128 | 0.8000 | 0.8000 | 0.8000 | 0.00 |
| 64 | 0.4800 | 0.4800 | 0.4800 | 0.00 |
| 16 | 0.1800 | 0.1800 | 0.1800 | 0.00 |
| 1 | 0.0150 | 0.0150 | 0.0150 | 0.00 |

### `crosstalk_scale`

first value at which any seed violates 'the Phase 4 schedule remains valid'; the last fully passing value is 3.0

| crosstalk_scale | blocking_conflicts (mean) | min | max | pass fraction |
|---:|---:|---:|---:|---:|
| 1 | 0.0000 | 0.0000 | 0.0000 | 1.00 |
| 1.5 | 0.0000 | 0.0000 | 0.0000 | 1.00 |
| 2 | 0.0000 | 0.0000 | 0.0000 | 1.00 |
| 3 | 0.0000 | 0.0000 | 0.0000 | 1.00 |
| 3.5 | 1.0000 | 1.0000 | 1.0000 | 0.00 |
| 5 | 1.0000 | 1.0000 | 1.0000 | 0.00 |
| 8 | 1.0000 | 1.0000 | 1.0000 | 0.00 |
| 12 | 1.0000 | 1.0000 | 1.0000 | 0.00 |

### `drift_scale`

first value at which any seed violates 'calibration reports nominal or recovered'; the last fully passing value is 1.0

| drift_scale | calibration_ok (mean) | min | max | pass fraction |
|---:|---:|---:|---:|---:|
| 0 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 0.5 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 1 | 1.0000 | 1.0000 | 1.0000 | 1.00 |
| 1.5 | 0.0000 | 0.0000 | 0.0000 | 0.00 |
| 2 | 0.0000 | 0.0000 | 0.0000 | 0.00 |
| 3 | 0.0000 | 0.0000 | 0.0000 | 0.00 |
| 5 | 0.0000 | 0.0000 | 0.0000 | 0.00 |

### `readout_snr_scale`

first value at which any seed violates 'assignment fidelity stays at or above 0.95'; the last fully passing value is 0.8

| readout_snr_scale | assignment_fidelity (mean) | min | max | pass fraction |
|---:|---:|---:|---:|---:|
| 1 | 0.9887 | 0.9867 | 0.9950 | 1.00 |
| 0.8 | 0.9673 | 0.9592 | 0.9742 | 1.00 |
| 0.6 | 0.9133 | 0.9067 | 0.9258 | 0.00 |
| 0.5 | 0.8737 | 0.8625 | 0.8875 | 0.00 |
| 0.4 | 0.8223 | 0.8175 | 0.8308 | 0.00 |
| 0.3 | 0.7557 | 0.7433 | 0.7758 | 0.00 |
| 0.2 | 0.6737 | 0.6583 | 0.6900 | 0.00 |

## Scenarios

| Scenario | Purpose | Packets | Seeds |
|---|---|---:|---:|
| `A_16q_mvp` | Prove the pipeline runs end to end with no faults injected. This is the control: every axis at its healthy default. | 24 | 5 |
| `B_64q_tile` | A 64-qubit tile under mild link imperfection that a real optical trunk would plausibly show. | 48 | 5 |
| `C_256q_stress` | Scaling stress. Doc 08 asks this scenario to find router bottlenecks rather than pretend everything scales, so the queue is deliberately finite and crosstalk is doubled. | 96 | 5 |
| `D_fault_sweep` | Discover when the architecture fails, one axis at a time, from a healthy control point. | 24 | 5 |
