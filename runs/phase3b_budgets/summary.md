# Phase 3b Link and 4 K Power Budget

These two models exist to give the architecture a way to FAIL. The Phase 3
routing/thermal proxy pins the proposed design at 2 fibers and counts only
passive cable conduction, so its reduction factor is an assumption restated
as arithmetic. The numbers below can and do return `feasible = false`.

## Scenario: realistic

| Qubits | Fibers | 4 K load (mW) | 4 K allowed (mW) | Feasible | Limiting factor |
|---:|---:|---:|---:|---|---|
| 16 | 1 | 680.2 | 750.0 | yes | - |
| 64 | 2 | 2117.4 | 750.0 | NO | 4K_cooling_budget |
| 256 | 8 | 7869.7 | 750.0 | NO | 4K_cooling_budget |
| 1024 | 28 | 30878.8 | 750.0 | NO | both |
| 4096 | 112 | 122915.3 | 750.0 | NO | both |

**Scaling limit: 17 qubits** (first infeasible at 18, limited by `4K_cooling_budget`).

## Scenario: realistic_batched

| Qubits | Fibers | 4 K load (mW) | 4 K allowed (mW) | Feasible | Limiting factor |
|---:|---:|---:|---:|---|---|
| 16 | 1 | 612.6 | 750.0 | yes | - |
| 64 | 1 | 1845.6 | 750.0 | NO | 4K_cooling_budget |
| 256 | 2 | 6782.2 | 750.0 | NO | 4K_cooling_budget |
| 1024 | 4 | 26528.9 | 750.0 | NO | 4K_cooling_budget |
| 4096 | 15 | 105515.5 | 750.0 | NO | 4K_cooling_budget |

**Scaling limit: 21 qubits** (first infeasible at 22, limited by `4K_cooling_budget`).

## Scenario: optimistic

| Qubits | Fibers | 4 K load (mW) | 4 K allowed (mW) | Feasible | Limiting factor |
|---:|---:|---:|---:|---|---|
| 16 | 1 | 93.2 | 750.0 | yes | - |
| 64 | 2 | 221.5 | 750.0 | yes | - |
| 256 | 8 | 736.0 | 750.0 | yes | - |
| 1024 | 28 | 2794.0 | 750.0 | NO | both |
| 4096 | 112 | 11025.9 | 750.0 | NO | both |

**Scaling limit: 260 qubits** (first infeasible at 261, limited by `4K_cooling_budget`).

## Scenario: optimistic_batched

| Qubits | Fibers | 4 K load (mW) | 4 K allowed (mW) | Feasible | Limiting factor |
|---:|---:|---:|---:|---|---|
| 16 | 1 | 64.8 | 750.0 | yes | - |
| 64 | 1 | 107.1 | 750.0 | yes | - |
| 256 | 2 | 278.6 | 750.0 | yes | - |
| 1024 | 4 | 964.3 | 750.0 | NO | 4K_cooling_budget |
| 4096 | 15 | 3707.1 | 750.0 | NO | 4K_cooling_budget |

**Scaling limit: 783 qubits** (first infeasible at 784, limited by `4K_cooling_budget`).

## Scenario: aggressive_upper_bound

| Qubits | Fibers | 4 K load (mW) | 4 K allowed (mW) | Feasible | Limiting factor |
|---:|---:|---:|---:|---|---|
| 16 | 1 | 64.8 | 1800.0 | yes | - |
| 64 | 1 | 107.1 | 1800.0 | yes | - |
| 256 | 2 | 278.6 | 1800.0 | yes | - |
| 1024 | 4 | 964.3 | 1800.0 | yes | - |
| 4096 | 15 | 3707.1 | 1800.0 | NO | 4K_cooling_budget |

**Scaling limit: 1959 qubits** (first infeasible at 1960, limited by `4K_cooling_budget`).

## RUN_BATCH payoff (256 qubits, optimistic power)

Frame sizes from `protocol.batch_frame_bytes`, i.e. the real binary
op-record layout - not a single-op packet divided by the batch size.

| ops/packet | frame bytes | bytes/op | downlink | vs streaming | fibers | scaling limit |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 73 | 76.0 | 778.24 Gb/s | 9.2x | 8 | 260 |
| 2 | 68 | 34.0 | 348.16 Gb/s | 20.4x | 4 | 450 |
| 4 | 84 | 21.0 | 215.04 Gb/s | 32.8x | 3 | 583 |
| 8 | 116 | 14.5 | 148.48 Gb/s | 47.2x | 2 | 682 |
| 16 | 180 | 11.25 | 115.2 Gb/s | 60.5x | 2 | 745 |
| 32 | 308 | 9.625 | 98.56 Gb/s | 70.4x | 2 | 783 |
| 64 | 564 | 8.812 | 90.24 Gb/s | 76.6x | 1 | 802 |
| 128 | 1076 | 8.406 | 86.08 Gb/s | 80.2x | 1 | 813 |

