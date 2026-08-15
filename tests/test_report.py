# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Tests for the Phase 7 static report.

The report is presentation, so the risk is not that it crashes - it is that it
renders something plausible and wrong, or quietly drops a section whose data it
failed to find. Both of those look like success. The tests below check that
missing data is VISIBLE, that the honesty labels survive rendering, and that
every chart is well-formed XML rather than a string that happens to start with
"<svg".
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq.report import (  # noqa: E402
    build_report,
    svg_bar_chart,
    svg_grouped_bar_chart,
    svg_line_chart,
    write_report_artifacts,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNS = REPO_ROOT / "runs"


class SvgTests(unittest.TestCase):
    def test_bar_chart_is_well_formed_xml(self):
        svg = svg_bar_chart(["a", "b"], [1.0, 2.0], "title", " q")
        ElementTree.fromstring(svg)

    def test_grouped_bar_chart_is_well_formed_xml(self):
        svg = svg_grouped_bar_chart(
            ["16q", "64q"], [("base", [18.0, 72.0]), ("prop", [6.0, 6.0])], "title"
        )
        ElementTree.fromstring(svg)

    def test_line_chart_is_well_formed_xml(self):
        svg = svg_line_chart([1.0, 2.0, 4.0], [9.2, 20.4, 32.8], "title", "x", "y")
        ElementTree.fromstring(svg)

    def test_labels_are_escaped_not_injected(self):
        """A label containing markup must not become markup."""

        svg = svg_bar_chart(["<script>x</script>"], [1.0], "t")
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)
        ElementTree.fromstring(svg)

    def test_empty_input_returns_empty_not_a_broken_chart(self):
        self.assertEqual(svg_bar_chart([], [], "t"), "")
        self.assertEqual(svg_line_chart([1.0], [1.0], "t"), "")
        self.assertEqual(svg_grouped_bar_chart([], [], "t"), "")

    def test_axis_ceiling_is_never_below_the_data(self):
        """A bar clipped by its own axis is a chart that lies."""

        svg = svg_bar_chart(["a"], [1959.0], "t")
        ticks = [float(m) for m in re.findall(r'class="axis" text-anchor="middle">([\d,]+)<', svg.replace(",", ""))]
        if ticks:
            self.assertGreaterEqual(max(ticks), 1959.0)

    def test_a_zero_value_still_renders_a_visible_bar(self):
        """Zero must be distinguishable from 'no bar drawn at all'."""

        svg = svg_bar_chart(["a", "b"], [0.0, 10.0], "t")
        self.assertEqual(svg.count("<rect"), 2)


class ReportContentTests(unittest.TestCase):
    def setUp(self):
        if not (RUNS / "phase3b_budgets" / "budget_metrics.json").exists():
            self.skipTest("run artifacts not present")
        self.html = build_report(RUNS)

    def test_no_none_leaked_into_a_rendered_cell(self):
        """`>None<` means a lookup missed and the page rendered the miss as data."""

        self.assertNotIn(">None<", self.html)

    def test_the_hardware_disclaimer_is_present_and_before_any_result(self):
        index_warning = self.html.index("No hardware was measured")
        index_first_section = self.html.index('<section id=')
        self.assertLess(index_warning, index_first_section)

    def test_the_prior_art_is_stated_on_the_page_itself(self):
        self.assertIn("12,079,690", self.html)

    def test_headline_numbers_come_from_the_artifacts(self):
        budgets = json.loads(
            (RUNS / "phase3b_budgets" / "budget_metrics.json").read_text(encoding="utf-8")
        )
        limit = budgets["scenarios"]["realistic"]["scaling_limit"]["max_feasible_qubits"]
        self.assertIn(f"<strong>{limit}</strong>", self.html)

    def test_every_chart_is_well_formed(self):
        for svg in re.findall(r"<svg .*?</svg>", self.html, re.S):
            ElementTree.fromstring(svg)

    def test_all_four_honesty_labels_can_render(self):
        for css_class in ("tag-measured", "tag-analytical", "tag-external", "tag-unclaimed"):
            self.assertIn(css_class, self.html)

    def test_unbuilt_views_are_listed_rather_than_omitted(self):
        """Doc 07 names eight views; a report that hides the missing ones is dishonest."""

        self.assertIn("What this report does not show", self.html)
        self.assertIn("not built", self.html)

    def test_page_is_self_contained_with_no_external_requests(self):
        for pattern in ("http://", "https://", "<script"):
            if pattern in ("http://", "https://"):
                # The SVG namespace URL is the only permitted occurrence.
                found = [
                    m for m in re.findall(rf'{pattern}[^"\s<)]+', self.html)
                    if "w3.org" not in m
                ]
                self.assertEqual(found, [], f"external reference in a static report: {found}")
            else:
                self.assertNotIn(pattern, self.html)


class MissingDataTests(unittest.TestCase):
    """Negative controls: an empty run folder must produce a page that says so."""

    def test_empty_run_root_still_renders_and_admits_the_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = build_report(Path(tmp))
        self.assertIn("No benchmark report available", html)
        self.assertIn("No budget metrics available", html)
        self.assertNotIn(">None<", html)

    def test_empty_run_root_does_not_fabricate_a_verdict(self):
        """No artifacts must mean no verdict pill RENDERED.

        Note the bare class name `pill-pass` is the wrong thing to search for: the
        stylesheet defines it unconditionally, so that assertion passes on a page
        that is covered in green PASS badges. Match the rendered element.
        """

        with tempfile.TemporaryDirectory() as tmp:
            html = build_report(Path(tmp))
        self.assertNotIn('<span class="pill ', html)
        # Positive control: the same assertion must FAIL on the real page, or it
        # is not testing anything.
        self.assertIn('<span class="pill ', build_report(RUNS))


class ArtifactTests(unittest.TestCase):
    def test_write_report_artifacts_reports_what_it_produced(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = write_report_artifacts(Path(tmp) / "report", RUNS)
            written = Path(result["path"])
            self.assertTrue(written.exists())
            self.assertGreater(result["charts"], 0)
            self.assertEqual(result["sections"], 7)
            self.assertEqual(written.read_text(encoding="utf-8"), build_report(RUNS))

    def test_output_is_deterministic(self):
        self.assertEqual(build_report(RUNS), build_report(RUNS))


if __name__ == "__main__":
    unittest.main()
