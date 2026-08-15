# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Run Phase 3 routing and thermal proxy comparison."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import write_comparison_artifacts  # noqa: E402


def main() -> None:
    project_dir = Path(__file__).resolve().parents[1]
    run_dir = project_dir / "runs" / "phase3_routing_thermal"
    result = write_comparison_artifacts(run_dir, qubit_counts=[16, 64, 256])
    print(f"wrote {run_dir}")
    for row in result["comparisons"]:
        print(
            f"qubits={row['qubits']} baseline_rt={row['baseline']['rt_penetrations']} "
            f"proposed_rt={row['proposed']['rt_penetrations']} "
            f"rt_reduction={row['line_reduction_factor_rt']}x "
            f"thermal_proxy_reduction={row['thermal_proxy_reduction_factor']}x"
        )


if __name__ == "__main__":
    main()
