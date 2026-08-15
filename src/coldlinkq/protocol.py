# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""OPQCP packet encoder/decoder.

OPQCP = Optical Packet Quantum Control Protocol.

This module is deliberately dependency-free so Phase 1 can run on any normal
computer. It implements:
- fixed binary frame header,
- CRC32C integrity check,
- optional truncated HMAC-SHA256 authentication tag,
- late-packet validation,
- replay detection helper,
- convenience constructors for common quantum-control commands.

This is not hardware control code. It is a reference protocol model for the
software simulator.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
import hashlib
import hmac
import json
import struct
from typing import Any, Dict, Iterable, Optional, Tuple


MAGIC = 0x4F51  # ASCII-ish: "OQ" = Optical Quantum.
VERSION = 1
HEADER_STRUCT = struct.Struct("!HHHHHHIQHH")
HEADER_LEN = HEADER_STRUCT.size
CRC_STRUCT = struct.Struct("!I")
AUTH_TAG_LEN = 16
MAX_PAYLOAD_LEN = 65535


class Opcode(IntEnum):
    """OPQCP packet opcodes."""

    SYNC = 1
    LOAD_MACRO = 2
    RUN_MACRO = 3
    SET_PARAM = 4
    MEASURE = 5
    CANCEL = 6
    HEARTBEAT = 7
    READOUT_RESULT = 8
    SYNDROME = 9
    TELEMETRY = 10
    NACK = 11
    RUN_BATCH = 12


class Flags(IntEnum):
    """Bit flags used in the OPQCP header."""

    NONE = 0
    AUTH = 1 << 0
    FEC_PRESENT = 1 << 1
    DEBUG = 1 << 2


class PacketError(ValueError):
    """Base class for packet parse/validation errors."""


class HeaderError(PacketError):
    """Invalid header, version, length, or opcode."""


class CrcError(PacketError):
    """CRC32C mismatch."""


class AuthError(PacketError):
    """Authentication tag missing or invalid."""


class LatePacketError(PacketError):
    """Packet arrived after its execute/deadline tick."""


class ReplayError(PacketError):
    """Packet sequence ID was replayed."""


# CRC32C Castagnoli reflected polynomial table.
_CRC32C_TABLE = []
for _i in range(256):
    crc = _i
    for _ in range(8):
        if crc & 1:
            crc = (crc >> 1) ^ 0x82F63B78
        else:
            crc >>= 1
    _CRC32C_TABLE.append(crc & 0xFFFFFFFF)


def crc32c(data: bytes) -> int:
    """Return CRC32C/Castagnoli checksum for *data*.

    Uses the standard reflected polynomial 0x82F63B78. No external dependency
    is required.
    """

    crc = 0xFFFFFFFF
    for byte in data:
        crc = _CRC32C_TABLE[(crc ^ byte) & 0xFF] ^ (crc >> 8)
    return (~crc) & 0xFFFFFFFF


