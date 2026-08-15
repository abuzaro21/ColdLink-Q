# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Tests for the Phase 5 readout DSP and calibration loop.

The module under test is a Monte Carlo simulator, and a Monte Carlo simulator
can be self-consistently wrong: sample from the wrong distribution and then
measure the wrong distribution, and every internal check agrees. The load-
bearing test here is therefore `AnalyticCrossCheckTests`, which compares the
sampled fidelity against a closed form derived from `math.erfc` with no sampling
anywhere in it. That is an independent recompute, in the same sense `budget.py`
uses the term.

The calibration loop gets the second half of the attention, because a loop that
always reports success measures nothing. Every one of its four statuses is
exercised, including the two that are failures.
"""

from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from dataclasses import fields
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq.protocol import decode_frame  # noqa: E402
from coldlinkq.readout import (  # noqa: E402
    CALIBRATION_STATUSES,
    NO_DRIFT,
    READOUT_PROVENANCE,
    CalibrationConfig,
    Discriminator,
    DriftConfig,
    IQPoint,
    MultiplexConfig,
    ReadoutConfig,
    analytic_assignment_fidelity,
    calibration_set_param_packets,
    classify_shots,
    compression_report,
    crowding_scores,
    effective_sigma,
    estimate_discriminator,
    example_poor_snr_config,
    example_readout_config,
    example_oversize_drift,
    example_recoverable_drift,
    example_unrecoverable_drift,
    fidelity_standard_error,
    ideal_discriminator,
    measure_fidelity,
    multiplexed_readout,
    quantize,
    run_calibration_loop,
    simulate_shots,
    tone_frequencies,
    write_readout_artifacts,
)

# Un-drifted, un-quantized, no label-flip floor: the exact regime in which the
# closed form is valid. `adc_bits=0` is the quantizer's documented kill switch.
CLEAN = ReadoutConfig(
    cloud_separation=2.0,
    sigma_ground=0.4,
    sigma_excited=0.4,
    amplifier_noise_sigma=0.0,
    adc_bits=0,
    prepared_state_error_rate=0.0,
)


class AnalyticCrossCheckTests(unittest.TestCase):
    """Sampled fidelity against a closed form that does no sampling."""

    def test_monte_carlo_matches_the_closed_form_within_its_own_error_bar(self):
        shots = 20000
        report = measure_fidelity(CLEAN, shots, seed=4242)
        analytic = analytic_assignment_fidelity(
            CLEAN.cloud_separation,
            effective_sigma(CLEAN, 0),
            effective_sigma(CLEAN, 1),
        )
        self.assertIsNotNone(report.assignment_fidelity)
        standard_error = fidelity_standard_error(report)
        self.assertIsNotNone(standard_error)
        gap = abs(report.assignment_fidelity - analytic["assignment_fidelity"])
        # 4 sigma. Tight enough that a wrong sampling distribution fails it;
        # loose enough that it is not a flake at one fixed seed.
        self.assertLess(
            gap,
            4.0 * standard_error,
            f"measured {report.assignment_fidelity:.5f} vs analytic "
            f"{analytic['assignment_fidelity']:.5f}, gap {gap:.5f} > 4 SE {4 * standard_error:.5f}",
        )

    def test_the_cross_check_is_capable_of_failing(self):
        """Negative control: a WRONG closed form must be rejected.

        Without this, the test above proves only that two numbers were compared,
        not that the comparison discriminates.
        """

        shots = 20000
        report = measure_fidelity(CLEAN, shots, seed=4242)
        wrong = analytic_assignment_fidelity(
            CLEAN.cloud_separation * 0.6,  # a 40% error in the geometry
            effective_sigma(CLEAN, 0),
            effective_sigma(CLEAN, 1),
        )
        standard_error = fidelity_standard_error(report)
        gap = abs(report.assignment_fidelity - wrong["assignment_fidelity"])
        self.assertGreater(gap, 4.0 * standard_error)

    def test_wider_clouds_lower_fidelity_in_both_the_model_and_the_closed_form(self):
        tight = analytic_assignment_fidelity(2.0, 0.3, 0.3)["assignment_fidelity"]
        loose = analytic_assignment_fidelity(2.0, 0.9, 0.9)["assignment_fidelity"]
        self.assertGreater(tight, loose)
        tight_config = ReadoutConfig(
            cloud_separation=2.0, sigma_ground=0.3, sigma_excited=0.3,
            amplifier_noise_sigma=0.0, adc_bits=0,
        )
        loose_config = ReadoutConfig(
            cloud_separation=2.0, sigma_ground=0.9, sigma_excited=0.9,
            amplifier_noise_sigma=0.0, adc_bits=0,
        )
        self.assertGreater(
            measure_fidelity(tight_config, 4000, seed=11).assignment_fidelity,
            measure_fidelity(loose_config, 4000, seed=11).assignment_fidelity,
        )

    def test_zero_separation_is_a_coin_flip_not_an_error(self):
        result = analytic_assignment_fidelity(0.0, 0.4, 0.4)
        self.assertAlmostEqual(result["assignment_fidelity"], 0.5, places=9)

    def test_negative_separation_is_rejected(self):
        with self.assertRaises(ValueError):
            analytic_assignment_fidelity(-1.0, 0.4, 0.4)


class ClassificationTests(unittest.TestCase):
    def test_a_missing_prepared_state_yields_None_not_a_perfect_score(self):
        """One-state batches are the inconclusive-read-as-pass trap."""

        shots = simulate_shots(CLEAN, 200, seed=1, prepared_sequence=[0] * 200)
        report = classify_shots(ideal_discriminator(CLEAN), shots)
        self.assertFalse(report.sufficient)
        self.assertIsNone(report.assignment_fidelity)
        self.assertIsNone(report.error_rate_excited)

    def test_confusion_matrix_sums_to_the_shot_count(self):
        shots = simulate_shots(CLEAN, 500, seed=2)
        report = classify_shots(ideal_discriminator(CLEAN), shots)
        total = sum(sum(row) for row in report.confusion)
        self.assertEqual(total, report.shots)
        self.assertEqual(total, 500)
        self.assertEqual(sum(report.confusion[0]), report.prepared_counts[0])
        self.assertEqual(sum(report.confusion[1]), report.prepared_counts[1])

    def test_a_deliberately_inverted_discriminator_scores_badly(self):
        """Guards against a classifier that cannot distinguish good from bad."""

        ground, excited = IQPoint(1.0, 0.0), IQPoint(3.0, 0.0)
        good = Discriminator(ground_center=ground, excited_center=excited, confidence_sigma=0.4)
        inverted = Discriminator(ground_center=excited, excited_center=ground, confidence_sigma=0.4)
        shots = simulate_shots(CLEAN, 2000, seed=3)
        self.assertGreater(classify_shots(good, shots).assignment_fidelity, 0.95)
        self.assertLess(classify_shots(inverted, shots).assignment_fidelity, 0.05)

    def test_identical_centroids_are_refused(self):
        with self.assertRaises(ValueError):
            Discriminator(
                ground_center=IQPoint(1.0, 1.0),
                excited_center=IQPoint(1.0, 1.0),
                confidence_sigma=0.4,
            )

    def test_simulation_is_deterministic_for_a_fixed_seed(self):
        first = simulate_shots(CLEAN, 300, seed=99)
        second = simulate_shots(CLEAN, 300, seed=99)
        self.assertEqual([(s.i, s.q, s.prepared) for s in first],
                         [(s.i, s.q, s.prepared) for s in second])
        third = simulate_shots(CLEAN, 300, seed=100)
        self.assertNotEqual([(s.i, s.q) for s in first], [(s.i, s.q) for s in third])

    def test_prepared_state_error_rate_puts_a_floor_under_the_error(self):
        """A label-flip floor is not recoverable by any discriminator."""

        flipped = ReadoutConfig(
            cloud_separation=6.0, sigma_ground=0.2, sigma_excited=0.2,
            amplifier_noise_sigma=0.0, adc_bits=0, prepared_state_error_rate=0.10,
        )
        report = measure_fidelity(flipped, 4000, seed=7)
        # Separation/sigma of 30 makes the discrimination error negligible, so
        # essentially all remaining error is the injected floor.
        self.assertLess(report.assignment_fidelity, 0.95)
        self.assertGreater(report.assignment_fidelity, 0.85)


class QuantizerTests(unittest.TestCase):
    def test_zero_bits_passes_through_untouched(self):
        config = ReadoutConfig(adc_bits=0)
        value, clipped = quantize(123.456, config)
        self.assertEqual(value, 123.456)
        self.assertFalse(clipped)

    def test_out_of_range_saturates_and_reports_it(self):
        config = ReadoutConfig(adc_bits=10, adc_full_scale=4.0)
        high, clipped_high = quantize(99.0, config)
        low, clipped_low = quantize(-99.0, config)
        self.assertTrue(clipped_high)
        self.assertTrue(clipped_low)
        self.assertLessEqual(high, 4.0)
        self.assertGreaterEqual(low, -4.0)

    def test_quantization_error_is_within_half_a_step(self):
        config = ReadoutConfig(adc_bits=8, adc_full_scale=4.0)
        step = 2.0 * 4.0 / 2 ** 8
        for raw in (0.0, 0.31, -1.77, 3.99):
            value, clipped = quantize(raw, config)
            self.assertFalse(clipped)
            self.assertLessEqual(abs(value - raw), step / 2 + 1e-12)

    def test_full_scale_must_be_positive_when_the_adc_is_on(self):
        with self.assertRaises(ValueError):
            quantize(1.0, ReadoutConfig(adc_bits=8, adc_full_scale=0.0))


class DiscriminatorEstimationTests(unittest.TestCase):
    def test_too_few_shots_of_one_state_returns_None(self):
        shots = simulate_shots(CLEAN, 40, seed=5, prepared_sequence=[0] * 39 + [1])
        self.assertIsNone(estimate_discriminator(shots))

    def test_an_estimate_from_clean_shots_lands_near_the_true_centres(self):
        shots = simulate_shots(CLEAN, 4000, seed=6)
        estimated = estimate_discriminator(shots)
        self.assertIsNotNone(estimated)
        ideal = ideal_discriminator(CLEAN)
        self.assertLess(estimated.ground_center.distance_to(ideal.ground_center), 0.05)
        self.assertLess(estimated.excited_center.distance_to(ideal.excited_center), 0.05)

    def test_empty_input_returns_None(self):
        self.assertIsNone(estimate_discriminator([]))


class CalibrationLoopTests(unittest.TestCase):
    """All four statuses, including both failures."""

    def test_status_is_always_one_of_the_declared_statuses(self):
        for drift in (None, example_recoverable_drift(), example_unrecoverable_drift()):
            outcome = run_calibration_loop(example_readout_config(), drift)
            self.assertIn(outcome.status, CALIBRATION_STATUSES)

    def test_no_drift_does_not_trigger_and_applies_nothing(self):
        outcome = run_calibration_loop(example_readout_config(), NO_DRIFT)
        self.assertEqual(outcome.status, "nominal")
        self.assertFalse(outcome.triggered)
        self.assertEqual(outcome.applied_updates, 0)
        self.assertEqual(outcome.set_param_packets, 0)

    def test_gain_and_phase_drift_is_recovered_by_recentring(self):
        outcome = run_calibration_loop(example_readout_config(), example_recoverable_drift())
        self.assertTrue(outcome.triggered)
        self.assertEqual(outcome.status, "recovered", outcome.reason)
        self.assertGreater(outcome.applied_updates, 0)
        self.assertGreater(outcome.recovered_fidelity, outcome.degraded_fidelity)
        self.assertGreater(outcome.set_param_packets, 0)

    def test_lost_snr_is_reported_as_failed_not_recovered(self):
        """Width growth destroys separation-to-noise; recentring cannot undo it."""

        outcome = run_calibration_loop(example_readout_config(), example_unrecoverable_drift())
        self.assertTrue(outcome.triggered)
        self.assertEqual(outcome.status, "failed", outcome.reason)

    def test_an_oversize_but_physically_recoverable_drift_is_refused_by_default(self):
        """Policy limit, not a physics limit - and the two must stay separable.

        `example_oversize_drift` is the SAME kind of drift as the recoverable
        one, only larger. It fails at the default bound and succeeds when the
        bound is lifted; `example_unrecoverable_drift` fails either way. If
        lifting the bound rescued both, the bound would be masking an SNR loss.
        """

        config = example_readout_config()
        strict = run_calibration_loop(config, example_oversize_drift())
        self.assertEqual(strict.status, "failed", strict.reason)
        self.assertTrue(strict.rejected_updates)

        lifted = run_calibration_loop(
            config, example_oversize_drift(), CalibrationConfig(max_centroid_shift=10.0)
        )
        self.assertEqual(lifted.status, "recovered", lifted.reason)

        still_broken = run_calibration_loop(
            config, example_unrecoverable_drift(), CalibrationConfig(max_centroid_shift=10.0)
        )
        self.assertEqual(still_broken.status, "failed", still_broken.reason)
        self.assertFalse(still_broken.rejected_updates)

    def test_the_default_recoverable_example_fits_inside_the_default_bound(self):
        """Regression pin. The shipped defaults must not contradict each other:
        the module's own recoverable example previously needed a 1.78 a.u. move
        against a 1.50 a.u. bound, making `recovered` unreachable out of the box.
        """

        outcome = run_calibration_loop(example_readout_config(), example_recoverable_drift())
        self.assertEqual(outcome.rejected_updates, ())
        self.assertEqual(outcome.status, "recovered", outcome.reason)

    def test_a_correction_beyond_the_safety_bound_is_refused_entirely(self):
        """The bound must refuse, not scale down. A partial application of a
        correction that was ruled unsafe is still an unsafe correction."""

        outcome = run_calibration_loop(
            example_readout_config(),
            example_recoverable_drift(),
            CalibrationConfig(max_centroid_shift=1e-6),
        )
        self.assertEqual(outcome.status, "failed", outcome.reason)
        self.assertEqual(outcome.applied_updates, 0)
        self.assertEqual(outcome.set_param_packets, 0)
        self.assertTrue(outcome.rejected_updates)
        self.assertIn("refused", outcome.rejected_updates[0])

    def test_a_generous_bound_permits_the_same_correction(self):
        """Positive control for the test above: the refusal must be caused by
        the bound and not by something else about the run."""

        outcome = run_calibration_loop(
            example_readout_config(),
            example_recoverable_drift(),
            CalibrationConfig(max_centroid_shift=10.0),
        )
        self.assertGreater(outcome.applied_updates, 0)

    def test_a_monitor_window_with_one_prepared_state_is_inconclusive(self):
        outcome = run_calibration_loop(
            example_readout_config(), example_recoverable_drift(), monitor_shots=1
        )
        self.assertEqual(outcome.status, "inconclusive")
        self.assertFalse(outcome.triggered)
        self.assertIsNone(outcome.degraded_fidelity)

    def test_poor_snr_alone_cannot_be_calibrated_away(self):
        outcome = run_calibration_loop(example_poor_snr_config(), NO_DRIFT)
        self.assertNotEqual(outcome.status, "recovered")

    def test_recovery_is_significance_tested_against_the_measurement_resolution(self):
        outcome = run_calibration_loop(example_readout_config(), example_recoverable_drift())
        self.assertIsNotNone(outcome.resolution_limit)
        self.assertGreater(
            outcome.recovered_fidelity - outcome.degraded_fidelity,
            outcome.resolution_limit,
        )

    def test_the_loop_is_deterministic(self):
        first = run_calibration_loop(example_readout_config(), example_recoverable_drift())
        second = run_calibration_loop(example_readout_config(), example_recoverable_drift())
        self.assertEqual(first.status, second.status)
        self.assertEqual(first.recovered_fidelity, second.recovered_fidelity)

    def test_emitted_calibration_packets_are_real_decodable_opqcp_packets(self):
        """The loop reports a byte count; those bytes have to be a valid packet."""

        packets = calibration_set_param_packets(
            ideal_discriminator(example_readout_config()), sequence_id=7, execute_tick=1234
        )
        self.assertEqual(len(packets), 4)
        ticks = []
        for packet in packets:
            decoded = decode_frame(packet.encode())
            ticks.append(decoded.packet.execute_tick)
        # One packet per centroid coordinate, each on its own tick and sequence
        # id. Reusing a tick would make two SET_PARAMs race at the router.
        self.assertEqual(ticks, [1234, 1235, 1236, 1237])
        self.assertEqual(len(set(ticks)), len(ticks))


class MultiplexTests(unittest.TestCase):
    def test_tone_count_matches_the_qubit_count(self):
        mux = MultiplexConfig(qubits=8)
        self.assertEqual(len(tone_frequencies(mux)), 8)
        self.assertEqual(len(crowding_scores(mux)), 8)

    def test_widely_spaced_tones_barely_crowd_each_other(self):
        sparse = MultiplexConfig(qubits=4, feedline_span_hz=4e9, resonator_linewidth_hz=1e5)
        self.assertLess(max(crowding_scores(sparse)), 1e-3)

    def test_packing_more_tones_into_the_same_span_increases_crowding(self):
        span, linewidth = 1e9, 2e7
        few = max(crowding_scores(MultiplexConfig(qubits=4, feedline_span_hz=span,
                                                  resonator_linewidth_hz=linewidth)))
        many = max(crowding_scores(MultiplexConfig(qubits=32, feedline_span_hz=span,
                                                   resonator_linewidth_hz=linewidth)))
        self.assertGreater(many, few)

    def test_power_sharing_scales_separation_by_one_over_root_n(self):
        config = example_readout_config()
        result = multiplexed_readout(
            config, MultiplexConfig(qubits=9, share_power=True), shots_per_qubit=60
        )
        self.assertAlmostEqual(result["power_scale"], 1.0 / 3.0, places=9)
        self.assertAlmostEqual(
            result["rows"][0]["effective_separation"], config.cloud_separation / 3.0, places=9
        )

    def test_disabling_power_sharing_leaves_separation_alone(self):
        config = example_readout_config()
        result = multiplexed_readout(
            config, MultiplexConfig(qubits=9, share_power=False), shots_per_qubit=60
        )
        self.assertEqual(result["power_scale"], 1.0)
        self.assertAlmostEqual(
            result["rows"][0]["effective_separation"], config.cloud_separation, places=9
        )

    def test_the_worst_qubit_is_never_reported_better_than_the_mean(self):
        result = multiplexed_readout(
            example_readout_config(), MultiplexConfig(qubits=6), shots_per_qubit=200
        )
        self.assertLessEqual(
            result["worst_measured_assignment_fidelity"],
            result["mean_measured_assignment_fidelity"] + 1e-12,
        )

    def test_a_single_tone_has_no_crowding(self):
        self.assertEqual(crowding_scores(MultiplexConfig(qubits=1)), [0.0])


class CompressionTests(unittest.TestCase):
    def test_ratio_is_raw_window_bits_over_classified_bits(self):
        config = ReadoutConfig(integration_ns=800, adc_sample_rate_gsps=1.0,
                               adc_bits=10, confidence_bits=3)
        result = compression_report(config)
        self.assertEqual(result["samples_per_window"], 800)
        self.assertEqual(result["raw_bits_per_shot"], 800 * 20)
        self.assertEqual(result["compressed_bits_per_shot"], 4)
        self.assertAlmostEqual(result["compression_ratio"], 16000 / 4)

    def test_shipping_every_window_raw_removes_the_saving_entirely(self):
        result = compression_report(example_readout_config(), debug_raw_fraction=1.0)
        self.assertAlmostEqual(result["mixed_compression_ratio"], 1.0, places=9)

    def test_debug_fraction_is_monotonic(self):
        ratios = [
            compression_report(example_readout_config(), debug_raw_fraction=f)["mixed_compression_ratio"]
            for f in (0.0, 0.01, 0.1, 0.5, 1.0)
        ]
        self.assertEqual(ratios, sorted(ratios, reverse=True))

    def test_a_fraction_outside_zero_to_one_is_rejected(self):
        for bad in (-0.1, 1.1):
            with self.assertRaises(ValueError):
                compression_report(example_readout_config(), debug_raw_fraction=bad)


class ProvenanceTests(unittest.TestCase):
    def test_every_config_field_carries_a_provenance_tag(self):
        """A new constant must not be addable without declaring where it came from."""

        missing = []
        for cls in (ReadoutConfig, DriftConfig, MultiplexConfig, CalibrationConfig):
            for field in fields(cls):
                key = f"{cls.__name__}.{field.name}"
                if key not in READOUT_PROVENANCE:
                    missing.append(key)
        self.assertEqual(missing, [], f"untagged constants: {missing}")

    def test_no_tag_claims_a_source_the_module_does_not_have(self):
        """Every cloud-geometry constant is an assumption. Claiming `literature`
        or `vendor` for any of them would be the fabrication this repo audits."""

        allowed = {"measured", "literature", "vendor", "assumption"}
        self.assertTrue(set(READOUT_PROVENANCE.values()) <= allowed)
        config_tags = {
            value for key, value in READOUT_PROVENANCE.items() if key.startswith(
                ("ReadoutConfig.", "DriftConfig.", "MultiplexConfig.", "CalibrationConfig.")
            )
        }
        self.assertEqual(config_tags, {"assumption"})


class ArtifactTests(unittest.TestCase):
    def test_artifacts_are_written_and_json_serializable(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "phase5_readout"
            result = write_readout_artifacts(run_dir)
            self.assertTrue((run_dir / "metrics.json").exists())
            round_tripped = json.loads(json.dumps(result))
            self.assertIn("provenance", round_tripped)
            self.assertIn("baseline", round_tripped)

    def test_the_written_json_matches_the_returned_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "phase5_readout"
            result = write_readout_artifacts(run_dir)
            on_disk = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(on_disk, json.loads(json.dumps(result)))

    def test_no_nan_or_infinity_reaches_the_artifacts(self):
        """`json.dumps` emits bare `NaN`/`Infinity`, which is not valid JSON and
        breaks every downstream reader. Same class of bug as unit_economics."""

        with tempfile.TemporaryDirectory() as tmp:
            text = json.dumps(write_readout_artifacts(Path(tmp) / "p5"))
        self.assertNotIn("NaN", text)
        self.assertNotIn("Infinity", text)


if __name__ == "__main__":
    unittest.main()
