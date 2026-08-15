# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (  # noqa: E402
    MacroOperation,
    RouterResourceConfig,
    WaveformRouterModel,
    default_crosstalk_matrix,
    example_cross_line_cache_schedule,
    example_invalid_schedule,
    example_valid_schedule,
    legacy_router_config,
    write_waveform_demo_artifacts,
)


def _model(**overrides) -> WaveformRouterModel:
    base = dict(waveform_generators=2, drive_lines=2, readout_lanes=1)
    base.update(overrides)
    return WaveformRouterModel(RouterResourceConfig(**base), crosstalk=default_crosstalk_matrix(20))


class WaveformRouterTests(unittest.TestCase):
    def test_valid_schedule_has_no_conflicts(self):
        model = WaveformRouterModel(
            RouterResourceConfig(waveform_generators=2, drive_lines=2, readout_lanes=1),
            crosstalk=default_crosstalk_matrix(8),
        )
        report = model.validate(example_valid_schedule())
        self.assertTrue(report.valid)
        self.assertEqual(report.metrics["hard_conflicts"], 0)
        self.assertEqual(report.metrics["soft_conflicts"], 0)

    def test_invalid_schedule_reports_conflicts(self):
        model = WaveformRouterModel(
            RouterResourceConfig(waveform_generators=2, drive_lines=2, readout_lanes=1),
            crosstalk=default_crosstalk_matrix(8),
        )
        report = model.validate(example_invalid_schedule())
        kinds = {conflict.kind for conflict in report.conflicts}
        self.assertFalse(report.valid)
        self.assertIn("same_target_overlap", kinds)
        self.assertIn("frequency_guard_band", kinds)
        self.assertIn("waveform_generator_capacity", kinds)

    def test_artifacts_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "waveform"
            result = write_waveform_demo_artifacts(run_dir)
            self.assertTrue((run_dir / "waveform_conflict_report.json").exists())
            loaded = json.loads((run_dir / "waveform_conflict_report.json").read_text())
            self.assertTrue(result["valid_schedule"]["valid"])
            self.assertFalse(loaded["invalid_schedule"]["valid"])
            self.assertIn("Invalid schedule conflicts", (run_dir / "summary.md").read_text())

    def test_artifact_reports_cross_line_and_legacy_comparison(self):
        """The artifact must carry the before/after, not just the after."""

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "waveform"
            result = write_waveform_demo_artifacts(run_dir)
            self.assertIn("cross_line_cache_schedule", result)
            self.assertIn("legacy_model", result)
            # The whole point of the demo schedule: legacy says clean, new does not.
            self.assertTrue(result["legacy_model"]["cross_line_cache_schedule"]["valid"])
            self.assertFalse(result["cross_line_cache_schedule"]["valid"])
            summary = (run_dir / "summary.md").read_text()
            self.assertIn("Cross-line / macro-cache schedule conflicts", summary)


class CrosstalkDetuningTests(unittest.TestCase):
    """Defect 1: crosstalk had no frequency dependence at all."""

    def _pair(self, freq_a: int, freq_b: int):
        return [
            MacroOperation("a", "MA", ("Q0",), "drive", 100, 64, freq_a, 0.70, "drive0"),
            MacroOperation("b", "MB", ("Q1",), "drive", 100, 64, freq_b, 0.70, "drive1"),
        ]

    def test_far_detuned_pair_is_no_longer_flagged(self):
        """FAILS against the old model, which scored this identically to 0 Hz apart.

        Q0/Q1 are nearest neighbours (coupling 0.08) at amplitude 0.7 each, so
        the frequency-blind score is 0.0392, above the 0.02 threshold. 390 MHz of
        detuning against a 20 MHz linewidth suppresses it by ~380x.
        """

        far = self._pair(5_110_000_000, 5_500_000_000)

        legacy = WaveformRouterModel(legacy_router_config(2, 2, 1), crosstalk=default_crosstalk_matrix(20))
        legacy_kinds = {c.kind for c in legacy.validate(far).conflicts}
        self.assertIn("crosstalk_threshold", legacy_kinds)

        current = _model()
        current_kinds = {c.kind for c in current.validate(far).conflicts}
        self.assertNotIn("crosstalk_threshold", current_kinds)

    def test_near_detuned_pair_is_still_flagged(self):
        """No free pass: the suppression must not silence the case that matters."""

        near = self._pair(5_110_000_000, 5_105_000_000)
        kinds = {c.kind for c in _model().validate(near).conflicts}
        self.assertIn("crosstalk_threshold", kinds)

    def test_suppression_is_monotonic_in_detuning(self):
        scores = []
        model = _model()
        for delta in (0, 5_000_000, 20_000_000, 100_000_000):
            ops = self._pair(5_100_000_000, 5_100_000_000 + delta)
            scores.append(model._crosstalk_score(ops[0], ops[1]))
        self.assertEqual(scores, sorted(scores, reverse=True))
        # Lorentzian at delta == linewidth is exactly half the on-resonance value.
        self.assertAlmostEqual(scores[2], scores[0] / 2.0, places=9)

    def test_zero_linewidth_reproduces_old_frequency_blind_score(self):
        blind = _model(crosstalk_linewidth_hz=0)
        near = blind._crosstalk_score(*self._pair(5_100_000_000, 5_100_000_000))
        far = blind._crosstalk_score(*self._pair(5_100_000_000, 7_100_000_000))
        self.assertEqual(near, far)
        self.assertAlmostEqual(near, 0.7 * 0.7 * 0.08, places=9)

    def test_demo_invalid_schedule_loses_exactly_one_soft_crosstalk_conflict(self):
        """Pins the measured before/after on a demo schedule, not a synthetic one."""

        crosstalk = default_crosstalk_matrix(20)
        legacy = WaveformRouterModel(legacy_router_config(2, 2, 1), crosstalk=crosstalk)
        current = _model()
        ops = example_invalid_schedule()

        def xtalk(report):
            return sum(1 for c in report.conflicts if c.kind == "crosstalk_threshold")

        self.assertEqual(xtalk(legacy.validate(ops)), 3)
        self.assertEqual(xtalk(current.validate(ops)), 2)


