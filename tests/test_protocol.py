# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (
    AuthError,
    CrcError,
    Flags,
    LatePacketError,
    Opcode,
    Packet,
    ReplayError,
    ReplayWindow,
    crc32c,
    decode_frame,
    make_cancel,
    make_load_macro,
    make_measure,
    make_run_macro,
    make_set_param,
    make_sync,
    validate_arrival,
)


class ProtocolTests(unittest.TestCase):
    def test_crc32c_known_vector(self):
        # Standard CRC32C check value for ASCII "123456789".
        self.assertEqual(crc32c(b"123456789"), 0xE3069283)

    def test_round_trip_json_packet(self):
        packet = make_run_macro(
            tile_id=7,
            channel_group=2,
            sequence_id=42,
            execute_tick=10_000,
            macro_id="X90_Q17_v4",
        )
        decoded = decode_frame(packet.encode()).packet
        self.assertEqual(decoded, packet)
        self.assertEqual(decoded.payload_json["macro_id"], "X90_Q17_v4")

    def test_corrupted_packet_is_rejected(self):
        frame = bytearray(make_measure(1, 3, 9, 500, ["Q0", "Q1"], 800).encode())
        frame[-5] ^= 0xAA
        with self.assertRaises(CrcError):
            decode_frame(bytes(frame))

    def test_late_packet_is_rejected(self):
        packet = make_set_param(1, 0, 10, 1000, "Q0", "phase_deg", 1.25)
        validate_arrival(packet, arrival_tick=1000)
        with self.assertRaises(LatePacketError):
            validate_arrival(packet, arrival_tick=1001)

    def test_replay_packet_is_rejected(self):
        window = ReplayWindow()
        packet = make_sync(tile_id=1, sequence_id=77, execute_tick=0)
        window.accept(packet)
        with self.assertRaises(ReplayError):
            window.accept(packet)

    def test_auth_packet_round_trip_and_wrong_key_rejection(self):
        key = b"phase-1-test-key"
        packet = Packet.from_payload(
            Opcode.HEARTBEAT,
            tile_id=2,
            channel_group=0,
            sequence_id=5,
            execute_tick=100,
            payload={"router_tick": 100, "status": "locked"},
            flags=int(Flags.AUTH),
        )
        frame = packet.encode(auth_key=key)
        self.assertEqual(decode_frame(frame, auth_key=key).packet.payload_json["status"], "locked")
        with self.assertRaises(AuthError):
            decode_frame(frame, auth_key=b"wrong-key")

    def test_five_example_quantum_commands_exist(self):
        examples = [
            make_sync(tile_id=1, sequence_id=1, execute_tick=0),
            make_load_macro(1, 1, 2, 10, "X90_Q0", ["Q0"], 32, 5_123_400_000, 0.35, 0.0),
            make_run_macro(1, 1, 3, 100, "X90_Q0"),
            make_set_param(1, 1, 4, 110, "Q0", "amplitude", 0.351),
            make_measure(1, 2, 5, 200, ["Q0", "Q1"], 800),
            make_cancel(1, 0, 6, 210, "operator_abort"),
        ]
        self.assertGreaterEqual(len(examples), 5)
        for packet in examples:
            decoded = decode_frame(packet.encode()).packet
            self.assertEqual(decoded.opcode, packet.opcode)
            self.assertEqual(decoded.payload_json, packet.payload_json)


if __name__ == "__main__":
    unittest.main()
