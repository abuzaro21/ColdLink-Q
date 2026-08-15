# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (  # noqa: E402
    BATCH_OP_LEN,
    MAX_BATCH_OPS,
    BatchError,
    BatchOp,
    BatchOpKind,
    CryoRouter4K,
    EventSimulator,
    Flags,
    LinkBudgetConfig,
    Opcode,
    OpticalLink,
    WarmController,
    batch_frame_bytes,
    decode_batch_payload,
    decode_frame,
    encode_batch_payload,
    evaluate_link_budget,
    make_load_macro,
    make_run_batch,
    streaming_baseline_bps,
)


def _ops(count: int) -> list:
    return [
        BatchOp(
            kind=BatchOpKind.RUN_MACRO,
            channel_group=index % 4,
            macro_slot=index,
            tick_offset=index * 32,
        )
        for index in range(count)
    ]


class BatchEncodingTests(unittest.TestCase):
    def test_batch_round_trips_through_a_real_frame(self):
        ops = _ops(5)
        packet = make_run_batch(tile_id=1, sequence_id=9, execute_tick=100_000, ops=ops)
        decoded = decode_frame(packet.encode())
        self.assertEqual(decoded.packet.opcode, Opcode.RUN_BATCH)
        self.assertEqual(decode_batch_payload(decoded.packet.payload), tuple(ops))

    def test_authenticated_batch_round_trips(self):
        key = b"\x11" * 32
        packet = make_run_batch(
            tile_id=1, sequence_id=9, execute_tick=100_000, ops=_ops(3), flags=Flags.AUTH
        )
        decoded = decode_frame(packet.encode(auth_key=key), auth_key=key)
        self.assertEqual(len(decode_batch_payload(decoded.packet.payload)), 3)

    def test_batch_frame_bytes_matches_the_real_encoder(self):
        for count in (1, 3, 16, 64):
            packet = make_run_batch(tile_id=1, sequence_id=1, execute_tick=10, ops=_ops(count))
            self.assertEqual(
                len(packet.encode()),
                batch_frame_bytes(count, authenticated=False),
                f"predicted size diverged from the encoder at {count} ops",
            )
            authed = replace(packet, flags=packet.flags | Flags.AUTH)
            self.assertEqual(
                len(authed.encode(auth_key=b"\x00" * 32)),
                batch_frame_bytes(count, authenticated=True),
            )

    def test_per_operation_cost_falls_towards_the_record_size(self):
        one = batch_frame_bytes(1)
        many = batch_frame_bytes(128) / 128
        self.assertLess(many, one / 5)
        self.assertGreater(
            many,
            BATCH_OP_LEN,
            "per-op cost can never fall below the record size; header and tag are amortized, not free",
        )

    def test_empty_batch_is_rejected(self):
        with self.assertRaises(BatchError):
            encode_batch_payload([])

    def test_oversized_batch_is_rejected(self):
        with self.assertRaises(BatchError):
            encode_batch_payload(_ops(MAX_BATCH_OPS + 1))

    def test_truncated_payload_is_rejected(self):
        payload = encode_batch_payload(_ops(4))
        with self.assertRaises(BatchError):
            decode_batch_payload(payload[:-3])

    def test_declared_count_must_match_body_length(self):
        payload = bytearray(encode_batch_payload(_ops(4)))
        payload[2:4] = (9).to_bytes(2, "big")  # claim 9 ops, carry 4
        with self.assertRaises(BatchError):
            decode_batch_payload(bytes(payload))

    def test_unknown_op_kind_is_rejected(self):
        payload = bytearray(encode_batch_payload(_ops(2)))
        payload[4] = 99  # first record's op_kind
        with self.assertRaises(BatchError):
            decode_batch_payload(bytes(payload))

    def test_tick_offset_beyond_window_is_rejected_not_silently_wrapped(self):
        with self.assertRaises(BatchError):
            BatchOp(BatchOpKind.RUN_MACRO, channel_group=0, macro_slot=0, tick_offset=70_000).pack()