class GuardBandCoverageTests(unittest.TestCase):
    """Defect 2: guard band only fired on same line AND same kind."""

    def test_cross_line_spectral_proximity_is_reported_soft(self):
        """FAILS against the old model, which never compared ops on different lines."""

        ops = [
            MacroOperation("a", "MA", ("Q0",), "drive", 100, 64, 5_100_000_000, 0.20, "drive0"),
            MacroOperation("b", "MB", ("Q9",), "drive", 100, 64, 5_101_000_000, 0.20, "drive1"),
        ]
        report = _model().validate(ops)
        matches = [c for c in report.conflicts if c.kind == "cross_line_frequency_proximity"]
        self.assertEqual(len(matches), 1)
        # soft, not hard: cross-line coupling crosses an isolation path this
        # model cannot quantify, so it must not claim the pair is impossible.
        self.assertEqual(matches[0].severity, "soft")
        self.assertFalse(report.valid)

        legacy = WaveformRouterModel(legacy_router_config(2, 2, 1), crosstalk=default_crosstalk_matrix(20))
        self.assertEqual(legacy.validate(ops).conflicts, ())

    def test_same_line_drive_and_measure_collision_is_reported_hard(self):
        """FAILS against the old model: different `kind` skipped the check entirely.

        This half of defect 2 has no kill switch (see ``legacy_router_config``),
        so the "before" side is demonstrated against the old *predicate* rather
        than against a legacy config: the old code guarded the guard band with
        ``a.line == b.line and a.kind == b.kind``, which is False here.
        """

        a = MacroOperation("a", "MA", ("Q0",), "drive", 100, 64, 6_700_000_000, 0.20, "shared0")
        b = MacroOperation("b", "MB", ("Q9",), "measure", 100, 64, 6_705_000_000, 0.10, "shared0")
        old_predicate = a.line == b.line and a.kind == b.kind
        self.assertFalse(old_predicate, msg="old model would have checked this pair; test proves nothing")

        report = _model().validate([a, b])
        matches = [c for c in report.conflicts if c.kind == "frequency_guard_band"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].severity, "hard")
        self.assertIn("drive vs measure", matches[0].detail)
        self.assertFalse(report.valid)

    def test_cross_line_band_is_separately_configurable(self):
        """The two bands are different physical constraints and must not share a knob."""

        ops = [
            MacroOperation("a", "MA", ("Q0",), "drive", 100, 64, 5_100_000_000, 0.20, "drive0"),
            MacroOperation("b", "MB", ("Q9",), "drive", 100, 64, 5_110_000_000, 0.20, "drive1"),
        ]
        # 10 MHz apart: inside the 20 MHz same-line band, outside the 5 MHz cross-line band.
        self.assertEqual(_model().validate(ops).conflicts, ())
        widened = _model(cross_line_guard_band_hz=20_000_000)
        kinds = {c.kind for c in widened.validate(ops).conflicts}
        self.assertIn("cross_line_frequency_proximity", kinds)

    def test_cross_line_check_ignores_non_overlapping_ops(self):
        """Spectral proximity is only a problem while both tones are actually on."""

        ops = [
            MacroOperation("a", "MA", ("Q0",), "drive", 100, 32, 5_100_000_000, 0.20, "drive0"),
            MacroOperation("b", "MB", ("Q9",), "drive", 200, 32, 5_100_500_000, 0.20, "drive1"),
        ]
        self.assertEqual(_model().validate(ops).conflicts, ())


