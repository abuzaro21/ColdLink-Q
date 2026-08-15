# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Tests for the Phase 8 suite, with the negative controls that make it mean something.

A checker that passes is worthless until you have watched it fail. Three of the
tests below deliberately break the paper and assert the checker notices:
a wrong number, a deleted table, and a renamed circuit. Without those, "139 of
139 checks agree" is indistinguishable from "139 checks silently did nothing".
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (  # noqa: E402
    build_claims_table,
    check_paper,
    evaluate_mvp_criteria,
    find_table,
    parse_markdown_tables,
    parse_number,
    regenerate_artifacts,
    render_benchmark_summary,
    render_claims_table,
    run_benchmark_suite,
)
from coldlinkq.benchmarks import (  # noqa: E402
    BenchmarkReport,
    parse_numbers,
    _third_party_imports,
    unlicensed_source_files,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PAPER = REPO_ROOT / "docs" / "paper-draft.md"
RUNS = REPO_ROOT / "runs"


class TableParsingTests(unittest.TestCase):
    SAMPLE = """
# Title

Some prose.

## Section one

| Name | Value |
|---|---:|
| alpha | 1 |
| beta | **2.5 mW** |

More prose.

### Section two

| Circuit | Gates | Executed as intended |
|---|---:|---|
| `demo` | 10 | True |
"""

    def test_tables_are_found_with_their_heading(self):
        tables = parse_markdown_tables(self.SAMPLE)
        self.assertEqual(len(tables), 2)
        self.assertEqual(tables[0].heading, "Section one")
        self.assertEqual(tables[1].heading, "Section two")

    def test_header_and_rows_are_split_without_the_outer_pipes(self):
        table = parse_markdown_tables(self.SAMPLE)[0]
        self.assertEqual(table.header, ("Name", "Value"))
        self.assertEqual(table.rows, (("alpha", "1"), ("beta", "**2.5 mW**")))

    def test_separator_row_is_not_mistaken_for_data(self):
        for table in parse_markdown_tables(self.SAMPLE):
            for row in table.rows:
                self.assertFalse(all(set(cell) <= set("-: ") for cell in row))

    def test_find_table_matches_on_header_signature_not_position(self):
        tables = parse_markdown_tables(self.SAMPLE)
        found = find_table(tables, "circuit", "executed as intended")
        self.assertIsNotNone(found)
        self.assertEqual(found.heading, "Section two")

    def test_find_table_returns_none_rather_than_the_wrong_table(self):
        tables = parse_markdown_tables(self.SAMPLE)
        self.assertIsNone(find_table(tables, "circuit", "no such column"))

    def test_column_lookup_is_substring_and_case_insensitive(self):
        table = parse_markdown_tables(self.SAMPLE)[1]
        self.assertEqual(table.column("gates"), 1)
        with self.assertRaises(KeyError):
            table.column("wavelength")


class NumberParsingTests(unittest.TestCase):
    def test_markdown_emphasis_units_and_commas_are_stripped(self):
        self.assertEqual(parse_number("**64.8 mW**"), 64.8)
        self.assertEqual(parse_number("`1,024`"), 1024.0)
        self.assertEqual(parse_number("9.2x"), 9.2)
        self.assertEqual(parse_number("778.24 Gb/s"), 778.24)

    def test_a_cell_with_no_number_returns_none_not_zero(self):
        """Zero is a real value. 'no number here' must not read as 0.0."""

        self.assertIsNone(parse_number("cache at four kelvin"))
        self.assertIsNone(parse_number(""))
        self.assertEqual(parse_number("0"), 0.0)

    def test_a_digit_anywhere_in_a_prose_cell_is_still_returned(self):
        """Documented sharp edge: 'cache at 4 K' parses as 4.0.

        The checker must therefore never call parse_number on a verdict column.
        Winner columns are compared as strings for exactly this reason.
        """

        self.assertEqual(parse_number("cache at 4 K"), 4.0)

    def test_multiple_numbers_are_returned_in_order(self):
        self.assertEqual(parse_numbers("3.2 / 4.8 / **64.8 mW**"), [3.2, 4.8, 64.8])

    def test_negative_numbers_survive(self):
        self.assertEqual(parse_number("-1.2"), -1.2)


class PaperAgreementTests(unittest.TestCase):
    """The real paper against the committed artifacts."""

    def setUp(self):
        if not PAPER.exists():
            self.skipTest("paper draft not present")
        self.checks = check_paper(PAPER, RUNS)

    def test_every_check_group_is_actually_present(self):
        """Guards against a check silently finding no table and contributing nothing."""

        groups = {check.check_id.split(".")[0] for check in self.checks}
        for expected in (
            "repo",
            "constants",
            "packet_size",
            "scaling_limit",
            "realistic_load",
            "rt_reduction",
            "batching",
            "sensitivity",
            "cache",
            "compiler",
        ):
            self.assertIn(expected, groups, f"no checks produced for {expected}")

    def test_the_suite_checks_a_substantial_number_of_cells(self):
        self.assertGreater(
            len(self.checks),
            100,
            "a sharp drop here means a table stopped being found, not that the paper shrank",
        )

    def test_paper_and_model_agree(self):
        failures = [check for check in self.checks if not check.ok]
        detail = "\n".join(
            f"  {check.check_id}: paper={check.paper_value!r} model={check.computed_value!r} {check.detail}"
            for check in failures
        )
        self.assertEqual(
            failures,
            [],
            f"docs/paper-draft.md disagrees with the model in {len(failures)} place(s):\n{detail}",
        )


class NegativeControlTests(unittest.TestCase):
    """Break the paper on purpose; the checker must say so."""

    def setUp(self):
        if not PAPER.exists():
            self.skipTest("paper draft not present")
        self.text = PAPER.read_text(encoding="utf-8")

    def _check_mutated(self, old: str, new: str):
        self.assertTrue(
            old in self.text, f"fixture is stale: {old!r} no longer appears in the paper"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper-draft.md"
            path.write_text(self.text.replace(old, new, 1), encoding="utf-8", newline="\n")
            return check_paper(path, RUNS)

    def test_a_wrong_scaling_limit_is_caught(self):
        checks = self._check_mutated("| realistic | **17** |", "| realistic | **170** |")
        failed = [check for check in checks if not check.ok]
        self.assertTrue(failed, "changing the headline number produced no failure")
        self.assertTrue(
            any(check.check_id.startswith("scaling_limit.realistic") for check in failed),
            f"wrong check flagged: {[check.check_id for check in failed]}",
        )

    def test_a_wrong_power_figure_is_caught(self):
        checks = self._check_mutated("| 256 | 8 | 7869.7 mW | fail |", "| 256 | 8 | 786.9 mW | pass |")
        failed = {check.check_id for check in checks if not check.ok}
        self.assertIn("realistic_load.mw.256", failed)
        self.assertIn("realistic_load.verdict.256", failed)

    def test_a_deleted_table_reports_missing_rather_than_passing(self):
        """A table that vanishes must fail, not quietly stop being checked."""

        start = self.text.index("| ops/packet | frame bytes |")
        end = self.text.index("\n\n", start)
        mutilated = self.text[:start] + self.text[end:]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper-draft.md"
            path.write_text(mutilated, encoding="utf-8", newline="\n")
            checks = check_paper(path, RUNS)
        batching = [check for check in checks if check.check_id.startswith("batching")]
        self.assertEqual(len(batching), 1)
        self.assertFalse(batching[0].ok)
        self.assertIn("MISSING", batching[0].detail)

    def test_a_circuit_the_run_never_produced_is_caught(self):
        checks = self._check_mutated("| `ghz_16q` |", "| `ghz_32q` |")
        failed = [check for check in checks if not check.ok]
        self.assertTrue(
            any("does not produce" in check.detail for check in failed),
            f"unknown circuit not reported: {[check.detail for check in failed]}",
        )

    def test_a_regrounded_constant_the_paper_missed_is_caught(self):
        """The exact drift that already happened: a cryostat figure left behind.

        The aggressive cooling budget went 20 W -> 3.6 W during grounding and
        three documents kept saying 20 W. This is the check that would have
        caught it.
        """

        checks = self._check_mutated("| 3.6 W | **vendor**", "| 20.0 W | **vendor**")
        failed = {check.check_id for check in checks if not check.ok}
        self.assertIn("constants.cooling_budget_w_aggressive", failed)

    def test_a_wrong_sram_bound_is_caught_in_both_positions(self):
        """The value cell carries two numbers; both must be checked, not just the first."""

        checks = self._check_mutated(
            "| 0.05 assumed, **≤ 0.5 measured upper bound** |",
            "| 0.05 assumed, **≤ 5.0 measured upper bound** |",
        )
        failed = {check.check_id for check in checks if not check.ok}
        self.assertIn("constants.sram_mw_per_kb.1", failed)
        self.assertNotIn("constants.sram_mw_per_kb.0", failed)

    def test_a_flipped_placement_verdict_is_caught(self):
        checks = self._check_mutated(
            "| cache at 4 K | 0.9178 mW/KB |", "| memory at 300 K | 0.9178 mW/KB |"
        )
        failed = {check.check_id for check in checks if not check.ok}
        self.assertTrue(
            any(check_id.startswith("cache.winner") for check_id in failed),
            f"placement verdict flip not caught: {sorted(failed)}",
        )


class LicenceTests(unittest.TestCase):
    """Apache-2.0 compliance, checked rather than asserted in prose."""

    def test_license_file_exists_and_is_apache_2_0(self):
        text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("Apache License", text)
        self.assertIn("Version 2.0, January 2004", text)
        self.assertIn("Copyright 2026 Ibrahem Marwani", text)

    def test_license_text_is_unmodified_apart_from_the_copyright_line(self):
        """A licence with edited terms is not the licence it claims to be.

        Checked structurally rather than by hash so the test does not need
        network access: every operative section heading must be present and the
        template placeholder must be gone.
        """

        text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        for heading in (
            "1. Definitions.",
            "2. Grant of Copyright License.",
            "3. Grant of Patent License.",
            "4. Redistribution.",
            "5. Submission of Contributions.",
            "6. Trademarks.",
            "7. Disclaimer of Warranty.",
            "8. Limitation of Liability.",
            "9. Accepting Warranty or Additional Liability.",
        ):
            self.assertIn(heading, text, f"missing operative section: {heading}")
        self.assertNotIn("[name of copyright owner]", text)
        self.assertNotIn("[yyyy]", text)

    def test_notice_exists_and_scopes_the_patent_grant(self):
        """The NOTICE must not let a reader think Apache 3 covers third-party patents."""

        text = (REPO_ROOT / "NOTICE").read_text(encoding="utf-8")
        self.assertIn("Copyright 2026 Ibrahem Marwani", text)
        self.assertIn("12,079,690", text)
        self.assertIn("does not, and cannot, grant rights under patents held by third", text)

    def test_every_python_file_carries_an_spdx_header(self):
        missing = unlicensed_source_files(REPO_ROOT)
        self.assertEqual(missing, [], f"unlicensed source files: {missing}")

    def test_the_spdx_scan_can_actually_fail(self):
        """Negative control: a file without a header must be reported, not skipped."""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src" / "coldlinkq").mkdir(parents=True)
            (root / "src" / "coldlinkq" / "good.py").write_text(
                "# SPDX-License-Identifier: Apache-2.0\n'''doc'''\n", encoding="utf-8"
            )
            (root / "src" / "coldlinkq" / "bare.py").write_text("'''doc'''\n", encoding="utf-8")
            self.assertEqual(unlicensed_source_files(root), ["src/coldlinkq/bare.py"])

    def test_an_spdx_marker_buried_below_the_first_block_does_not_count(self):
        """A licence line halfway down a file is not a header."""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir(parents=True)
            (root / "tests" / "late.py").write_text(
                "'''doc'''\n\n# SPDX-License-Identifier: Apache-2.0\n", encoding="utf-8"
            )
            self.assertEqual(unlicensed_source_files(root), ["tests/late.py"])

    def test_a_wrong_fault_breaking_point_is_caught(self):
        text = PAPER.read_text(encoding="utf-8")
        row = "| `crosstalk_scale` | the Phase 4 schedule remains valid | 3 | 3.5 |"
        self.assertIn(row, text, "fixture is stale")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper-draft.md"
            path.write_text(text.replace(row, row.replace("| 3.5 |", "| 99 |"), 1),
                            encoding="utf-8", newline="\n")
            failed = {c.check_id for c in check_paper(path, RUNS) if not c.ok}
        self.assertIn("faults.breaking_point.crosstalk_scale", failed)

    def test_dropping_a_swept_axis_from_the_paper_is_caught(self):
        """An axis that was swept and not reported is a result quietly withheld."""

        text = PAPER.read_text(encoding="utf-8")
        row = "| `drift_scale` | calibration reports nominal or recovered | 1 | 1.5 |\n"
        self.assertIn(row, text, "fixture is stale")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper-draft.md"
            path.write_text(text.replace(row, "", 1), encoding="utf-8", newline="\n")
            failed = {c.check_id for c in check_paper(path, RUNS) if not c.ok}
        self.assertIn("faults.coverage", failed)

    def test_the_readme_headline_numbers_are_audited_not_just_written(self):
        """The README was the document nothing checked, and it was the one that
        went stale: it claimed a realistic limit of 10 while the model said 17."""

        ids = {check.check_id for check in check_paper(PAPER, RUNS)}
        self.assertIn("docs.readme.realistic_limit", ids)
        self.assertIn("docs.changelog.realistic_limit", ids)
        self.assertIn("docs.readme.coverage", ids)

    def test_a_stale_readme_number_fails_the_audit(self):
        """Negative control on a real file, by copying the whole repo layout the
        checker reads: README, CHANGELOG and the paper."""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "paper-draft.md").write_text(
                PAPER.read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
            )
            for name in ("README.md", "CHANGELOG.md"):
                (root / name).write_text(
                    (REPO_ROOT / name).read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
                )
            clean = [c for c in check_paper(root / "docs" / "paper-draft.md", RUNS)
                     if c.check_id.startswith("docs.") and not c.ok]
            self.assertEqual(clean, [], f"fixture is not clean to begin with: {clean}")

            readme = (root / "README.md").read_text(encoding="utf-8")
            self.assertIn("**17 qubits**", readme, "fixture is stale")
            (root / "README.md").write_text(
                readme.replace("**17 qubits**", "**170 qubits**", 1), encoding="utf-8", newline="\n"
            )
            failed = {c.check_id for c in check_paper(root / "docs" / "paper-draft.md", RUNS)
                      if not c.ok}
            self.assertIn("docs.readme.realistic_limit", failed)

    def test_a_deleted_readme_reports_missing_rather_than_passing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "paper-draft.md").write_text(
                PAPER.read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
            )
            checks = {c.check_id: c for c in check_paper(root / "docs" / "paper-draft.md", RUNS)}
            self.assertIn("docs.readme", checks)
            self.assertFalse(checks["docs.readme"].ok)
            self.assertIn("MISSING", checks["docs.readme"].detail)

    def test_a_renamed_headline_row_lowers_coverage_and_fails(self):
        """A row the matcher stops recognising must not read as 'nothing to check'."""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "paper-draft.md").write_text(
                PAPER.read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
            )
            gutted = "# ColdLink-Q\n\n| Result | Value |\n|---|---|\n| something else | 1 |\n"
            (root / "README.md").write_text(gutted, encoding="utf-8", newline="\n")
            checks = {c.check_id: c for c in check_paper(root / "docs" / "paper-draft.md", RUNS)}
            self.assertFalse(checks["docs.readme.coverage"].ok)

    def test_prose_that_reads_like_an_import_is_not_counted_as_a_dependency(self):
        """Regression. The scanner used to be a regex over line starts, so a
        docstring sentence wrapping onto a line beginning "from labelled
        calibration shots" registered `labelled` as a third-party dependency of
        a project whose headline claim is that it has none. It parses with `ast`
        now, which sees imports and not text that resembles one.
        """

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "src" / "coldlinkq"
            package.mkdir(parents=True)
            (package / "prose.py").write_text(
                '"""Re-estimates the centroids\n'
                "from labelled calibration shots, and can\n"
                "import a correction only within the bound.\n"
                '"""\n'
                "import json\n"
                "from . import sibling\n"
                "TEXT = 'from pandas import DataFrame'\n",
                encoding="utf-8",
            )
            self.assertEqual(_third_party_imports(package), [])

    def test_a_real_third_party_import_is_still_caught(self):
        """Positive control for the test above: the scanner must not be blind."""

        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "src" / "coldlinkq"
            package.mkdir(parents=True)
            (package / "dep.py").write_text(
                "import numpy\nfrom scipy.stats import norm\n", encoding="utf-8"
            )
            self.assertEqual(_third_party_imports(package), ["numpy", "scipy"])

    def test_the_shipped_package_has_no_third_party_imports(self):
        found = _third_party_imports(REPO_ROOT / "src" / "coldlinkq")
        self.assertEqual(found, [], f"undeclared dependencies: {found}")

    def test_a_missing_license_file_fails_the_paper_check(self):
        """Declaring a licence the repository does not ship must not pass."""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "src" / "coldlinkq").mkdir(parents=True)
            (root / "tests").mkdir()
            (root / "docs" / "paper-draft.md").write_text(
                "## 3\n\n| Property | Value |\n|---|---:|\n| Licence | Apache-2.0 |\n",
                encoding="utf-8",
                newline="\n",
            )
            checks = check_paper(root / "docs" / "paper-draft.md", root)
            licence = [c for c in checks if c.check_id == "repo.licence"]
            self.assertEqual(len(licence), 1)
            self.assertFalse(licence[0].ok)
            self.assertIn("MISSING", licence[0].detail)


