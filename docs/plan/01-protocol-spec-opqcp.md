# 01 - OPQCP: Optical Packet Quantum Control Protocol

## Purpose

OPQCP is a deterministic packet protocol between the room-temperature control computer and the 4 K cryogenic waveform router.

It does not send analog microwave waveforms. It sends compact, time-tagged digital commands that the cold router expands into local microwave/SFQ control actions.

## Requirements

| Requirement | Reason |
|---|---|
| Deterministic timing | Qubit gates require precise timing and phase coherence |
| Low latency | Feedback and error correction cannot wait for slow software loops |
| Bounded jitter | Jitter becomes phase error in control pulses |
| Error detection | Corrupted commands can destroy an experiment |
| Replay protection | Old commands must not accidentally run again |
| Tile addressing | Large machines are modular |
| Macro caching | Avoid resending full pulse descriptions repeatedly |
| Debug mode | Researchers need raw telemetry during development |

## Packet classes

| Opcode | Direction | Purpose |
|---|---|---|
| `SYNC` | 300 K -> 4 K | Align clock epoch and tick rate |
| `LOAD_MACRO` | 300 K -> 4 K | Store calibrated gate macro on tile |
| `RUN_MACRO` | 300 K -> 4 K | Execute cached macro at absolute tick |
| `SET_PARAM` | 300 K -> 4 K | Adjust amplitude, phase, frequency, bias |
| `MEASURE` | 300 K -> 4 K | Trigger readout window |
| `CANCEL` | 300 K -> 4 K | Abort scheduled operations safely |
| `HEARTBEAT` | both | Link health and clock drift check |
| `READOUT_RESULT` | 4 K -> 300 K | Return qubit result and confidence |
| `SYNDROME` | 4 K -> 300 K | Return compressed error-correction syndrome |
| `TELEMETRY` | 4 K -> 300 K | Temperature, voltage, phase-lock, error counters |
| `NACK` | 4 K -> 300 K | Report invalid, late, or corrupt packet |
| `RUN_BATCH` | 300 K -> 4 K | Execute many cached macros in one packet |

## RUN_BATCH: multi-operation packet

Added after the Phase 3b link budget measured **~780 Gb/s** of downlink at 256
qubits on a 1 us syndrome cycle with one packet per operation - only 9.2x better
than streaming raw waveform samples, which is most of the reason to build a cold
router at all.

Two departures from the single-operation packets above, both deliberate:

1. **The payload is binary fixed-size records, not JSON.** The router is a 4 K
   cryo-CMOS device with a hard power budget; a JSON parser there is not a real
   design. Fixed 8-byte records parse with a state machine and no dynamic
   allocation, and JSON field names are pure overhead repeated per operation.
2. **Operations reference a macro CACHE SLOT (uint16), not a macro_id string.**
   `"X90_Q17_v4"` costs ~25 bytes as JSON; a slot index costs 2. The macro cache
   is what the architecture already assumes exists - this makes the wire format
   use it. `LOAD_MACRO` still carries the human-readable id and now takes an
   optional `macro_slot`, so slot assignment stays observable.

```text
payload preamble (4 bytes): batch_version u8 | op_record_len u8 | op_count u16
then op_count records (8 bytes each):
  op_kind u8 | reserved u8 | channel_group u16 | macro_slot u16 | tick_offset u16
```

`tick_offset` is relative to the packet's `execute_tick`, so a batch spans a
window without paying 8 bytes of absolute tick per operation. That bounds one
batch to 65535 ticks (65.5 us at the 1 ns tick above), far longer than any
syndrome cycle it would carry. An offset past that is rejected, never wrapped.

Frame cost is `28 header + 4 preamble + 8n + 4 CRC + 16 auth tag`. Measured
payoff at 256 qubits:

| ops/packet | bytes/op | downlink | vs raw streaming |
|---:|---:|---:|---:|
| 1 | 76.0 | 778 Gb/s | 9.2x |
| 8 | 14.5 | 148 Gb/s | 47.2x |
| 16 | 11.25 | 115 Gb/s | 60.5x |
| 32 | 9.625 | 99 Gb/s | 70.4x |
| 128 | 8.406 | 86 Gb/s | 80.2x |

Gain saturates at the 8-byte record; 32 is the knee, past which the batch buys
almost nothing while the latency of filling it keeps growing.

**Error handling is deliberately split.** A malformed payload blocks the whole
packet - nothing in it can be trusted. A single operation referencing an
unloaded macro slot is counted and reported but does not drop the other 15.

**Note on an earlier estimate:** a first pass modelled batching by dividing a
single-operation packet size by the batch size. That is optimistic by ~2.5x at
16 ops, because a batch frame still pays its header, CRC and tag once. The
numbers above come from the real encoder.

## Frame layout draft

```text
0               15 16              31
+-----------------+-----------------+
| magic           | version         |
+-----------------+-----------------+
| header_len      | opcode          |
+-----------------+-----------------+
| tile_id         | channel_group   |
+-----------------+-----------------+
| sequence_id                       |
+-----------------------------------+
| deadline_tick / execute_tick       |
+-----------------------------------+
| flags            | payload_len     |
+------------------+----------------+
| payload ...                       |
+-----------------------------------+
| crc32c                            |
+-----------------------------------+
| optional auth tag / FEC parity     |
+-----------------------------------+
```

## Timing model

The protocol uses an absolute tick timeline.

- The room controller sends future-dated commands.
- The 4 K router queues commands by `execute_tick`.
- If a command arrives after its deadline, it is rejected with `NACK_LATE`.
- The router never guesses or reorders unsafe commands.

Recommended simulator parameters:

| Parameter | Default simulation value |
|---|---:|
| tick period | 1 ns |
| optical one-way latency | configurable |
| packet jitter | configurable random distribution |
| packet bit error rate | configurable |
| command queue depth | configurable per tile |
| maximum macro cache | configurable per tile |

## Reliability layer

The simulator should implement three modes:

1. `raw`: CRC only, for ideal lab simulation.
2. `fec`: CRC plus forward-error correction model.
3. `secure`: CRC, authentication tag, sequence window, replay rejection.

The security layer is important because a quantum controller is effectively a cyber-physical system. A corrupted or malicious command stream could invalidate results or damage hardware.

## Safety rules

The 4 K router must enforce:

- no drive outside allowed frequency band,
- no amplitude above calibrated maximum,
- no overlapping incompatible pulses on a shared line,
- no measurement during forbidden gate windows,
- no stale macro version,
- no command execution after loss of synchronization.

## Deliverables

- `protocol.md`: human-readable protocol spec.
- `schema.json`: packet schemas for simulator input/output.
- `packet_encoder.py` or equivalent: pack/unpack reference implementation.
- `protocol_tests`: golden packet vectors, CRC tests, replay tests, late-packet tests.

## Acceptance

Phase 1 is complete when:

- packets round-trip through encode/decode without loss,
- corrupted packets are rejected,
- late packets are rejected,
- duplicate/replayed packets are rejected in secure mode,
- at least five example quantum commands are represented as OPQCP packets.
