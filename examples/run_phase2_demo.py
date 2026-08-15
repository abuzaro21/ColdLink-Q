# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Run the Phase 2 OPQCP event-simulator demo.

The scenario itself lives in ``coldlinkq.simulator.write_demo_artifacts`` so that
this script and the Phase 8 benchmark suite run exactly the same thing. This file
is a thin entry point on purpose.

Output:
  runs/phase2_demo/trace.jsonl
  runs/phase2_demo/metrics.json
  runs/phase2_demo/summary.md
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import write_demo_artifacts  # noqa: E402


def main() -> None:
    project_dir = Path(__file__).resolve().parents[1]
    run_dir = project_dir / "runs" / "phase2_demo"

    metrics = write_demo_artifacts(run_dir)

    print(f"wrote {run_dir}")
    print(
        f"packets_sent={metrics['packets_sent']} "
        f"accepted={metrics['packets_accepted']} "
        f"executed={metrics['packets_executed']} "
        f"rejected={metrics['packets_rejected']}"
    )
    print(f"latency_p95_ticks={metrics['latency_p95_ticks']}")


if __name__ == "__main__":
    main()
