# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 6 compiler tests.

Several of these exist specifically to assert that the compiler DETECTS a
problem: an unschedulable circuit, a cache too small to hold a batch's working
set, packets that cannot arrive before their own deadline, a makespan past a
stated budget. A compiler that can only report success is not checking anything.
"""

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (  # noqa: E402
    MAX_BATCH_OPS,
    CalibrationError,
    CompilerConfig,
    CompilerError,
    Opcode,
    RouterResourceConfig,
    SchedulingError,
    WaveformRouterModel,
    compare_emission,
    compile_circuit,
    decode_batch_payload,
    decode_frame,
    default_compiler_config,
    default_crosstalk_matrix,
    gate,
    ghz_circuit,
    linear_chip_calibration,
    run_on_simulator,
    small_demo_circuit,
    syndrome_round_circuit,
    write_compiler_artifacts,
)


CALIBRATION = linear_chip_calibration(16, drive_lines=3, readout_lanes=2)
CROSSTALK = default_crosstalk_matrix(16)


def _config(**overrides):
    return default_compiler_config(**overrides)


def _compile(gates, config=None, calibration=None):
    return compile_circuit(
        gates,
        calibration or CALIBRATION,
        config or _config(),
        crosstalk=CROSSTALK,
    )


class CircuitInputTests(unittest.TestCase):
    def test_unknown_gate_name_is_rejected(self):
        with self.assertRaises(CalibrationError):
            _compile([gate("H", "Q0")])

    def test_uncalibrated_qubit_is_rejected(self):
        with self.assertRaises(CalibrationError):
            _compile([gate("X90", "Q99")])

    def test_wrong_arity_is_rejected(self):
        with self.assertRaises(CalibrationError):
            _compile([gate("CZ", "Q0")])
        with self.assertRaises(CalibrationError):
            _compile([gate("X90", "Q0", "Q1")])

    def test_a_gate_cannot_target_the_same_qubit_twice(self):
        with self.assertRaises(CalibrationError):
            _compile([gate("CZ", "Q0", "Q0")])


class SchedulingTests(unittest.TestCase):
    def test_no_layer_ever_touches_a_qubit_twice(self):
        program = _compile(syndrome_round_circuit(3))
        by_layer = {}
        for op in program.operations:
            by_layer.setdefault(op.layer, []).append(op)
        for layer, ops in by_layer.items():
            targets = [q for op in ops for q in op.macro.targets]
            self.assertEqual(
                len(targets),
                len(set(targets)),
                f"layer {layer} schedules two operations on the same qubit: {sorted(targets)}",
            )

    def test_emitted_schedule_always_passes_the_router_model(self):
        # The contract from doc 05: the compiler must never hand the router a
        # schedule the router model rejects.
        for gates in (small_demo_circuit(), ghz_circuit(16), syndrome_round_circuit(4)):
            program = _compile(gates)
            model = WaveformRouterModel(_config().resources, crosstalk=CROSSTALK)
            report = model.validate(op.to_macro_operation() for op in program.operations)
            self.assertTrue(report.valid, f"re-validation failed: {[c.detail for c in report.conflicts]}")
            self.assertTrue(program.validation.valid)
            self.assertTrue(program.feasible)

    def test_scarce_waveform_generators_serialize_the_circuit(self):
        wide = _compile(small_demo_circuit(), _config(waveform_generators=6))
        narrow = _compile(small_demo_circuit(), _config(waveform_generators=1, drive_lines=1))
        self.assertEqual(narrow.metrics["max_parallel_drive_ops"], 1)
        self.assertGreater(wide.metrics["max_parallel_drive_ops"], 1)
        self.assertGreater(
            narrow.metrics["layer_count"],
            wide.metrics["layer_count"],
            "one generator must cost layers; equal layer counts mean the capacity check is inert",
        )
        self.assertTrue(narrow.validation.valid)

    def test_frequency_crowding_serializes_gates_resources_would_allow(self):
        # Same gates, same resources, same qubits - only the frequency plan
        # changes. Four qubits 5 MHz apart on one drive line cannot be driven
        # together under a 20 MHz guard band.
        gates = [gate("X90", f"Q{i}") for i in range(4)]
        config = CompilerConfig(
            resources=RouterResourceConfig(waveform_generators=4, drive_lines=1, readout_lanes=1)
        )
        crosstalk = default_crosstalk_matrix(4)
        roomy = compile_circuit(
            gates,
            linear_chip_calibration(4, drive_lines=1, drive_spacing_hz=60_000_000),
            config,
            crosstalk=crosstalk,
        )
        crowded = compile_circuit(
            gates,
            linear_chip_calibration(4, drive_lines=1, drive_spacing_hz=5_000_000),
            config,
            crosstalk=crosstalk,
        )
        self.assertEqual(roomy.metrics["layer_count"], 1)
        self.assertEqual(crowded.metrics["layer_count"], 4)
        self.assertTrue(crowded.validation.valid)

    def test_a_circuit_that_cannot_be_scheduled_at_all_is_rejected(self):
        # A router with zero readout lanes cannot measure. Serialization repairs
        # contention; it cannot repair a resource that does not exist.
        config = CompilerConfig(
            resources=RouterResourceConfig(waveform_generators=4, drive_lines=2, readout_lanes=0)
        )
        with self.assertRaises(SchedulingError):
            compile_circuit(small_demo_circuit(), CALIBRATION, config)

    def test_layers_never_overlap_in_time(self):
        program = _compile(ghz_circuit(8))
        spans = {}
        for op in program.operations:
            start, end = spans.get(op.layer, (op.start_tick, op.end_tick))
            spans[op.layer] = (min(start, op.start_tick), max(end, op.end_tick))
        ordered = [spans[layer] for layer in sorted(spans)]
        for (_, prev_end), (next_start, _) in zip(ordered, ordered[1:]):
            self.assertLessEqual(prev_end, next_start)


class MacroCacheTests(unittest.TestCase):
    def test_repeated_rounds_hit_the_cache(self):
        program = _compile(syndrome_round_circuit(4), _config(macro_cache_size=32))
        cache = program.metrics["macro_cache"]
        self.assertEqual(cache["reloads"], 0)
        self.assertEqual(cache["evictions"], 0)
        self.assertGreater(cache["hit_rate"], 0.5)
        self.assertAlmostEqual(cache["hit_rate"], cache["hits"] / cache["requests"])

    def test_ghz_has_no_macro_reuse_and_the_metric_says_so(self):
        # Every CNOT in a GHZ chain is a different pair and every measurement a
        # different qubit, so there is nothing to cache. A hit rate above zero
        # here would mean the cache key is collapsing distinct pulses.
        program = _compile(ghz_circuit(16))
        self.assertEqual(program.metrics["macro_cache"]["hits"], 0)
        self.assertEqual(
            program.metrics["macro_cache"]["distinct_macros"],
            program.metrics["operation_count"],
        )

    def test_load_macro_packet_count_equals_cache_misses(self):
        program = _compile(syndrome_round_circuit(3), _config(macro_cache_size=4))
        self.assertEqual(
            program.metrics["packets_by_opcode"].get(Opcode.LOAD_MACRO.name, 0),
            program.metrics["macro_cache"]["misses"],
        )

    def test_a_cache_that_is_too_small_thrashes_and_the_compiler_reports_it(self):
        gates = syndrome_round_circuit(3)
        roomy = _compile(gates, _config(macro_cache_size=32))
        tiny = _compile(gates, _config(macro_cache_size=2))
        self.assertEqual(roomy.metrics["macro_cache"]["reloads"], 0)
        self.assertGreater(tiny.metrics["macro_cache"]["reloads"], 0)
        self.assertLess(tiny.metrics["macro_cache"]["hit_rate"], roomy.metrics["macro_cache"]["hit_rate"])
        self.assertGreater(
            tiny.metrics["packets_by_opcode"][Opcode.LOAD_MACRO.name],
            roomy.metrics["packets_by_opcode"][Opcode.LOAD_MACRO.name],
            "thrashing must cost real re-LOAD packets on the wire, not just a counter",
        )


class EmissionTests(unittest.TestCase):
    def test_every_packet_is_a_real_decodable_frame(self):
        program = _compile(syndrome_round_circuit(2))
        total = 0
        for packet in program.packets:
            frame = packet.encode()
            total += len(frame)
            decoded = decode_frame(frame)
            self.assertEqual(decoded.packet.opcode, packet.opcode)
            if packet.opcode == Opcode.RUN_BATCH:
                self.assertTrue(decode_batch_payload(decoded.packet.payload))
        self.assertEqual(total, program.metrics["total_wire_bytes"])
        self.assertGreater(program.metrics["total_wire_bytes_authenticated"], total)

    def test_sequence_ids_are_unique(self):
        program = _compile(syndrome_round_circuit(2))
        ids = [packet.sequence_id for packet in program.packets]
        self.assertEqual(len(ids), len(set(ids)), "duplicate sequence ids trip the router's replay window")

    def test_unbatched_mode_emits_one_packet_per_operation(self):
        program = _compile(small_demo_circuit(), _config(ops_per_packet=1))
        by_opcode = program.metrics["packets_by_opcode"]
        self.assertNotIn(Opcode.RUN_BATCH.name, by_opcode)
        self.assertEqual(
            by_opcode.get(Opcode.RUN_MACRO.name, 0) + by_opcode.get(Opcode.MEASURE.name, 0),
            program.metrics["operation_count"],
        )

    def test_every_slot_is_loaded_before_the_batch_that_references_it(self):
        program = _compile(syndrome_round_circuit(3), _config(macro_cache_size=4, ops_per_packet=8))
        loaded_at = {}
        for packet in program.packets:
            if packet.opcode == Opcode.LOAD_MACRO:
                loaded_at[int(packet.payload_json["macro_slot"])] = packet.execute_tick
            elif packet.opcode == Opcode.RUN_BATCH:
                for op in decode_batch_payload(packet.payload):
                    self.assertIn(op.macro_slot, loaded_at, "batch references a never-loaded slot")
                    self.assertLess(
                        loaded_at[op.macro_slot],
                        packet.execute_tick,
                        "a LOAD_MACRO must execute strictly before the batch that uses its slot",
                    )

    def test_batch_size_beyond_the_protocol_limit_is_rejected(self):
        with self.assertRaises(CompilerError):
            _compile(small_demo_circuit(), _config(ops_per_packet=MAX_BATCH_OPS + 1))
        with self.assertRaises(CompilerError):
            _compile(small_demo_circuit(), _config(ops_per_packet=0))

    def test_batching_compresses_the_same_circuit_but_not_without_bound(self):
        rows = compare_emission(
            ghz_circuit(16), CALIBRATION, _config(), ops_per_packet_values=(1, 4, 16), crosstalk=CROSSTALK
        )["rows"]
        unbatched, mid, batched = rows
        self.assertEqual(unbatched["compression_vs_unbatched_execution"], 1.0)
        self.assertGreater(batched["compression_vs_unbatched_execution"], mid["compression_vs_unbatched_execution"])
        self.assertLess(
            batched["compression_vs_unbatched_execution"],
            16.0,
            "a 16-op batch still pays header, preamble and CRC once; a 16x ratio means that cost was dropped",
        )
        self.assertLess(
            batched["compression_vs_unbatched_total"],
            batched["compression_vs_unbatched_execution"],
            "LOAD_MACRO traffic does not shrink, so the total ratio must be the smaller number",
        )
        self.assertGreater(batched["compression_vs_unbatched_total"], 1.0)


class TimingRiskTests(unittest.TestCase):
    def test_packets_that_cannot_arrive_in_time_are_reported(self):
        fine = _compile(small_demo_circuit(), _config(link_latency_ticks=50))
        doomed = _compile(small_demo_circuit(), _config(link_latency_ticks=1_000_000))
        self.assertEqual(fine.metrics["late_packets"], 0)
        self.assertTrue(fine.feasible)
        self.assertEqual(doomed.metrics["late_packets"], doomed.metrics["total_packets"])
        self.assertFalse(doomed.feasible)
        self.assertIn("late_packet", doomed.metrics["diagnostics_by_kind"])

    def test_a_makespan_past_the_stated_budget_is_reported(self):
        program = _compile(ghz_circuit(8), _config(max_makespan_ticks=100))
        self.assertIn("makespan_over_deadline", program.metrics["diagnostics_by_kind"])
        self.assertFalse(program.feasible)
        generous = _compile(ghz_circuit(8), _config(max_makespan_ticks=10_000_000))
        self.assertNotIn("makespan_over_deadline", generous.metrics["diagnostics_by_kind"])
        self.assertTrue(generous.feasible)


class EndToEndSimulatorTests(unittest.TestCase):
    def test_ghz16_executes_on_the_real_router_exactly_as_compiled(self):
        config = _config()
        program = _compile(ghz_circuit(16), config)
        outcome = run_on_simulator(program, config)
        self.assertEqual(outcome.router_metrics["packets_rejected"], 0)
        self.assertEqual(outcome.router_metrics["missed_deadlines"], 0)
        self.assertEqual(outcome.router_metrics["packets_accepted"], len(program.packets))
        self.assertEqual(outcome.verification["matched"], program.metrics["operation_count"])
        self.assertEqual(outcome.verification["mismatches"], [])
        self.assertTrue(outcome.matches_intent)

    def test_batched_syndrome_rounds_expand_to_every_operation(self):
        config = _config(ops_per_packet=16)
        program = _compile(syndrome_round_circuit(4), config)
        outcome = run_on_simulator(program, config)
        self.assertEqual(
            outcome.router_metrics["batch_ops_executed"], program.metrics["operation_count"]
        )
        self.assertEqual(outcome.router_metrics["batch_ops_blocked"], 0)
        self.assertTrue(outcome.matches_intent)

    def test_unbatched_and_batched_execute_the_same_operations(self):
        results = {}
        for ops_per_packet in (1, 16):
            config = _config(ops_per_packet=ops_per_packet)
            program = _compile(small_demo_circuit(), config)
            outcome = run_on_simulator(program, config)
            self.assertTrue(outcome.matches_intent)
            results[ops_per_packet] = sorted(
                (e.macro_id, e.kind) for e in program.expected_executions
            )
        self.assertEqual(results[1], results[16])

    def test_cache_pressure_without_the_guard_is_now_BLOCKED_not_mis_executed(self):
        """The original finding, and the protocol fix that closed it.

        A RUN_BATCH operation names a cache SLOT, and the router originally only
        checked that the slot was non-empty. Evicting a slot an open batch still
        referenced therefore ran the WRONG pulse while every router counter
        reported success: this exact configuration measured 30 mismatched ops
        with ``router_blocked_ops == 0``.

        ``BatchOp.slot_epoch`` (a per-slot generation counter occupying the byte
        that used to be ``reserved``, so zero extra wire bytes) turned those 30
        silent mis-executions into 30 explicit refusals. The compiler-side guard
        is still the right thing to run - being blocked is not being correct -
        but the failure is now loud instead of plausible.
        """

        config = _config(macro_cache_size=2, ops_per_packet=8, split_batches_on_cache_pressure=False)
        program = compile_circuit(syndrome_round_circuit(2), CALIBRATION, config, crosstalk=CROSSTALK)
        outcome = run_on_simulator(program, config)

        # The compiler still detects and reports the hazard at compile time.
        self.assertGreater(program.metrics["diagnostics_by_kind"].get("cache_hazard", 0), 0)
        self.assertFalse(program.feasible)

        # The router now refuses the stale references instead of firing them.
        self.assertGreater(outcome.router_metrics["batch_ops_stale_slot"], 0)
        self.assertEqual(
            outcome.router_metrics["batch_ops_blocked"],
            outcome.router_metrics["batch_ops_stale_slot"],
            "every blocked op in this scenario should be blocked for a stale epoch",
        )
        self.assertEqual(
            len(outcome.verification["mismatches"]),
            0,
            "a blocked op cannot execute the wrong macro - that was the whole hazard",
        )
        # Still not a success: the program did not run. It just fails honestly.
        self.assertFalse(outcome.matches_intent)

    def test_the_epoch_is_what_closes_the_hole(self):
        """Negative control: strip the epochs and the silent mis-execution returns.

        Without this, the test above could pass because the compiler stopped
        producing the hazard rather than because the router started catching it.
        """

        from dataclasses import replace as dc_replace

        from coldlinkq import SLOT_EPOCH_UNCHECKED, Opcode, decode_batch_payload, encode_batch_payload

        config = _config(macro_cache_size=2, ops_per_packet=8, split_batches_on_cache_pressure=False)
        program = compile_circuit(syndrome_round_circuit(2), CALIBRATION, config, crosstalk=CROSSTALK)

        stripped = []
        for packet in program.packets:
            if packet.opcode is Opcode.RUN_BATCH:
                ops = [
                    dc_replace(op, slot_epoch=SLOT_EPOCH_UNCHECKED)
                    for op in decode_batch_payload(packet.payload)
                ]
                packet = dc_replace(packet, payload=encode_batch_payload(ops))
            stripped.append(packet)

        outcome = run_on_simulator(dc_replace(program, packets=tuple(stripped)), config)

        self.assertEqual(outcome.router_metrics["batch_ops_stale_slot"], 0)
        self.assertGreater(
            outcome.router_metrics["batch_ops_epoch_unchecked"],
            0,
            "an unchecked stream must still be visible in the metrics",
        )
        self.assertGreater(
            len(outcome.verification["mismatches"]),
            0,
            "with epochs stripped the original silent mis-execution must reappear",
        )

    def test_the_guard_removes_the_hazard_on_the_identical_circuit(self):
        config = _config(macro_cache_size=2, ops_per_packet=8, split_batches_on_cache_pressure=True)
        program = compile_circuit(syndrome_round_circuit(2), CALIBRATION, config, crosstalk=CROSSTALK)
        outcome = run_on_simulator(program, config)

        self.assertEqual(program.metrics["diagnostics_by_kind"].get("cache_hazard", 0), 0)
        self.assertGreater(
            program.metrics["batches_split_for_cache"],
            0,
            "with a 2-slot cache the guard must actually fire; zero splits means it is not being tested",
        )
        self.assertEqual(outcome.verification["mismatches"], [])
        self.assertTrue(outcome.matches_intent)


class ArtifactTests(unittest.TestCase):
    def test_artifacts_are_written_and_carry_the_measured_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "phase6"
            result = write_compiler_artifacts(run_dir)
            self.assertTrue((run_dir / "metrics.json").exists())
            self.assertTrue((run_dir / "summary.md").exists())

            loaded = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(len(loaded["circuits"]), 3)
            for circuit in loaded["circuits"]:
                self.assertTrue(circuit["simulate"]["matches_intent"], circuit["name"])

            study = loaded["cache_pressure_study"]
            self.assertEqual(study["guarded"]["cache_hazards"], 0)
            self.assertGreater(study["unguarded"]["cache_hazards"], 0)
            self.assertFalse(study["unguarded"]["matches_intent"])

            summary = (run_dir / "summary.md").read_text(encoding="utf-8")
            self.assertIn("Batched vs unbatched", summary)
            self.assertIn("Claim boundary", summary)
            self.assertIn(str(result["circuits"][1]["compile"]["metrics"]["total_wire_bytes"]), summary)


if __name__ == "__main__":
    unittest.main()
