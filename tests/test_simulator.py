# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (  # noqa: E402
    CryoRouter4K,
    EventSimulator,
    OpticalLink,
    WarmController,
    make_load_macro,
    make_run_macro,
    summarize_metrics,
    write_run_artifacts,
)


class SimulatorTests(unittest.TestCase):
    def test_minimal_event_path_executes_packets(self):
        sim = EventSimulator(seed=1)
        warm = sim.add(WarmController())
        link = sim.add(OpticalLink(latency_ticks=5, jitter_ticks=0))
        router = sim.add(CryoRouter4K())

        packets = [
            make_load_macro(1, 1, 1, 20, "X90_Q0", ["Q0"], 32, 5_123_400_000, 0.3, 0.0),
            make_run_macro(1, 1, 2, 30, "X90_Q0"),
        ]
        warm.schedule_packets(packets, send_start_tick=0, spacing_ticks=1, link_name=link.name)
        sim.run()
        metrics = summarize_metrics(router, warm, link)

        self.assertEqual(metrics["packets_sent"], 2)
        self.assertEqual(metrics["packets_accepted"], 2)
        self.assertEqual(metrics["packets_executed"], 2)
        self.assertEqual(metrics["packets_rejected"], 0)
        self.assertIn("X90_Q0", router.macros)

    def test_late_packet_is_rejected_by_router(self):
        sim = EventSimulator(seed=1)
        warm = sim.add(WarmController())
        link = sim.add(OpticalLink(latency_ticks=10, jitter_ticks=0))
        router = sim.add(CryoRouter4K())

        packet = make_run_macro(1, 1, 1, 5, "MISSING")
        warm.schedule_packets([packet], send_start_tick=0, spacing_ticks=1, link_name=link.name)
        sim.run()
        metrics = summarize_metrics(router, warm, link)

        self.assertEqual(metrics["packets_accepted"], 0)
        self.assertEqual(metrics["packets_rejected"], 1)
        self.assertEqual(metrics["missed_deadlines"], 1)

    def test_artifact_writer_creates_trace_metrics_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            write_run_artifacts(
                run_dir,
                trace=[{"tick": 0, "kind": "test"}],
                metrics={"packets_sent": 1, "latency_samples_ticks": [5]},
                title="Unit Run",
            )
            self.assertTrue((run_dir / "trace.jsonl").exists())
            self.assertEqual(json.loads((run_dir / "metrics.json").read_text())["packets_sent"], 1)
            self.assertIn("Unit Run", (run_dir / "summary.md").read_text())


if __name__ == "__main__":
    unittest.main()