class BatchExecutionTests(unittest.TestCase):
    def _run(self, ops, loaded_slots):
        sim = EventSimulator(seed=1)
        warm = sim.add(WarmController())
        sim.add(OpticalLink(latency_ticks=10))
        router = sim.add(CryoRouter4K())

        packets = [
            make_load_macro(
                tile_id=1,
                channel_group=0,
                sequence_id=100 + slot,
                execute_tick=200,
                macro_id=f"X90_slot{slot}",
                targets=[f"Q{slot}"],
                duration_ns=32,
                carrier_hz=5_100_000_000,
                amplitude=0.3,
                phase_deg=0.0,
                macro_slot=slot,
            )
            for slot in loaded_slots
        ]
        packets.append(make_run_batch(tile_id=1, sequence_id=900, execute_tick=400, ops=ops))
        warm.schedule_packets(packets, send_start_tick=0, spacing_ticks=5, link_name="optical_link")
        sim.run()
        return router

    def test_router_expands_a_batch_into_individual_operations(self):
        router = self._run(_ops(4), loaded_slots=[0, 1, 2, 3])
        self.assertEqual(router.metrics["batch_ops_executed"], 4)
        self.assertEqual(router.metrics["batch_ops_blocked"], 0)

    def test_one_unloaded_slot_does_not_drop_the_whole_batch(self):
        router = self._run(_ops(4), loaded_slots=[0, 1, 3])
        self.assertEqual(router.metrics["batch_ops_executed"], 3)
        self.assertEqual(router.metrics["batch_ops_blocked"], 1)

    def test_malformed_batch_payload_blocks_the_whole_packet(self):
        sim = EventSimulator(seed=1)
        warm = sim.add(WarmController())
        sim.add(OpticalLink(latency_ticks=10))
        router = sim.add(CryoRouter4K())

        packet = make_run_batch(tile_id=1, sequence_id=1, execute_tick=400, ops=_ops(4))
        corrupted = replace(packet, payload=packet.payload[:-3])
        warm.schedule_packets([corrupted], send_start_tick=0, spacing_ticks=5, link_name="optical_link")
        sim.run()

        self.assertEqual(router.metrics["batch_ops_executed"], 0)
        blocked = [
            row
            for row in sim.trace
            if row.get("kind") == "packet_execution" and row.get("status") == "blocked"
        ]
        self.assertEqual(len(blocked), 1)
        self.assertEqual(blocked[0]["detail"]["reason"], "batch_decode_failed")


class BatchLinkBudgetTests(unittest.TestCase):
    def test_budget_uses_the_real_batch_frame_not_a_divisor(self):
        result = evaluate_link_budget(256, LinkBudgetConfig(ops_per_packet=16))
        self.assertEqual(result["downlink_frame_bytes"], batch_frame_bytes(16))
        self.assertAlmostEqual(result["downlink_bytes_per_op"], batch_frame_bytes(16) / 16, places=2)
        self.assertGreater(
            result["downlink_bytes_per_op"],
            73 / 16,
            "the old divisor model was optimistic; a batch frame still pays header, CRC and tag once",
        )

    def test_batching_reduces_downlink_but_saturates(self):
        rates = [
            evaluate_link_budget(256, LinkBudgetConfig(ops_per_packet=k))["downlink_bps"]
            for k in (1, 16, 128)
        ]
        self.assertGreater(rates[0], rates[1])
        self.assertGreater(rates[1], rates[2])
        streaming = streaming_baseline_bps(256)["streaming_bps"]
        self.assertLess(
            streaming / rates[2],
            200.0,
            "gain is bounded by the 8-byte op record; an unbounded gain means the frame cost was dropped",
        )

    def test_batching_also_raises_the_scaling_limit(self):
        from coldlinkq import find_scaling_limit, optimistic_power_config

        unbatched = find_scaling_limit(LinkBudgetConfig(ops_per_packet=1), optimistic_power_config())
        batched = find_scaling_limit(LinkBudgetConfig(ops_per_packet=32), optimistic_power_config())
        self.assertGreater(
            batched["max_feasible_qubits"],
            2 * unbatched["max_feasible_qubits"],
            "serdes_mw scales with bits moved, so batching must buy 4 K power headroom too",
        )


if __name__ == "__main__":
    unittest.main()