Batching is not only a link optimization. `serdes_mw` scales with bits
moved and is the dominant 4 K power term once per-qubit synthesis is
cheap, so packing operations raises the scaling limit as well.

## Cache at 4 K or memory at 300 K?

Liu & Huang (arXiv:2606.10114) keep waveform memory at ROOM TEMPERATURE,
arguing that is the lower-power choice. ColdLink-Q caches at 4 K. Both
cannot be right. This is the comparison, under this model's assumptions.

| Qubits | 4 K cache: SRAM / SerDes / total | 300 K memory: SerDes / total | winner | SRAM break-even |
|---:|---|---|---|---:|
| 16 | 3.2 / 4.8 / **64.8 mW** | 63.4 / 120.2 mW | cache_at_4k | 0.9156 mW/KB |
| 64 | 12.8 / 17.1 / **107.1 mW** | 252.1 / 329.3 mW | cache_at_4k | 0.9178 mW/KB |
| 256 | 51.2 / 68.6 / **278.6 mW** | 1008.4 / 1167.2 mW | cache_at_4k | 0.9178 mW/KB |
| 1024 | 204.8 / 274.3 / **964.3 mW** | 4033.6 / 4518.8 mW | cache_at_4k | 0.9178 mW/KB |

Caching at 4 K wins at every size tested, and the margin grows with N.

**The break-even column is the real result, and it now has a measured
bound to sit against.** `sram_mw_per_kb` is assumed at 0.05 mW/KB, but Prathapan et al.
(ESSCIRC 2022, arXiv:2211.02017) measured a 32 KB SRAM inside a 14 nm
FinFET AWG running at 4 K with a digital-block power of 8-16 mW - i.e.
at most **0.5 mW/KB**, and that figure still
includes the state machine, datapath and serializer sharing the same
budget, at a sampling-clock duty cycle a macro cache never reaches.

The break-even is ABOVE that bound at every size tested, so the verdict
does not depend on the assumed value being right - only on it being
below a number real 14 nm silicon already beats. The honest margin is
about 1.84x against the measured upper bound, not the ~18x it looks like
against the assumption.

This compares two PLACEMENT STRATEGIES under ColdLink-Q's protocol and
assumptions. It does not evaluate Liu & Huang's actual chip.

## Sensitivity: which assumption decides the limit?

One parameter perturbed at a time, from the `realistic` baseline.

| Parameter | Factor | Baseline limit | Perturbed limit | Gain |
|---|---:|---:|---:|---:|
| `power.cooling_budget_w` | x10.0 | 17 | 243 | 14.294x |
| `power.waveform_mw_per_qubit` | x0.1 | 17 | 58 | 3.412x |
| `power.fixed_control_mw` | x0.1 | 17 | 24 | 1.412x |
| `power.serdes_pj_per_bit` | x0.1 | 17 | 21 | 1.235x |
| `link.ops_per_packet` | x16.0 | 17 | 21 | 1.235x |
| `link.syndrome_cycle_ns` | x10.0 | 17 | 21 | 1.235x |
| `power.sram_mw_per_kb` | x0.1 | 17 | 18 | 1.059x |
| `power.optical_rx_mw_per_lane` | x0.1 | 17 | 17 | 1.0x |
| `power.optical_tx_mw_per_lane` | x0.1 | 17 | 17 | 1.0x |
| `link.lane_rate_gbps` | x10.0 | 17 | 17 | 1.0x |
| `link.max_fibers` | x10.0 | 17 | 17 | 1.0x |

Read this table with its caveat: single-parameter perturbation measured at a
fixed-overhead-dominated operating point understates coupled effects. That is
why the `aggressive_upper_bound` scenario exists - it stacks every favourable
assumption simultaneously instead of one at a time.

## Streaming strawman

Raw-sample streaming from 300 K, for contrast with macro caching:

| Qubits | Raw stream (Tb/s) |
|---:|---:|
| 16 | 0.448 |
| 64 | 1.792 |
| 256 | 7.168 |
| 1024 | 28.672 |
| 4096 | 114.688 |

## Claim boundary

Analytical budget model. Packet sizes are measured from this repository's encoder; every rate, per-block power figure, and the cooling budget are stated assumptions. No cryogenic hardware was measured.

The single most decision-changing constants are `waveform_mw_per_qubit`
and `cooling_budget_w`. Both are assumptions. Replace them with a real
part number and a real cryostat specification before quoting any limit
from this table.