class MvpCriteriaTests(unittest.TestCase):
    def test_all_six_criteria_are_met_on_the_committed_run(self):
        criteria = evaluate_mvp_criteria(RUNS)
        self.assertEqual(len(criteria), 6)
        unmet = [c for c in criteria if not c.passed]
        self.assertEqual(unmet, [], [c.to_dict() for c in unmet])

    def test_every_criterion_carries_evidence_not_just_a_boolean(self):
        for criterion in evaluate_mvp_criteria(RUNS):
            self.assertTrue(criterion.evidence.strip(), f"{criterion.name} has no evidence text")

    def test_criteria_fail_when_the_artifacts_are_absent(self):
        """Negative control: an empty runs/ must fail, not pass vacuously.

        Four of the six criteria are answered from artifacts. If they read a
        missing file as 'nothing wrong found', the suite would go green on a
        repository that had produced nothing at all.
        """

        with tempfile.TemporaryDirectory() as tmp:
            criteria = evaluate_mvp_criteria(Path(tmp))
            unmet = {c.name for c in criteria if not c.passed}
            self.assertIn("all assumptions are printed", unmet)
            self.assertIn("invalid schedules are rejected", unmet)
            self.assertIn("baseline vs proposed comparison is produced", unmet)
            self.assertIn("at least one failure case is demonstrated honestly", unmet)

    def test_determinism_and_packet_rejection_hold_without_any_artifacts(self):
        """These two are re-executed live, so they must pass on an empty runs/."""

        with tempfile.TemporaryDirectory() as tmp:
            passing = {c.name for c in evaluate_mvp_criteria(Path(tmp)) if c.passed}
            self.assertIn("simulator run is deterministic", passing)
            self.assertIn("invalid packets are rejected", passing)