def _json_bytes(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _decode_payload(payload: bytes) -> Dict[str, Any]:
    if not payload:
        return {}
    decoded = json.loads(payload.decode("utf-8"))
    if not isinstance(decoded, dict):
        raise PacketError("JSON payload must decode to an object")
    return decoded


@dataclass(frozen=True)
class Packet:
    """Decoded OPQCP packet."""

    opcode: Opcode
    tile_id: int
    channel_group: int
    sequence_id: int
    execute_tick: int
    flags: int = 0
    payload: bytes = b""
    version: int = VERSION

    @property
    def payload_json(self) -> Dict[str, Any]:
        """Decode payload as deterministic JSON object."""

        return _decode_payload(self.payload)

    def header_bytes(self) -> bytes:
        if not (0 <= self.tile_id <= 0xFFFF):
            raise HeaderError("tile_id must fit uint16")
        if not (0 <= self.channel_group <= 0xFFFF):
            raise HeaderError("channel_group must fit uint16")
        if not (0 <= self.sequence_id <= 0xFFFFFFFF):
            raise HeaderError("sequence_id must fit uint32")
        if not (0 <= self.execute_tick <= 0xFFFFFFFFFFFFFFFF):
            raise HeaderError("execute_tick must fit uint64")
        if not (0 <= self.flags <= 0xFFFF):
            raise HeaderError("flags must fit uint16")
        if len(self.payload) > MAX_PAYLOAD_LEN:
            raise HeaderError("payload exceeds uint16 length limit")

        return HEADER_STRUCT.pack(
            MAGIC,
            self.version,
            HEADER_LEN,
            int(self.opcode),
            self.tile_id,
            self.channel_group,
            self.sequence_id,
            self.execute_tick,
            self.flags,
            len(self.payload),
        )

    def encode(self, auth_key: Optional[bytes] = None) -> bytes:
        """Encode packet to bytes.

        If the AUTH flag is set, *auth_key* is required and a 16-byte HMAC tag
        is appended after the CRC field.
        """

        header_payload = self.header_bytes() + self.payload
        crc = crc32c(header_payload)
        frame = header_payload + CRC_STRUCT.pack(crc)

        if self.flags & Flags.AUTH:
            if not auth_key:
                raise AuthError("auth_key is required when AUTH flag is set")
            tag = hmac.new(auth_key, frame, hashlib.sha256).digest()[:AUTH_TAG_LEN]
            frame += tag
        return frame

    @classmethod
    def from_payload(
        cls,
        opcode: Opcode,
        tile_id: int,
        channel_group: int,
        sequence_id: int,
        execute_tick: int,
        payload: Optional[Dict[str, Any]] = None,
        flags: int = 0,
    ) -> "Packet":
        return cls(
            opcode=opcode,
            tile_id=tile_id,
            channel_group=channel_group,
            sequence_id=sequence_id,
            execute_tick=execute_tick,
            flags=flags,
            payload=_json_bytes(payload or {}),
        )


@dataclass(frozen=True)
class DecodedFrame:
    """A parsed packet plus wire-level integrity fields."""

    packet: Packet
    crc32c_value: int
    auth_tag: bytes = b""


def decode_frame(frame: bytes, auth_key: Optional[bytes] = None) -> DecodedFrame:
    """Decode and verify one OPQCP frame."""

    minimum = HEADER_LEN + CRC_STRUCT.size
    if len(frame) < minimum:
        raise HeaderError("frame too short")

    header = frame[:HEADER_LEN]
    try:
        (
            magic,
            version,
            header_len,
            opcode_raw,
            tile_id,
            channel_group,
            sequence_id,
            execute_tick,
            flags,
            payload_len,
        ) = HEADER_STRUCT.unpack(header)
    except struct.error as exc:
        raise HeaderError(str(exc)) from exc

    if magic != MAGIC:
        raise HeaderError("bad magic")
    if version != VERSION:
        raise HeaderError(f"unsupported version {version}")
    if header_len != HEADER_LEN:
        raise HeaderError("bad header length")
    try:
        opcode = Opcode(opcode_raw)
    except ValueError as exc:
        raise HeaderError(f"unknown opcode {opcode_raw}") from exc

    expected_no_auth = HEADER_LEN + payload_len + CRC_STRUCT.size
    auth_tag = b""
    if flags & Flags.AUTH:
        expected_len = expected_no_auth + AUTH_TAG_LEN
        if len(frame) != expected_len:
            raise AuthError("AUTH frame has wrong length")
        auth_tag = frame[expected_no_auth:]
    else:
        expected_len = expected_no_auth
        if len(frame) != expected_len:
            raise HeaderError("frame length does not match payload length")

    payload_start = HEADER_LEN
    payload_end = payload_start + payload_len
    payload = frame[payload_start:payload_end]
    received_crc = CRC_STRUCT.unpack(frame[payload_end:expected_no_auth])[0]
    computed_crc = crc32c(frame[:payload_end])
    if received_crc != computed_crc:
        raise CrcError(f"crc mismatch: received={received_crc:#x} computed={computed_crc:#x}")

    if flags & Flags.AUTH:
        if not auth_key:
            raise AuthError("auth_key is required to verify AUTH frame")
        expected_tag = hmac.new(auth_key, frame[:expected_no_auth], hashlib.sha256).digest()[:AUTH_TAG_LEN]
        if not hmac.compare_digest(auth_tag, expected_tag):
            raise AuthError("authentication tag mismatch")

    packet = Packet(
        opcode=opcode,
        tile_id=tile_id,
        channel_group=channel_group,
        sequence_id=sequence_id,
        execute_tick=execute_tick,
        flags=flags,
        payload=payload,
        version=version,
    )
    return DecodedFrame(packet=packet, crc32c_value=received_crc, auth_tag=auth_tag)


def validate_arrival(packet: Packet, arrival_tick: int) -> None:
    """Reject a command if it arrived after its execute/deadline tick."""

    if arrival_tick > packet.execute_tick:
        raise LatePacketError(
            f"packet seq={packet.sequence_id} arrived at {arrival_tick}, after execute_tick={packet.execute_tick}"
        )


class ReplayWindow:
    """Simple replay detector for secure-mode simulation.

    Tracks exact sequence IDs per tile/channel. This is intentionally strict and
    deterministic for the Phase 1 reference implementation.
    """

    def __init__(self) -> None:
        self._seen: set[Tuple[int, int, int]] = set()

    def accept(self, packet: Packet) -> None:
        key = (packet.tile_id, packet.channel_group, packet.sequence_id)
        if key in self._seen:
            raise ReplayError(
                f"duplicate sequence_id={packet.sequence_id} for tile={packet.tile_id} group={packet.channel_group}"
            )
        self._seen.add(key)


# Convenience constructors for quantum-control examples.
def make_sync(tile_id: int, sequence_id: int, execute_tick: int, tick_hz: int = 1_000_000_000) -> Packet:
    return Packet.from_payload(
        Opcode.SYNC,
        tile_id=tile_id,
        channel_group=0,
        sequence_id=sequence_id,
        execute_tick=execute_tick,
        payload={"tick_hz": tick_hz, "epoch": execute_tick},
    )


def make_load_macro(
    tile_id: int,
    channel_group: int,
    sequence_id: int,
    execute_tick: int,
    macro_id: str,
    targets: Iterable[str],
    duration_ns: int,
    carrier_hz: int,
    amplitude: float,
    phase_deg: float,
    macro_slot: Optional[int] = None,
) -> Packet:
    """Load a calibrated macro.

    ``macro_slot`` binds this macro to a numeric cache slot so RUN_BATCH can
    reference it in 2 bytes instead of repeating the macro_id string. Optional,
    so existing single-operation callers are unchanged.
    """

    payload: Dict[str, Any] = {
        "macro_id": macro_id,
        "targets": list(targets),
        "duration_ns": duration_ns,
        "carrier_hz": carrier_hz,
        "amplitude": amplitude,
        "phase_deg": phase_deg,
    }
    if macro_slot is not None:
        if not (0 <= macro_slot <= 0xFFFF):
            raise HeaderError("macro_slot must fit uint16")
        payload["macro_slot"] = macro_slot
    return Packet.from_payload(
        Opcode.LOAD_MACRO,
        tile_id=tile_id,
        channel_group=channel_group,
        sequence_id=sequence_id,
        execute_tick=execute_tick,
        payload=payload,
    )


def make_run_macro(
    tile_id: int,
    channel_group: int,
    sequence_id: int,
    execute_tick: int,
    macro_id: str,
) -> Packet:
    return Packet.from_payload(
        Opcode.RUN_MACRO,
        tile_id=tile_id,
        channel_group=channel_group,
        sequence_id=sequence_id,
        execute_tick=execute_tick,
        payload={"macro_id": macro_id},
    )


def make_set_param(
    tile_id: int,
    channel_group: int,
    sequence_id: int,
    execute_tick: int,
    target: str,
    parameter: str,
    value: float,
) -> Packet:
    return Packet.from_payload(
        Opcode.SET_PARAM,
        tile_id=tile_id,
        channel_group=channel_group,
        sequence_id=sequence_id,
        execute_tick=execute_tick,
        payload={"target": target, "parameter": parameter, "value": value},
    )


def make_measure(
    tile_id: int,
    channel_group: int,
    sequence_id: int,
    execute_tick: int,
    targets: Iterable[str],
    integration_ns: int,
) -> Packet:
    return Packet.from_payload(
        Opcode.MEASURE,
        tile_id=tile_id,
        channel_group=channel_group,
        sequence_id=sequence_id,
        execute_tick=execute_tick,
        payload={"targets": list(targets), "integration_ns": integration_ns},
    )


# ---------------------------------------------------------------------------
# RUN_BATCH: multi-operation packet
# ---------------------------------------------------------------------------
#
# Why this exists: with one packet per operation, the Phase 3b link budget
# measured ~780 Gb/s of downlink at 256 qubits on a 1 us syndrome cycle - only
# 9.2x better than streaming raw waveform samples, which is most of the reason
# to build a cold router in the first place. Batching is the cheapest available
# lever and OPQCP could not express it.
#
# Two deliberate departures from the single-operation packets above:
#
# 1. The batch payload is BINARY fixed-size records, not JSON. The router is a
#    4 K cryo-CMOS device with a hard power budget; a JSON parser there is not a
#    real design. Fixed 8-byte records are parseable by a state machine with no
#    dynamic allocation, and JSON's field names are pure overhead repeated once
#    per operation.
# 2. Operations reference a macro CACHE SLOT (uint16), not a macro_id string.
#    "X90_Q17_v4" costs ~25 bytes as JSON; a slot index costs 2. The macro cache
#    is what the architecture already assumes exists - this makes the packet
#    format actually use it. LOAD_MACRO still carries the human-readable id, so
#    slot assignment stays observable.
#
# Wire layout of the RUN_BATCH payload:
#
#   preamble (4 bytes): batch_version u8 | op_record_len u8 | op_count u16
#   then op_count records of BATCH_OP_STRUCT:
#     op_kind u8 | reserved u8 | channel_group u16 | macro_slot u16 | tick_offset u16
#
# tick_offset is relative to the packet's execute_tick, so a batch spans a
# window without paying 8 bytes of absolute tick per operation. That bounds one
# batch to 65535 ticks (65.5 us at the 1 ns tick in doc 01), which is far longer
# than any syndrome cycle it would carry.

BATCH_VERSION = 1
BATCH_PREAMBLE_STRUCT = struct.Struct("!BBH")
BATCH_OP_STRUCT = struct.Struct("!BBHHH")
BATCH_OP_LEN = BATCH_OP_STRUCT.size
MAX_BATCH_OPS = (MAX_PAYLOAD_LEN - BATCH_PREAMBLE_STRUCT.size) // BATCH_OP_LEN


class BatchError(PacketError):
    """Malformed RUN_BATCH payload."""


class BatchOpKind(IntEnum):
    """What one batched operation does."""

    RUN_MACRO = 1
    MEASURE = 2


SLOT_EPOCH_UNCHECKED = 0
SLOT_EPOCH_MODULUS = 256


@dataclass(frozen=True)
class BatchOp:
    """One operation inside a RUN_BATCH packet.

    ``slot_epoch`` closes a silent-wrong-execution hole found by running the
    Phase 6 compiler against the real router (see IMPLEMENTATION_STATUS.md).
    A batch op names a cache SLOT, not a macro. If the cache evicted that slot
    and re-loaded a DIFFERENT macro into it between the batch being built and
    the batch being executed, the router's only check was "is the slot
    non-empty" - so it fired the wrong pulse, on the right qubit, at the right
    time, with every router counter reading clean. That is the worst failure
    class this project keeps finding: not an error, a plausible wrong answer.

    The epoch is a per-slot generation counter the router bumps on every
    LOAD_MACRO into that slot. An op carrying a stale epoch is BLOCKED instead
    of executed. It occupies the byte that was previously ``reserved``, so
    detection costs **zero extra wire bytes**.

    ``SLOT_EPOCH_UNCHECKED`` (0) means the emitter did not track epochs. The
    router still executes those ops - refusing them would break every existing
    caller - but counts them separately, so an unchecked stream is visible in
    the metrics rather than indistinguishable from a checked one.

    Honest limit: the counter is 8-bit and wraps at ``SLOT_EPOCH_MODULUS``. It
    detects a stale reference unless exactly a multiple of 256 re-loads of that
    same slot happened in between, which it will miss. This is a hazard check,
    not a security mechanism.
    """

    kind: BatchOpKind
    channel_group: int
    macro_slot: int
    tick_offset: int
    slot_epoch: int = SLOT_EPOCH_UNCHECKED

    def pack(self) -> bytes:
        if not (0 <= self.channel_group <= 0xFFFF):
            raise BatchError("channel_group must fit uint16")
        if not (0 <= self.macro_slot <= 0xFFFF):
            raise BatchError("macro_slot must fit uint16")
        if not (0 <= self.tick_offset <= 0xFFFF):
            raise BatchError("tick_offset must fit uint16; split the batch into a shorter window")
        if not (0 <= self.slot_epoch < SLOT_EPOCH_MODULUS):
            raise BatchError(f"slot_epoch must fit uint8 (0..{SLOT_EPOCH_MODULUS - 1})")
        return BATCH_OP_STRUCT.pack(
            int(self.kind), self.slot_epoch, self.channel_group, self.macro_slot, self.tick_offset
        )

    @classmethod
    def unpack(cls, raw: bytes) -> "BatchOp":
        kind_raw, slot_epoch, channel_group, macro_slot, tick_offset = BATCH_OP_STRUCT.unpack(raw)
        try:
            kind = BatchOpKind(kind_raw)
        except ValueError as exc:
            raise BatchError(f"unknown batch op kind {kind_raw}") from exc
        return cls(
            kind=kind,
            channel_group=channel_group,
            macro_slot=macro_slot,
            tick_offset=tick_offset,
            slot_epoch=slot_epoch,
        )


def next_slot_epoch(previous: int) -> int:
    """Advance a slot generation counter, skipping the UNCHECKED sentinel."""

    nxt = (previous + 1) % SLOT_EPOCH_MODULUS
    return nxt if nxt != SLOT_EPOCH_UNCHECKED else 1


def encode_batch_payload(ops: Iterable[BatchOp]) -> bytes:
    """Pack batch operations into the binary RUN_BATCH payload."""

    op_list = list(ops)
    if not op_list:
        raise BatchError("RUN_BATCH must carry at least one operation")
    if len(op_list) > MAX_BATCH_OPS:
        raise BatchError(f"batch of {len(op_list)} ops exceeds MAX_BATCH_OPS={MAX_BATCH_OPS}")
    preamble = BATCH_PREAMBLE_STRUCT.pack(BATCH_VERSION, BATCH_OP_LEN, len(op_list))
    return preamble + b"".join(op.pack() for op in op_list)


def decode_batch_payload(payload: bytes) -> Tuple[BatchOp, ...]:
    """Parse a RUN_BATCH payload. Raises ``BatchError`` on any inconsistency."""

    if len(payload) < BATCH_PREAMBLE_STRUCT.size:
        raise BatchError("batch payload shorter than preamble")
    batch_version, op_record_len, op_count = BATCH_PREAMBLE_STRUCT.unpack(
        payload[: BATCH_PREAMBLE_STRUCT.size]
    )
    if batch_version != BATCH_VERSION:
        raise BatchError(f"unsupported batch version {batch_version}")
    if op_record_len != BATCH_OP_LEN:
        raise BatchError(f"unexpected op record length {op_record_len}")
    if op_count == 0:
        raise BatchError("batch declares zero operations")

    body = payload[BATCH_PREAMBLE_STRUCT.size :]
    expected = op_count * BATCH_OP_LEN
    if len(body) != expected:
        raise BatchError(f"batch declares {op_count} ops ({expected} bytes) but carries {len(body)}")

    return tuple(
        BatchOp.unpack(body[index : index + BATCH_OP_LEN])
        for index in range(0, expected, BATCH_OP_LEN)
    )


def make_run_batch(
    tile_id: int,
    sequence_id: int,
    execute_tick: int,
    ops: Iterable[BatchOp],
    flags: int = 0,
) -> Packet:
    """Build a RUN_BATCH packet carrying many operations.

    ``channel_group`` in the header is set to 0: the batch spans groups, and each
    operation carries its own. The header field stays reserved rather than
    reused, so replay tracking keyed on (tile, group, sequence) still behaves.
    """

    return Packet(
        opcode=Opcode.RUN_BATCH,
        tile_id=tile_id,
        channel_group=0,
        sequence_id=sequence_id,
        execute_tick=execute_tick,
        flags=flags,
        payload=encode_batch_payload(ops),
    )


def batch_frame_bytes(op_count: int, authenticated: bool = True) -> int:
    """On-wire size of a RUN_BATCH frame carrying *op_count* operations.

    Computed from the real structs rather than estimated, so it tracks any
    future change to the header or record layout.
    """

    if op_count < 1:
        raise BatchError("op_count must be at least 1")
    size = (
        HEADER_LEN
        + BATCH_PREAMBLE_STRUCT.size
        + op_count * BATCH_OP_LEN
        + CRC_STRUCT.size
    )
    if authenticated:
        size += AUTH_TAG_LEN
    return size


def make_cancel(tile_id: int, channel_group: int, sequence_id: int, execute_tick: int, reason: str) -> Packet:
    return Packet.from_payload(
        Opcode.CANCEL,
        tile_id=tile_id,
        channel_group=channel_group,
        sequence_id=sequence_id,
        execute_tick=execute_tick,
        payload={"reason": reason},
    )