class SlotEpochHazardTests(unittest.TestCase):
    """The silent-wrong-execution hole found by running the Phase 6 compiler.

    A batch op names a cache SLOT, not a macro. If the slot is re-loaded with a
    DIFFERENT macro between the batch being built and the batch executing, the
    router's only check was "is the slot non-empty" - so it fired the wrong
    pulse, on the right qubit, at the right tick, with every counter clean.
    """

    def _load(self, slot, macro_id, sequence_id, execute_tick):
        return make_load_macro(
            tile_id=1,
            channel_group=0,
            sequence_id=sequence_id,
            execute_tick=execute_tick,
            macro_id=macro_id,
            targets=["Q0"],
            duration_ns=32,
            carrier_hz=5_100_000_000,
            amplitude=0.3,
            phase_deg=0.0,
            macro_slot=slot,
        )

    def _run(self, batch_epoch):
        from coldlinkq import EventSimulator, OpticalLink, WarmController, CryoRouter4K

        sim = EventSimulator(seed=1)
        warm = sim.add(WarmController())
        sim.add(OpticalLink(latency_ticks=10))
        router = sim.add(CryoRouter4K())

        op = BatchOp(
            kind=BatchOpKind.RUN_MACRO,
            channel_group=0,
            macro_slot=0,
            tick_offset=0,
            slot_epoch=batch_epoch,
        )
        packets = [
            self._load(0, "X90_correct", 1, 100),
            # Slot 0 is re-loaded with a different pulse BEFORE the batch runs.
            self._load(0, "Y180_WRONG", 2, 200),
            make_run_batch(tile_id=1, sequence_id=900, execute_tick=300, ops=[op]),
        ]
        warm.schedule_packets(packets, send_start_tick=0, spacing_ticks=5, link_name="optical_link")
        sim.run()
        return router

    def test_stale_slot_reference_is_blocked_not_executed(self):
        # Batch was compiled against epoch 1; the reload advanced the slot to 2.
        router = self._run(batch_epoch=1)
        self.assertEqual(router.metrics["batch_ops_executed"], 0)
        self.assertEqual(router.metrics["batch_ops_stale_slot"], 1)
        self.assertEqual(router.metrics["batch_ops_blocked"], 1)

    def test_current_epoch_still_executes(self):
        router = self._run(batch_epoch=2)
        self.assertEqual(router.metrics["batch_ops_executed"], 1)
        self.assertEqual(router.metrics["batch_ops_stale_slot"], 0)

    def test_unchecked_epoch_executes_but_is_counted_separately(self):
        """This is the OLD behaviour - the wrong pulse fires. It must not be silent."""

        router = self._run(batch_epoch=0)
        self.assertEqual(router.metrics["batch_ops_executed"], 1)
        self.assertEqual(
            router.metrics["batch_ops_epoch_unchecked"],
            1,
            "an unchecked stream must be distinguishable from a verified one in the metrics",
        )
        self.assertEqual(router.metrics["batch_ops_stale_slot"], 0)

    def test_epoch_costs_zero_extra_wire_bytes(self):
        plain = BatchOp(BatchOpKind.RUN_MACRO, 0, 0, 0)
        epoched = BatchOp(BatchOpKind.RUN_MACRO, 0, 0, 0, slot_epoch=7)
        self.assertEqual(len(plain.pack()), len(epoched.pack()))
        self.assertEqual(len(epoched.pack()), BATCH_OP_LEN)

    def test_epoch_survives_a_real_frame_round_trip(self):
        ops = [BatchOp(BatchOpKind.RUN_MACRO, 1, 2, 3, slot_epoch=200)]
        packet = make_run_batch(tile_id=1, sequence_id=1, execute_tick=10, ops=ops)
        decoded = decode_batch_payload(decode_frame(packet.encode()).packet.payload)
        self.assertEqual(decoded[0].slot_epoch, 200)

    def test_epoch_counter_skips_the_unchecked_sentinel_on_wrap(self):
        from coldlinkq import SLOT_EPOCH_MODULUS, SLOT_EPOCH_UNCHECKED, next_slot_epoch

        self.assertEqual(next_slot_epoch(SLOT_EPOCH_MODULUS - 1), 1)
        self.assertNotEqual(next_slot_epoch(SLOT_EPOCH_MODULUS - 1), SLOT_EPOCH_UNCHECKED)

    def test_epoch_out_of_range_is_rejected(self):
        with self.assertRaises(BatchError):
            BatchOp(BatchOpKind.RUN_MACRO, 0, 0, 0, slot_epoch=256).pack()
