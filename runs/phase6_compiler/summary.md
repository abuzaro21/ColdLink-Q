# Phase 6 Compiler and Orchestrator

Gate list -> layered schedule -> finite macro cache -> OPQCP packets -> real
`EventSimulator` run -> intent-vs-execution check. Every number below is computed
by the run that wrote this file.

## Circuits

| Circuit | Gates | Ops | Layers | Makespan (ticks) | Packets | Wire bytes | Cache hit rate | Valid | Executed as intended |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| `small_demo_4q` | 10 | 10 | 4 | 2456 | 12 | 1908 | 0.0000 | True | True |
| `ghz_16q` | 32 | 32 | 17 | 12280 | 35 | 6088 | 0.0000 | True | True |
| `syndrome_4_rounds` | 80 | 80 | 22 | 7592 | 22 | 3709 | 0.8000 | True | True |

### Packets by opcode

| Circuit | LOAD_MACRO | RUN_BATCH | SYNC |
|---|---:|---:|---:|
| `small_demo_4q` | 10 | 1 | 1 |
| `ghz_16q` | 32 | 2 | 1 |
| `syndrome_4_rounds` | 16 | 5 | 1 |

## Batched vs unbatched emission of the SAME circuit (`ghz_16q`)

`total` includes LOAD_MACRO traffic, which batching does not shrink. `execution`
isolates the packets RUN_BATCH actually replaces.

| ops/packet | packets | exec packets | total bytes | exec bytes | bytes/op | total ratio | exec ratio |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 65 | 32 | 8013 | 2253 | 250.4062 | 1.0x | 1.0x |
| 4 | 41 | 8 | 6304 | 544 | 197.0 | 1.2711x | 4.1415x |
| 16 | 35 | 2 | 6088 | 328 | 190.25 | 1.3162x | 6.8689x |
| 32 | 34 | 1 | 6052 | 292 | 189.125 | 1.324x | 7.7158x |

## Cache-pressure study: a slot reference the router cannot validate

Circuit `syndrome_2_rounds` compiled with `macro_cache_size=2` and `ops_per_packet=8`.

| | cache hazards | batches split | reloads | hit rate | exec packets | mismatched ops | executed as intended |
|---|---:|---:|---:|---:|---:|---:|---|
| guarded | 0 | 19 | 24 | 0.0000 | 20 | 0 | True |
| unguarded | 30 | 0 | 24 | 0.0000 | 5 | 0 | False |

A `RUN_BATCH` op names a macro cache SLOT. `CryoRouter4K._execute_batch` checks only
that the slot is non-empty, so a compiler that evicts a slot its own open batch still
references executes the wrong pulse with `packets_executed` and `batch_ops_blocked`
both reporting success. The unguarded row above is that failure, measured end to end.

## Claim boundary

Deterministic compiler and packet emitter. Packet sizes are measured from this repository's encoder; gate durations, amplitudes and the frequency plan are stated assumptions, not calibration results. The simulator verifies packet handling, not quantum state evolution.
