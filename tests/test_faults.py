# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Tests for the Phase 8 fault sweep.

A sweep is an instrument for manufacturing confident thresholds out of noise, so
most of what is tested here is the machinery that stops it doing that: that a
non-monotone axis refuses to report a breaking point, that an axis which never
fails reports `None` rather than the end of its range, and - the one that caught
a real bug - that every axis is actually WIRED, meaning the parameter reaches
code that can respond to it.

That last test exists because `crosstalk_scale` originally reported "no failure"
up to a 1000x multiplier. It read as a robustness result and was nothing of the
kind: the swept schedule drove Q0/Q3/Q6 while the coupling matrix only contains
neighbour pairs, so the parameter was never consulted at all.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq.faults import (  # noqa: E402
    AXES,
    AxisResult,
    FaultConfig,
    SweepRow,
    _is_monotonic,
    _run_waveform,
    crosstalk_workload,
    SWEEP_PACKETS,
    fault_workload,
    load_scenario,
    run_fault_point,
    run_scenario,
    sweep_axis,
    write_fault_artifacts,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIGS = REPO_ROOT / "configs"
FAST_SEEDS = (11, 23)


class ControlPointTests(unittest.TestCase):
    def test_the_default_config_injects_nothing(self):
        """The control must be a control, or every delta measured against it lies."""

        fault = FaultConfig()
        self.assertEqual(fault.jitter_ticks, 0)
        self.assertEqual(fault.packet_error_rate, 0.0)
        self.assertEqual(fault.router_queue_depth, 0)
        self.assertEqual(fault.crosstalk_scale, 1.0)
        self.assertEqual(fault.drift_scale, 0.0)
        self.assertEqual(fault.readout_snr_scale, 1.0)

    def test_a_healthy_run_executes_every_packet(self):
        point = run_fault_point(FaultConfig(), seed=11, packets=24)
        link = point["link"]
        self.assertEqual(link["packets_executed"], link["packets_sent"])
        self.assertEqual(link["link_dropped"], 0)
        self.assertEqual(link["queue_overflows"], 0)

    def test_a_fault_point_is_deterministic_for_a_fixed_seed(self):
        first = run_fault_point(FaultConfig(packet_error_rate=0.1), seed=7, packets=24)
        second = run_fault_point(FaultConfig(packet_error_rate=0.1), seed=7, packets=24)
        self.assertEqual(first["link"]["packets_executed"], second["link"]["packets_executed"])

    def test_different_seeds_actually_differ_under_a_stochastic_fault(self):
        """If seeds did not diverge, running five of them would be theatre."""

        executed = {
            run_fault_point(FaultConfig(packet_error_rate=0.2), seed=s, packets=48)["link"][
                "packets_executed"
            ]
            for s in (1, 2, 3, 4, 5, 6, 7, 8)
        }
        self.assertGreater(len(executed), 1)


class AxisWiringTests(unittest.TestCase):
    """Every axis must reach code that can respond to it."""

    def test_every_axis_changes_its_own_metric_somewhere_in_its_range(self):
        """The regression that motivated this file.

        An axis whose metric is constant across its entire swept range is either
        inert or unwired, and the two are indistinguishable from the output. In
        both cases reporting it beside axes that genuinely held is misleading.
        """

        for axis in AXES:
            with self.subTest(axis=axis.name):
                metrics = set()
                for value in axis.values:
                    point = run_fault_point(axis.apply(FaultConfig(), value), seed=11, packets=24)
                    metrics.add(axis.metric(point))
                self.assertGreater(
                    len(metrics),
                    1,
                    f"{axis.name} never moved {axis.metric_name}; it is inert or unwired",
                )

    def test_every_axis_has_a_passing_control_and_a_failing_extreme(self):
        for axis in AXES:
            with self.subTest(axis=axis.name):
                healthy = run_fault_point(axis.apply(FaultConfig(), axis.values[0]), seed=11)
                broken = run_fault_point(axis.apply(FaultConfig(), axis.values[-1]), seed=11)
                self.assertTrue(axis.passes(healthy), f"{axis.name} fails at its control point")
                self.assertFalse(axis.passes(broken), f"{axis.name} never fails at its extreme")

    def test_axis_names_are_real_fault_config_fields(self):
        fields = set(FaultConfig().to_dict())
        for axis in AXES:
            self.assertIn(axis.name, fields)

    def test_the_crosstalk_workload_touches_pairs_the_matrix_contains(self):
        """The specific bug: a schedule whose qubits are not in the coupling matrix.

        Q0 and Q1 are adjacent, so `default_crosstalk_matrix` has an entry for
        them. `example_valid_schedule` drives Q0/Q3/Q6 and has none.
        """

        targets = {q for op in crosstalk_workload() for q in op.targets}
        self.assertIn("Q0", targets)
        self.assertIn("Q1", targets)

    def test_scaling_crosstalk_eventually_invalidates_the_schedule(self):
        self.assertTrue(_run_waveform(FaultConfig(crosstalk_scale=1.0))["valid"])
        self.assertFalse(_run_waveform(FaultConfig(crosstalk_scale=12.0))["valid"])


class MonotonicityTests(unittest.TestCase):
    def test_a_degrading_series_is_monotone(self):
        self.assertTrue(_is_monotonic([1.0, 0.9, 0.7, 0.4], higher_is_better=True))

    def test_a_series_that_improves_midway_is_not(self):
        self.assertFalse(_is_monotonic([1.0, 0.5, 0.95, 0.2], higher_is_better=True))

    def test_direction_is_respected(self):
        self.assertTrue(_is_monotonic([0.0, 1.0, 4.0, 9.0], higher_is_better=False))
        self.assertFalse(_is_monotonic([9.0, 4.0, 1.0, 0.0], higher_is_better=False))

    def test_small_wobble_inside_tolerance_is_still_monotone(self):
        """Monte Carlo metrics wobble; exact monotonicity would reject every axis."""

        self.assertTrue(_is_monotonic([1.0, 0.80, 0.801, 0.5], higher_is_better=True))


class SweepReportingTests(unittest.TestCase):
    def test_a_point_passes_only_if_every_seed_passes(self):
        row = SweepRow(value=1.0, seeds=5, pass_fraction=0.8, metric_mean=0.9,
                       metric_min=0.8, metric_max=1.0)
        self.assertFalse(row.passed)
        self.assertTrue(replace_pass(row, 1.0).passed)

    def test_an_axis_that_never_fails_reports_none_not_its_range_end(self):
        """`None` and "the last value tested" must never be confused."""

        axis = next(a for a in AXES if a.name == "packet_error_rate")
        harmless = replace_axis_values(axis, (0.0, 0.0, 0.0))
        result = sweep_axis(harmless, seeds=FAST_SEEDS)
        self.assertIsNone(result.breaking_point)
        self.assertIn("no failure within the swept range", result.reason)
        self.assertIn("NOT evidence", result.reason)

    def test_a_real_axis_reports_a_breaking_point_inside_its_range(self):
        axis = next(a for a in AXES if a.name == "packet_error_rate")
        result = sweep_axis(axis, seeds=FAST_SEEDS)
        self.assertIsNotNone(result.breaking_point)
        self.assertIn(result.breaking_point, [float(v) for v in axis.values])

    def test_every_row_carries_its_spread(self):
        axis = next(a for a in AXES if a.name == "packet_error_rate")
        for row in sweep_axis(axis, seeds=FAST_SEEDS).rows:
            self.assertEqual(row.seeds, len(FAST_SEEDS))
            self.assertLessEqual(row.metric_min, row.metric_mean)
            self.assertLessEqual(row.metric_mean, row.metric_max)

    def test_a_non_monotone_axis_refuses_to_name_a_threshold(self):
        result = AxisResult(axis="x", metric_name="m", criterion="c")
        result.monotonic = False
        self.assertIsNone(result.breaking_point)


class ScenarioConfigTests(unittest.TestCase):
    def test_the_shipped_configs_all_load(self):
        paths = sorted(CONFIGS.glob("*.json"))
        self.assertEqual(len(paths), 4, "expected scenarios A-D")
        for path in paths:
            with self.subTest(config=path.name):
                data = load_scenario(path)
                self.assertTrue(data["name"])
                self.assertTrue(data["purpose"])

    def test_an_unknown_top_level_key_is_rejected_not_ignored(self):
        """A silently dropped typo produces a run that is not the one you asked for."""

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps({"name": "x", "qubit": 16}), encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                load_scenario(path)
            self.assertIn("qubit", str(caught.exception))

    def test_an_unknown_fault_axis_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(
                json.dumps({"name": "x", "faults": {"jitter_tick": 5}}), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                load_scenario(path)

    def test_an_unknown_sweep_axis_is_rejected(self):
        with self.assertRaises(ValueError):
            run_scenario({"name": "x", "seeds": [11], "sweep_axes": ["not_an_axis"]})

    def test_a_scenario_runs_the_faults_it_declares(self):
        scenario = {"name": "t", "seeds": [11], "packets": 24,
                    "faults": {"packet_error_rate": 0.4}}
        result = run_scenario(scenario)
        self.assertEqual(result["faults"]["packet_error_rate"], 0.4)
        self.assertGreater(result["points"][0]["link"]["link_dropped"], 0)


class ArtifactTests(unittest.TestCase):
    def test_artifacts_are_written_and_serializable(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "phase8_faults"
            payload = write_fault_artifacts(run_dir, config_dir=CONFIGS, seeds=FAST_SEEDS)
            self.assertTrue((run_dir / "metrics.json").exists())
            self.assertTrue((run_dir / "summary.md").exists())
            on_disk = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(on_disk, json.loads(json.dumps(payload)))

    def test_the_shipped_configs_are_what_actually_runs(self):
        """Config files that are decoration beside a hardcoded list are worse
        than no config files: editing one would change nothing, silently."""

        with tempfile.TemporaryDirectory() as tmp:
            payload = write_fault_artifacts(
                Path(tmp) / "p8", config_dir=CONFIGS, seeds=FAST_SEEDS
            )
            self.assertEqual(payload["scenario_source"], "configs")
            names = {scenario["name"] for scenario in payload["scenarios"]}
            self.assertEqual(
                names, {"A_16q_mvp", "B_64q_tile", "C_256q_stress", "D_fault_sweep"}
            )

    def test_a_missing_config_dir_falls_back_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = write_fault_artifacts(
                Path(tmp) / "p8", config_dir=Path(tmp) / "nope", seeds=FAST_SEEDS
            )
            self.assertEqual(payload["scenario_source"], "built-in defaults")

    def test_the_claim_boundary_is_present_and_refuses_the_hardware_reading(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = write_fault_artifacts(Path(tmp) / "p8", seeds=FAST_SEEDS)
            self.assertIn("not hardware tolerances", payload["claim_boundary"])

    def test_summary_marks_a_non_monotone_axis_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = write_fault_artifacts(Path(tmp) / "p8", seeds=FAST_SEEDS)
            text = (Path(tmp) / "p8" / "summary.md").read_text(encoding="utf-8")
            for axis in payload["axes"]:
                self.assertIn(axis["axis"], text)
            self.assertIn("not the same as safe", text)


class WorkloadTests(unittest.TestCase):
    def test_the_workload_is_long_enough_to_express_the_swept_rates(self):
        """A 5-packet stream cannot express a 2% error rate."""

        smallest_rate = min(
            v for a in AXES if a.name == "packet_error_rate" for v in a.values if v > 0
        )
        self.assertGreaterEqual(len(fault_workload(SWEEP_PACKETS)), 1 / smallest_rate)

    def test_workload_length_is_respected(self):
        self.assertEqual(len(fault_workload(30)), 30)

    def test_a_zero_length_workload_is_rejected(self):
        with self.assertRaises(ValueError):
            fault_workload(0)


def replace_pass(row: SweepRow, fraction: float) -> SweepRow:
    return SweepRow(
        value=row.value, seeds=row.seeds, pass_fraction=fraction,
        metric_mean=row.metric_mean, metric_min=row.metric_min, metric_max=row.metric_max,
    )


def replace_axis_values(axis, values):
    from dataclasses import replace as dc_replace

    return dc_replace(axis, values=values)


if __name__ == "__main__":
    unittest.main()
