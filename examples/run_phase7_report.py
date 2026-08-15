# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 7: render the static HTML run report from the artifacts already on disk.

This reads `runs/`, it does not compute anything. If a phase has not been run,
the report says which view is missing rather than omitting the section - a
report that silently drops what it could not find is indistinguishable from one
where nothing was expected there.

The full pipeline (`run_benchmarks.py`) regenerates every artifact and then
writes this report last. Run this script directly only to re-render the page
against artifacts you already have.

Run:
    python examples/run_phase7_report.py
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import write_report_artifacts  # noqa: E402


def main() -> None:
    runs = Path(__file__).resolve().parents[1] / "runs"
    result = write_report_artifacts(runs / "report", runs)

    print("Phase 7 static report:")
    print(f"  path     {result['path']}")
    print(f"  bytes    {result['bytes']}")
    print(f"  sections {result['sections']}")
    print(f"  charts   {result['charts']}")
    print()
    print("No JavaScript, no external requests, no dependencies. Open it in a browser.")

    missing = [
        name
        for name in ("phase3b_budgets", "phase6_compiler", "benchmarks")
        if not (runs / name).exists()
    ]
    if missing:
        print()
        print("Artifacts absent, so the matching sections report themselves empty:")
        for name in missing:
            print(f"  runs/{name}/")
        print("Run examples/run_benchmarks.py to produce all of them.")


if __name__ == "__main__":
    main()
