# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Run Phase 4 waveform-router conflict demo."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import write_waveform_demo_artifacts  # noqa: E402


def main() -> None:
    project_dir = Path(__file__).resolve().parents[1]
    run_dir = project_dir / "runs" / "phase4_waveform_router"
    result = write_waveform_demo_artifacts(run_dir)
    print(f"wrote {run_dir}")

    names = ("valid_schedule", "invalid_schedule", "cross_line_cache_schedule")
    for name in names:
        report = result[name]
        metrics = report["metrics"]
        print(
            f"{name}: valid={report['valid']} "
            f"hard={metrics['hard_conflicts']} "
            f"soft={metrics['soft_conflicts']} "
            f"advisory={metrics['advisory_conflicts']} "
            f"macros={metrics['distinct_macros']}/{metrics['macro_cache_entries']}"
        )

    # Same schedules with the three checks added in this revision switched off.
    # Printed so the before/after is read off a run, not off a changelog.
    print("-- legacy model (new checks disabled) --")
    for name in names:
        report = result["legacy_model"][name]
        metrics = report["metrics"]
        print(
            f"{name}: valid={report['valid']} "
            f"hard={metrics['hard_conflicts']} "
            f"soft={metrics['soft_conflicts']} "
            f"advisory={metrics['advisory_conflicts']}"
        )


if __name__ == "__main__":
    main()
