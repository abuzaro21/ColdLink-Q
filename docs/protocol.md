# OPQCP Protocol Reference

OPQCP means Optical Packet Quantum Control Protocol.

The Phase 1 reference implementation is dependency-free Python in:

`src/coldlinkq/protocol.py`

## Binary frame

All integer fields are network byte order.

| Field | Type | Meaning |
|---|---:|---|
| `magic` | uint16 | Constant `0x4F51` |
| `version` | uint16 | Protocol version, currently `1` |
| `header_len` | uint16 | Header size in bytes, currently `28` |
| `opcode` | uint16 | Command opcode |
| `tile_id` | uint16 | Cryogenic tile address |
| `channel_group` | uint16 | Control/readout group address |
| `sequence_id` | uint32 | Monotonic command identifier |
| `execute_tick` | uint64 | Absolute execution/deadline tick |
| `flags` | uint16 | AUTH/FEC/DEBUG bitfield |
| `payload_len` | uint16 | JSON payload length |
| `payload` | bytes | Deterministic UTF-8 JSON object |
| `crc32c` | uint32 | CRC32C over header + payload |
| `auth_tag` | 16 bytes optional | HMAC-SHA256 truncated tag when AUTH flag is set |

## Implemented safety checks

- bad magic/version/header length rejected,
- unknown opcode rejected,
- payload length mismatch rejected,
- CRC32C corruption rejected,
- AUTH frames require a valid key,
- late packet validation helper,
- duplicate/replayed packet detection helper.

## Implemented command helpers

- `make_sync`
- `make_load_macro`
- `make_run_macro`
- `make_set_param`
- `make_measure`
- `make_cancel`

## Test command

From repository root:

```bash
python -m unittest discover tests
```

## Example packet dump

```bash
python examples/example_packets.py
```