class ClaimsTableTests(unittest.TestCase):
    def setUp(self):
        self.claims = build_claims_table(RUNS)

    def test_numeric_claims_are_read_from_the_artifacts(self):
        budgets = json.loads(
            (RUNS / "phase3b_budgets" / "budget_metrics.json").read_text(encoding="utf-8")
        )
        limit = budgets["scenarios"]["realistic"]["scaling_limit"]["max_feasible_qubits"]
        text = render_claims_table(self.claims)
        self.assertIn(f"exhausted at {limit} qubits", text)

    def test_the_unanswerable_questions_are_listed_not_omitted(self):
        unclaimed = [claim for claim in self.claims if claim.status == "unclaimed"]
        self.assertGreaterEqual(len(unclaimed), 3)
        joined = " ".join(claim.claim.lower() for claim in unclaimed)
        self.assertIn("fidelity", joined)
        self.assertIn("sram", joined)

    def test_budget_results_are_labelled_analytical_not_measured(self):
        """A budget model output is not a simulation measurement. The labels must not blur."""

        for claim in self.claims:
            if "power budget is exhausted" in claim.claim or "favourable assumption" in claim.claim:
                self.assertEqual(claim.status, "analytical estimate from stated assumptions")

    def test_no_claim_is_left_without_an_evidence_pointer(self):
        for claim in self.claims:
            self.assertTrue(claim.evidence.strip(), f"claim without evidence: {claim.claim}")


