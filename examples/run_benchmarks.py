# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 8: the one command. Regenerate every artifact, then audit the paper.

This replaces running the five phase scripts by hand. It calls the same
``write_*_artifacts`` functions they call - there is one implementation of each
phase, not two - and then compares every checkable table in
``docs/paper-draft.md`` against a freshly computed value.

Exits non-zero when the paper and the model disagree, so this is usable as a
pre-publication gate rather than something to read and forget.

Run:
    python examples/run_benchmarks.py
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import run_benchmark_suite  # noqa: E402


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    report = run_benchmark_suite(repo_root)

    passed = len(report.checks) - len(report.failures)
    print(f"regenerated {len(report.artifacts)} artifact sets under {repo_root / 'runs'}")
    print(f"paper checks: {passed} of {len(report.checks)} agree with the model")
    print(
        f"MVP criteria: {len(report.criteria) - len(report.unmet_criteria)} "
        f"of {len(report.criteria)} met"
    )
    print(f"claims table: {len(report.claims)} claims")

    for criterion in report.unmet_criteria:
        print(f"  UNMET: {criterion.name} - {criterion.evidence}")

    if report.failures:
        print("")
        print("DISAGREEMENTS (the paper is the thing that is wrong unless the model regressed):")
        for check in report.failures:
            print(
                f"  {check.check_id}: paper={check.paper_value!r} "
                f"model={check.computed_value!r} {check.detail}"
            )
    else:
        print("no transcription drift between docs/paper-draft.md and the model")

    print("")
    print(f"Report written to {repo_root / 'runs' / 'benchmarks'}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
