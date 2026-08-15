# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 3b demo: link bandwidth and 4 K power budgets, plus the scaling limit.

Unlike the Phase 3 proxy comparison, this run can report FAILURE. That is the
point: an architecture model that cannot return a negative result is not
measuring anything.

Run:
    python examples/run_phase3b_budgets.py
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (  # noqa: E402
    LinkBudgetConfig,
    PowerBudgetConfig,
    aggressive_scenario,
    compare_architectures,
    find_scaling_limit,
    optimistic_power_config,
    write_budget_artifacts,
)


def main() -> None:
    run_dir = Path(__file__).resolve().parents[1] / "runs" / "phase3b_budgets"
    result = write_budget_artifacts(run_dir)

    for name, block in result["scenarios"].items():
        limit = block["scaling_limit"]
        print(
            f"{name:24s} max_feasible_qubits={limit.get('max_feasible_qubits'):>8}  "
            f"limited_by={limit.get('limiting_factor')}"
        )

    print()
    print("Phase 3 proxy vs budgeted fiber count:")
    for qubits in (16, 64, 256, 1024):
        naive = compare_architectures(qubits)
        budgeted = compare_architectures(qubits, derive_fibers=True)
        verdict = budgeted["active_4k_verdict"]
        print(
            f"  N={qubits:<5} rt_reduction naive={naive['line_reduction_factor_rt']:>8}x  "
            f"budgeted={budgeted['line_reduction_factor_rt']:>8}x  "
            f"4K_active={'PASS' if verdict['feasible'] else 'FAIL'} "
            f"({verdict['total_4k_mw']:.0f} of {verdict['allowed_4k_mw']:.0f} mW)"
        )

    print()
    print(f"Artifacts written to {run_dir}")


if __name__ == "__main__":
    main()