class SuiteTests(unittest.TestCase):
    def test_regenerate_writes_every_phase(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "runs"
            produced = regenerate_artifacts(root, (16, 64))
            self.assertEqual(
                set(produced),
                {
                    "phase2_demo",
                    "phase3_routing_thermal",
                    "phase3b_budgets",
                    "phase4_waveform_router",
                    "phase5_readout",
                    "phase6_compiler",
                    "phase8_faults",
                },
            )
            for name in produced:
                self.assertTrue((root / name / "summary.md").exists(), f"{name} wrote no summary")

    def test_missing_paper_is_a_failure_not_an_empty_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            report = run_benchmark_suite(root, (16,), write_report=False)
            self.assertFalse(report.passed)
            self.assertIn("MISSING", report.checks[0].detail)

    def test_summary_names_the_disagreements(self):
        report = BenchmarkReport(paper_path="docs/paper-draft.md")
        from coldlinkq.benchmarks import PaperCheck

        report.checks = [
            PaperCheck("a.b", "thing", 1.0, 2.0, False, "delta=-1"),
            PaperCheck("a.c", "other", 3.0, 3.0, True),
        ]
        text = render_benchmark_summary(report)
        self.assertIn("FAIL", text)
        self.assertIn("`a.b`", text)
        self.assertIn("Disagreements", text)

    def test_report_json_is_serializable(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run_benchmark_suite(
                REPO_ROOT, (16, 64), write_report=False, run_root=Path(tmp)
            )
        json.dumps(report.to_dict())
        self.assertTrue(report.passed, [c.to_dict() for c in report.failures])

    def test_the_suite_does_not_touch_the_committed_artifacts(self):
        """Regression: running the suite into a scratch root must leave runs/ alone.

        `write_report=False` is not enough - regeneration writes the per-phase
        artifacts regardless. An earlier version of the test above ran with a
        reduced qubit list over the real tree and truncated the committed
        Phase 3b tables from five rows to two.
        """

        target = RUNS / "phase3b_budgets" / "summary.md"
        before = target.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            run_benchmark_suite(REPO_ROOT, (16,), write_report=False, run_root=Path(tmp))
        self.assertEqual(before, target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