class MacroCacheCapacityTests(unittest.TestCase):
    """Defect 3: the 4 K macro cache was modelled as infinite."""

    def _ops(self, macro_ids):
        return [
            MacroOperation(f"op{i}", macro_id, (f"Q{i * 4}",), "drive", 100 + 100 * i, 32, 5_000_000_000 + i * 500_000_000, 0.20, "drive0")
            for i, macro_id in enumerate(macro_ids)
        ]

    def test_overflow_is_reported(self):
        """FAILS against the old model, which had no cache field and no such conflict."""

        report = _model(macro_cache_entries=2).validate(self._ops(["M0", "M1", "M2"]))
        matches = [c for c in report.conflicts if c.kind == "macro_cache_overflow"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(report.metrics["distinct_macros"], 3)
        self.assertEqual(report.metrics["macro_cache_entries"], 2)
        self.assertEqual(report.metrics["cache_overflow_count"], 1)

    def test_overflow_is_advisory_and_does_not_invalidate(self):
        """An overflowing schedule is executable - it just costs link bandwidth."""

        report = _model(macro_cache_entries=2).validate(self._ops(["M0", "M1", "M2"]))
        matches = [c for c in report.conflicts if c.kind == "macro_cache_overflow"]
        self.assertEqual(matches[0].severity, "advisory")
        self.assertTrue(report.valid)
        self.assertEqual(report.metrics["advisory_conflicts"], 1)
        self.assertEqual(report.metrics["hard_conflicts"], 0)
        self.assertEqual(report.metrics["soft_conflicts"], 0)

    def test_repeated_macros_count_once(self):
        report = _model(macro_cache_entries=2).validate(self._ops(["M0", "M0", "M1", "M1"]))
        self.assertEqual(report.metrics["distinct_macros"], 2)
        self.assertEqual(report.metrics["cache_overflow_count"], 0)
        self.assertEqual([c for c in report.conflicts if c.kind == "macro_cache_overflow"], [])

    def test_zero_capacity_means_unbounded(self):
        report = _model(macro_cache_entries=0).validate(self._ops(["M0", "M1", "M2"]))
        self.assertEqual(report.metrics["cache_overflow_count"], 0)
        self.assertEqual([c for c in report.conflicts if c.kind == "macro_cache_overflow"], [])

    def test_empty_schedule_metrics_carry_the_new_keys(self):
        metrics = _model(macro_cache_entries=8).validate([]).metrics
        self.assertEqual(metrics["distinct_macros"], 0)
        self.assertEqual(metrics["cache_overflow_count"], 0)
        self.assertEqual(metrics["advisory_conflicts"], 0)
        self.assertEqual(metrics["macro_cache_entries"], 8)


class NoFalsePositiveTests(unittest.TestCase):
    """The new checks must not invent conflicts in a schedule that was fine."""

    def test_example_valid_schedule_survives_every_new_check(self):
        report = _model().validate(example_valid_schedule())
        self.assertTrue(report.valid, msg=f"new checks broke the valid example: {report.conflicts}")
        self.assertEqual(report.conflicts, ())
        self.assertEqual(report.metrics["advisory_conflicts"], 0)
        self.assertEqual(report.metrics["distinct_macros"], 4)

    def test_valid_schedule_hard_and_soft_counts_are_unchanged_from_legacy(self):
        crosstalk = default_crosstalk_matrix(20)
        legacy = WaveformRouterModel(legacy_router_config(2, 2, 1), crosstalk=crosstalk).validate(
            example_valid_schedule()
        )
        current = _model().validate(example_valid_schedule())
        self.assertEqual(legacy.metrics["hard_conflicts"], current.metrics["hard_conflicts"])
        self.assertEqual(legacy.metrics["soft_conflicts"], current.metrics["soft_conflicts"])

    def test_invalid_schedule_hard_count_is_unchanged_from_legacy(self):
        """The new checks must add findings, not reshuffle the existing ones."""

        crosstalk = default_crosstalk_matrix(20)
        legacy = WaveformRouterModel(legacy_router_config(2, 2, 1), crosstalk=crosstalk).validate(
            example_invalid_schedule()
        )
        current = _model().validate(example_invalid_schedule())
        self.assertEqual(legacy.metrics["hard_conflicts"], 7)
        self.assertEqual(current.metrics["hard_conflicts"], 7)
        self.assertFalse(current.valid)


class DemoScheduleTests(unittest.TestCase):
    def test_cross_line_cache_demo_is_clean_under_legacy_and_flagged_now(self):
        crosstalk = default_crosstalk_matrix(20)
        ops = example_cross_line_cache_schedule()

        legacy = WaveformRouterModel(legacy_router_config(5, 2, 1), crosstalk=crosstalk).validate(ops)
        self.assertEqual(legacy.conflicts, ())
        self.assertTrue(legacy.valid)

        current = WaveformRouterModel(
            RouterResourceConfig(waveform_generators=5, drive_lines=2, readout_lanes=1, macro_cache_entries=4),
            crosstalk=crosstalk,
        ).validate(ops)
        kinds = sorted(c.kind for c in current.conflicts)
        self.assertEqual(kinds, ["cross_line_frequency_proximity", "macro_cache_overflow"])
        self.assertEqual(current.metrics["soft_conflicts"], 1)
        self.assertEqual(current.metrics["advisory_conflicts"], 1)
        self.assertEqual(current.metrics["distinct_macros"], 5)
        self.assertEqual(current.metrics["cache_overflow_count"], 1)
        self.assertFalse(current.valid)


if __name__ == "__main__":
    unittest.main()
