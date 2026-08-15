# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (  # noqa: E402
    baseline_awg_inventory,
    compare_architectures,
    proposed_optical_router_inventory,
    summarize_inventory,
    write_comparison_artifacts,
)


class ThermalModelTests(unittest.TestCase):
    def test_64_qubit_rt_line_reduction_is_12x_under_default_assumptions(self):
        row = compare_architectures(64)
        self.assertEqual(row["baseline"]["rt_penetrations"], 72)
        self.assertEqual(row["proposed"]["rt_penetrations"], 6)
        self.assertEqual(row["line_reduction_factor_rt"], 12.0)

    def test_inventory_summary_contains_proxy_heat_per_item(self):
        summary = summarize_inventory(proposed_optical_router_inventory(16))
        self.assertGreater(summary["thermal_proxy_score"], 0)
        self.assertTrue(all("proxy_heat" in item for item in summary["items"]))

    def test_baseline_scales_with_qubit_count(self):
        small = summarize_inventory(baseline_awg_inventory(16))
        large = summarize_inventory(baseline_awg_inventory(256))
        self.assertGreater(large["rt_penetrations"], small["rt_penetrations"])
        self.assertGreater(large["thermal_proxy_score"], small["thermal_proxy_score"])

    def test_comparison_artifacts_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "routing"
            write_comparison_artifacts(run_dir, [16, 64])
            metrics = json.loads((run_dir / "routing_thermal_metrics.json").read_text())
            self.assertEqual(len(metrics["comparisons"]), 2)
            self.assertIn("Claim boundary", (run_dir / "summary.md").read_text())


if __name__ == "__main__":
    unittest.main()
