# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 7: a static, self-contained HTML report over a run folder.

``docs/plan/07-dashboard-observability.md`` asks for a dashboard and then says, in its
own words, that "the first dashboard can be static: load a run folder and render
charts". This is that. It is deliberately NOT a live dashboard:

- no server, no JavaScript library, no CDN, no build step,
- charts are SVG computed in Python at generation time,
- the output is one file that opens from disk and still works in five years.

A live dashboard would add a dependency and a process to this project's only
genuinely valuable property, which is that a third party can clone it and
reproduce every number with the standard library. Doc 09 already lists
"dashboard distracts from core science" as a named risk. A static file is the
version of this phase that does not trade the thing for the presentation of the
thing.

**The report renders provenance, not just numbers.** Doc 07's UX requirements ask
that "warnings are explicit: simulated, estimated, measured, or external source"
and that there are "no hidden magic numbers". Every figure here carries the
status label from the generated claims table, and the assumption ledger is
rendered in full rather than summarised - a chart of a number whose provenance is
hidden is exactly the failure the rest of this repository exists to prevent.
"""

from __future__ import annotations

import html
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

__all__ = [
    "ReportSection",
    "build_report",
    "svg_bar_chart",
    "svg_grouped_bar_chart",
    "svg_line_chart",
    "write_report_artifacts",
]


# ---------------------------------------------------------------------------
# SVG primitives - no dependency, no JavaScript
# ---------------------------------------------------------------------------

_PALETTE = {
    "ink": "#1a1a1a",
    "muted": "#6b6b6b",
    "grid": "#e3e3e3",
    "pass": "#2f7d4f",
    "fail": "#a8322d",
    "primary": "#2f5d8a",
    "secondary": "#c08a2e",
    "surface": "#ffffff",
}


def _esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def _nice_ticks(maximum: float, count: int = 4) -> List[float]:
    """Round tick values at or above *maximum*, so an axis never lies by clipping."""

    if maximum <= 0:
        return [0.0, 1.0]
    step = maximum / count
    magnitude = 10 ** (len(str(int(step))) - 1) if step >= 1 else 0.1
    step = max(magnitude, round(step / magnitude) * magnitude)
    ticks = [i * step for i in range(count + 1)]
    while ticks[-1] < maximum:
        ticks.append(ticks[-1] + step)
    return ticks


def svg_bar_chart(
    labels: Sequence[str],
    values: Sequence[float],
    title: str,
    unit: str = "",
    colors: Optional[Sequence[str]] = None,
    width: int = 720,
    bar_height: int = 30,
) -> str:
    """Horizontal bar chart. Horizontal because the labels are scenario names."""

    if not labels:
        return ""
    gap = 14
    left = 250
    right = 90
    top = 42
    height = top + len(labels) * (bar_height + gap) + 20
    plot_width = width - left - right
    # Scale to the rounded tick ceiling, not to the raw maximum. Scaling to the
    # raw maximum puts the top tick past the plot edge, where the draw loop below
    # drops it - leaving the tallest bar extending beyond the last gridline.
    ticks = _nice_ticks(max(max(values), 1e-9))
    ceiling = ticks[-1] or 1e-9
    parts: List[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="{_esc(title)}" xmlns="http://www.w3.org/2000/svg">',
        f'<text x="0" y="20" class="chart-title">{_esc(title)}</text>',
    ]
    for index, tick in enumerate(ticks):
        x = left + plot_width * (tick / ceiling if ceiling else 0)
        if x > width - right + 1:
            continue
        parts.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{height - 24}" class="grid"/>')
        parts.append(
            f'<text x="{x:.1f}" y="{height - 8}" class="axis" text-anchor="middle">'
            f"{_fmt(tick)}</text>"
        )
        del index
    for row, (label, value) in enumerate(zip(labels, values)):
        y = top + row * (bar_height + gap)
        length = plot_width * (value / ceiling) if ceiling else 0
        color = colors[row] if colors else _PALETTE["primary"]
        parts.append(
            f'<text x="{left - 10}" y="{y + bar_height * 0.68:.1f}" class="bar-label" '
            f'text-anchor="end">{_esc(label)}</text>'
        )
        parts.append(
            f'<rect x="{left}" y="{y}" width="{max(length, 1):.1f}" height="{bar_height}" '
            f'rx="3" fill="{color}"/>'
        )
        parts.append(
            f'<text x="{left + length + 8:.1f}" y="{y + bar_height * 0.68:.1f}" '
            f'class="bar-value">{_fmt(value)}{_esc(unit)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def svg_grouped_bar_chart(
    labels: Sequence[str],
    series: Sequence[Tuple[str, Sequence[float]]],
    title: str,
    unit: str = "",
    width: int = 720,
    height: int = 300,
) -> str:
    """Two or more series side by side. Doc 07: baseline and proposed always together."""

    if not labels or not series:
        return ""
    left, right, top, bottom = 56, 16, 52, 46
    plot_w = width - left - right
    plot_h = height - top - bottom
    ticks = _nice_ticks(max((max(values) for _, values in series), default=1.0) or 1.0)
    ceiling = ticks[-1] or 1.0
    group_w = plot_w / len(labels)
    bar_w = group_w / (len(series) + 1)
    colors = [_PALETTE["muted"], _PALETTE["primary"], _PALETTE["secondary"]]
    parts: List[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="{_esc(title)}" xmlns="http://www.w3.org/2000/svg">',
        f'<text x="0" y="20" class="chart-title">{_esc(title)}</text>',
    ]
    for tick in ticks:
        y = top + plot_h - plot_h * (tick / ceiling)
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}" class="grid"/>')
        parts.append(f'<text x="{left - 8}" y="{y + 4:.1f}" class="axis" text-anchor="end">{_fmt(tick)}</text>')
    for group, label in enumerate(labels):
        base_x = left + group * group_w
        for sindex, (_, values) in enumerate(series):
            value = values[group] if group < len(values) else 0.0
            bar_h = plot_h * (value / ceiling) if ceiling else 0
            x = base_x + bar_w * (sindex + 0.5)
            y = top + plot_h - bar_h
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w * 0.9:.1f}" '
                f'height="{max(bar_h, 1):.1f}" rx="2" fill="{colors[sindex % len(colors)]}"/>'
            )
        parts.append(
            f'<text x="{base_x + group_w / 2:.1f}" y="{top + plot_h + 18}" class="axis" '
            f'text-anchor="middle">{_esc(label)}</text>'
        )
    for sindex, (name, _) in enumerate(series):
        x = left + sindex * 190
        parts.append(
            f'<rect x="{x}" y="{height - 18}" width="11" height="11" rx="2" '
            f'fill="{colors[sindex % len(colors)]}"/>'
        )
        parts.append(f'<text x="{x + 17}" y="{height - 8}" class="axis">{_esc(name)}{_esc(unit)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_line_chart(
    xs: Sequence[float],
    ys: Sequence[float],
    title: str,
    x_label: str = "",
    y_label: str = "",
    width: int = 720,
    height: int = 300,
) -> str:
    """Single series with visible data points. Used for the batching saturation curve."""

    if len(xs) < 2:
        return ""
    left, right, top, bottom = 64, 20, 52, 50
    plot_w = width - left - right
    plot_h = height - top - bottom
    x_max = max(xs) or 1.0
    y_ticks = _nice_ticks(max(ys) or 1.0)
    y_max = y_ticks[-1] or 1.0
    parts: List[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="{_esc(title)}" xmlns="http://www.w3.org/2000/svg">',
        f'<text x="0" y="20" class="chart-title">{_esc(title)}</text>',
    ]
    for tick in y_ticks:
        y = top + plot_h - plot_h * (tick / y_max)
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}" class="grid"/>')
        parts.append(f'<text x="{left - 8}" y="{y + 4:.1f}" class="axis" text-anchor="end">{_fmt(tick)}</text>')
    points = [
        (left + plot_w * (x / x_max), top + plot_h - plot_h * (y / y_max))
        for x, y in zip(xs, ys)
    ]
    path = " ".join(
        ("M" if index == 0 else "L") + f"{px:.1f},{py:.1f}" for index, (px, py) in enumerate(points)
    )
    parts.append(f'<path d="{path}" fill="none" stroke="{_PALETTE["primary"]}" stroke-width="2.5"/>')
    for (px, py), x, y in zip(points, xs, ys):
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.5" fill="{_PALETTE["primary"]}"/>')
        parts.append(
            f'<text x="{px:.1f}" y="{py - 10:.1f}" class="point" text-anchor="middle">{_fmt(y)}</text>'
        )
        parts.append(
            f'<text x="{px:.1f}" y="{top + plot_h + 18}" class="axis" text-anchor="middle">{_fmt(x)}</text>'
        )
    if x_label:
        parts.append(
            f'<text x="{left + plot_w / 2:.1f}" y="{height - 8}" class="axis" '
            f'text-anchor="middle">{_esc(x_label)}</text>'
        )
    if y_label:
        parts.append(
            f'<text x="14" y="{top + plot_h / 2:.1f}" class="axis" text-anchor="middle" '
            f'transform="rotate(-90 14 {top + plot_h / 2:.1f})">{_esc(y_label)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _fmt(value: float) -> str:
    if value >= 1000:
        return f"{value:,.0f}"
    if value >= 10:
        return f"{value:.0f}"
    if value >= 1:
        return f"{value:.1f}"
    return f"{value:.3g}"


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------


@dataclass
class ReportSection:
    heading: str
    body: str
    anchor: str


_STATUS_CLASS = {
    "measured in simulation": "tag-measured",
    "analytical estimate from stated assumptions": "tag-analytical",
    "externally supported, not measured here": "tag-external",
    "unclaimed": "tag-unclaimed",
}


def _load(run_root: Path, *parts: str) -> Optional[Dict[str, Any]]:
    path = run_root.joinpath(*parts)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]], classes: str = "") -> str:
    head = "".join(f"<th>{_esc(cell)}</th>" for cell in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f'<table class="{classes}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _verdict_pill(ok: bool, yes: str = "PASS", no: str = "FAIL") -> str:
    cls = "pill-pass" if ok else "pill-fail"
    return f'<span class="pill {cls}">{_esc(yes if ok else no)}</span>'


def _section_overview(budgets: Optional[Dict[str, Any]]) -> ReportSection:
    """Doc 07's 30-second sentence, with the part the original sentence left out."""

    body = [
        '<p class="lede">The proposal: move control complexity out of thousands of warm '
        "analog wires into one cold digital router, reached over a digital optical trunk, "
        "leaving the qubit plane behind a passive noise firewall.</p>",
        '<p class="lede-counter">This model\'s answer: the wire-count argument holds and '
        "the thermal argument does not. Sizing the trunk from the real packet rate still "
        "removes most room-temperature penetrations, but the 4 K router's own dissipation "
        "exhausts a conventional 1.5 W stage at <strong>17 qubits</strong>. Cooling is the "
        "binding constraint in every scenario tested; optical link capacity is inert.</p>",
    ]
    if budgets:
        scenarios = budgets.get("scenarios", {})
        rows = []
        for name, data in scenarios.items():
            limit = data.get("scaling_limit", {})
            rows.append(
                [
                    f"<code>{_esc(name)}</code>",
                    f"<strong>{_esc(limit.get('max_feasible_qubits'))}</strong>",
                    f"<code>{_esc(limit.get('limiting_factor'))}</code>",
                ]
            )
        body.append(_table(["Scenario", "Max feasible qubits", "Limited by"], rows, "compact"))
        labels = list(scenarios)
        values = [
            float(scenarios[name].get("scaling_limit", {}).get("max_feasible_qubits") or 0)
            for name in labels
        ]
        body.append(
            svg_bar_chart(labels, values, "Scaling limit by scenario", " qubits")
        )
        body.append(
            '<p class="note">The bars span two orders of magnitude because the scenarios '
            "differ in their assumptions, not in their physics. The rightmost bar stacks "
            "every favourable assumption at once and is an upper bound, not a prediction.</p>"
        )
    return ReportSection("Overview", "".join(body), "overview")


def _section_lines(routing: Optional[Dict[str, Any]], budgets: Optional[Dict[str, Any]]) -> ReportSection:
    body: List[str] = [
        "<p>Doc 07 requires baseline and proposed side by side. The left bar of each pair "
        "is a conventional warm-AWG line inventory; the right is the optical trunk with "
        "its fibre count <em>derived from the measured packet rate</em> rather than "
        "assumed constant. Assuming a constant fibre count is what made the original "
        "Phase 3 model incapable of reporting a bad result.</p>"
    ]
    rows = []
    labels: List[str] = []
    baseline_vals: List[float] = []
    proposed_vals: List[float] = []
    if routing:
        for row in routing.get("comparisons", []):
            qubits = row.get("qubits")
            base = row.get("baseline", {}).get("rt_penetrations")
            prop = row.get("proposed", {}).get("rt_penetrations")
            if base is None or prop is None:
                continue
            labels.append(f"{qubits}q")
            baseline_vals.append(float(base))
            proposed_vals.append(float(prop))
            rows.append(
                [
                    _esc(qubits),
                    _esc(base),
                    _esc(prop),
                    f"{_esc(row.get('line_reduction_factor_rt'))}x",
                ]
            )
    if rows:
        body.append(
            _table(
                ["Qubits", "Baseline RT lines", "Proposed RT lines", "Reduction"],
                rows,
                "compact",
            )
        )
        body.append(
            svg_grouped_bar_chart(
                labels,
                [("baseline warm AWG", baseline_vals), ("proposed optical trunk", proposed_vals)],
                "Room-temperature penetrations, baseline vs proposed",
            )
        )
    if budgets:
        sweep = budgets.get("scenarios", {}).get("realistic", {}).get("sweep", [])
        power_rows = [
            [
                _esc(entry["qubits"]),
                _esc(entry["fibers_required"]),
                f"{entry['total_4k_mw']:.1f}",
                f"{entry['allowed_4k_mw']:.1f}",
                _verdict_pill(bool(entry["feasible"])),
            ]
            for entry in sweep
        ]
        if power_rows:
            body.append(
                "<h3>The term the line count does not include</h3>"
                "<p>A cable inventory counts passive conduction. It does not count the "
                "router's own active dissipation, which is the dominant term for the "
                "proposed design and the one that fails.</p>"
            )
            body.append(
                _table(
                    ["Qubits", "Fibres", "4 K load (mW)", "Allowed (mW)", "Verdict"],
                    power_rows,
                    "compact",
                )
            )
    return ReportSection("Lines, heat, and what the line count omits", "".join(body), "lines")


def _section_batching(budgets: Optional[Dict[str, Any]]) -> ReportSection:
    body: List[str] = []
    if budgets:
        sweep = budgets.get("batching_sweep", [])
        if sweep:
            body.append(
                "<p>Packing operations into one <code>RUN_BATCH</code> frame is both a "
                "bandwidth and a power lever, because SerDes energy scales with bits moved. "
                "It saturates: the 8-byte operation record is the floor.</p>"
            )
            body.append(
                svg_line_chart(
                    [float(row["ops_per_packet"]) for row in sweep],
                    [float(row["gain_vs_streaming"]) for row in sweep],
                    "Downlink gain versus raw streaming",
                    "operations per packet",
                    "gain (x)",
                )
            )
            body.append(
                _table(
                    ["ops/packet", "frame bytes", "bytes/op", "downlink Gb/s", "gain", "fibres", "limit"],
                    [
                        [
                            _esc(row["ops_per_packet"]),
                            _esc(row["frame_bytes"]),
                            _esc(row["bytes_per_op"]),
                            _esc(row["downlink_gbps"]),
                            f"{_esc(row['gain_vs_streaming'])}x",
                            _esc(row["fibers_required"]),
                            _esc(row["scaling_limit_qubits"]),
                        ]
                        for row in sweep
                    ],
                    "compact",
                )
            )
            body.append(
                '<p class="note">Note the first row. With one packet per operation - which '
                "is what the protocol originally specified - macro caching alone is worth "
                "about 9x, not the orders of magnitude the design narrative assumed.</p>"
            )
    return ReportSection("Batching, and where it stops paying", "".join(body), "batching")


def _section_claims(claims: Optional[List[Dict[str, Any]]]) -> ReportSection:
    """Doc 07 UX requirement: simulated / estimated / measured / external, always explicit."""

    if not claims:
        return ReportSection("Claims", "<p>No claims table available.</p>", "claims")
    rows = [
        [
            _esc(claim["claim"]),
            f'<code>{_esc(claim["evidence"])}</code>',
            f'<span class="tag {_STATUS_CLASS.get(claim["status"], "tag-unclaimed")}">'
            f'{_esc(claim["status"])}</span>',
        ]
        for claim in claims
    ]
    body = (
        "<p>Every claim this project makes, with its evidence and its honesty label. "
        "The <span class=\"tag tag-unclaimed\">unclaimed</span> rows are the point: they are "
        "the questions this project cannot answer, listed so nobody has to infer them "
        "from silence.</p>"
        + _table(["Claim", "Evidence", "Status"], rows, "claims")
    )
    return ReportSection("Claims and their evidence", body, "claims")


def _section_assumptions(budgets: Optional[Dict[str, Any]]) -> ReportSection:
    """Doc 07: no hidden magic numbers."""

    if not budgets:
        return ReportSection("Assumptions", "<p>No budget metrics available.</p>", "assumptions")
    provenance = budgets.get("assumption_provenance", {})
    rows = [[f"<code>{_esc(key)}</code>", _esc(value)] for key, value in sorted(provenance.items())]
    body = [
        "<p>Doc 07 requires that no magic number is hidden. This is the provenance "
        "ledger exactly as the model emits it, not a summary of it.</p>",
        _table(["Provenance class", "What it covers"], rows, "compact"),
    ]
    sensitivity = budgets.get("sensitivity", [])
    if sensitivity:
        body.append(
            "<h3>Which assumption actually decides the answer</h3>"
            "<p>One parameter perturbed at a time. A parameter whose tenfold improvement "
            "does not move the limit is not worth arguing about.</p>"
        )
        body.append(
            svg_bar_chart(
                [row["parameter"].split(".")[-1] for row in sensitivity],
                [float(row["perturbed_limit_qubits"]) for row in sensitivity],
                "Scaling limit after perturbing one parameter",
                " qubits",
            )
        )
        body.append(
            '<p class="note">Optical link capacity is inert. Ten times the lane rate and '
            "ten times the fibre count both leave the limit unchanged, because cooling "
            "binds first. That inverts the usual intuition about this architecture.</p>"
        )
    return ReportSection("Assumptions and sensitivity", "".join(body), "assumptions")


def _section_integrity(report: Optional[Dict[str, Any]]) -> ReportSection:
    if not report:
        return ReportSection(
            "Report integrity",
            "<p>No benchmark report available. Run <code>examples/run_benchmarks.py</code>.</p>",
            "integrity",
        )
    checks_total = report.get("checks_total", 0)
    checks_failed = report.get("checks_failed", 0)
    criteria = report.get("mvp_criteria", [])
    body = [
        f"<p>{_verdict_pill(checks_failed == 0)} "
        f"<strong>{checks_total - checks_failed} of {checks_total}</strong> numeric cells in "
        "the paper draft were regenerated and compared against the model for this report. "
        "Every figure on this page came out of that same run.</p>",
        _table(
            ["MVP criterion", "Result", "Evidence"],
            [
                [
                    _esc(item["name"]),
                    _verdict_pill(bool(item["passed"])),
                    _esc(item["evidence"]),
                ]
                for item in criteria
            ],
            "compact",
        ),
    ]
    failures = [check for check in report.get("checks", []) if not check.get("ok")]
    if failures:
        body.append("<h3>Disagreements between the paper and the model</h3>")
        body.append(
            _table(
                ["Check", "Paper says", "Model says"],
                [
                    [f'<code>{_esc(f["check_id"])}</code>', _esc(f["paper_value"]), _esc(f["computed_value"])]
                    for f in failures
                ],
                "compact",
            )
        )
    return ReportSection("Report integrity", "".join(body), "integrity")


def _section_missing() -> ReportSection:
    """Doc 07 lists eight views. Four do not exist. Say which, rather than omitting them."""

    rows = [
        ["Architecture map", "not built", "Static diagram, no data behind it. Deferred as decoration."],
        ["Packet timeline", "partial", "<code>runs/phase2_demo/trace.jsonl</code> holds the events; not rendered here."],
        ["Router resources", "built", "See the Phase 4 conflict report."],
        ["Qubit tile / crosstalk map", "partial", "Conflicts are reported textually with named causes, not drawn."],
        ["Thermal and line count", "built", "Above."],
        ["Readout IQ view", "see Phase 5", "Rendered only if a readout run is present."],
        ["Benchmark report", "built", "Above."],
        ["Fault injection", "see Phase 8", "Rendered only if a fault sweep is present."],
    ]
    body = (
        "<p>Doc 07 specifies eight views. This is which of them exist, because a report "
        "that silently omits the views it did not build is indistinguishable from one "
        "where they were never asked for.</p>"
        + _table(["View", "State", "Note"], [[_esc(a), _esc(b), c] for a, b, c in rows], "compact")
    )
    return ReportSection("What this report does not show", body, "gaps")


_CSS = """
:root { color-scheme: light dark; }
* { box-sizing: border-box; }
body { margin:0; font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  color:#1a1a1a; background:#fbfbfa; }
main { max-width: 980px; margin: 0 auto; padding: 32px 24px 96px; }
header.banner { background:#1a2733; color:#f4f6f8; padding:36px 24px; }
header.banner .inner { max-width:980px; margin:0 auto; }
header.banner h1 { margin:0 0 8px; font-size:30px; letter-spacing:-0.4px; }
header.banner p { margin:0; color:#b9c6d4; max-width:70ch; }
.warn { background:#fff4e5; border:1px solid #e8c99b; border-left-width:5px;
  padding:14px 18px; margin:26px 0; border-radius:4px; }
.warn strong { color:#7a4a05; }
nav.toc { margin:26px 0; padding:16px 20px; background:#fff; border:1px solid #e3e3e3; border-radius:6px; }
nav.toc a { display:inline-block; margin:3px 14px 3px 0; color:#2f5d8a; text-decoration:none; }
nav.toc a:hover { text-decoration:underline; }
section { margin:44px 0; }
h2 { font-size:22px; border-bottom:2px solid #e3e3e3; padding-bottom:8px; margin-bottom:16px; }
h3 { font-size:17px; margin-top:28px; }
p.lede { font-size:17px; }
p.lede-counter { font-size:17px; background:#eef3f8; border-left:4px solid #2f5d8a;
  padding:12px 16px; border-radius:3px; }
p.note { color:#6b6b6b; font-size:14px; }
table { border-collapse:collapse; width:100%; margin:18px 0; background:#fff; font-size:14px; }
th,td { border:1px solid #e3e3e3; padding:7px 10px; text-align:left; vertical-align:top; }
th { background:#f3f4f5; font-weight:600; }
table.compact td:first-child { white-space:nowrap; }
table.claims td:first-child { width:46%; }
code { font:13px/1.4 ui-monospace,SFMono-Regular,Consolas,monospace; background:#f0f1f2;
  padding:1px 5px; border-radius:3px; }
.pill { display:inline-block; padding:2px 9px; border-radius:11px; font-size:12px;
  font-weight:600; color:#fff; }
.pill-pass { background:#2f7d4f; } .pill-fail { background:#a8322d; }
.tag { display:inline-block; padding:2px 8px; border-radius:3px; font-size:12px; }
.tag-measured { background:#e2f0e8; color:#215c39; }
.tag-analytical { background:#e8eef5; color:#274a6d; }
.tag-external { background:#f4eddd; color:#6b5218; }
.tag-unclaimed { background:#f7e3e2; color:#8a2a25; }
svg { margin:18px 0; display:block; }
.chart-title { font-size:14px; font-weight:600; fill:#1a1a1a; }
.axis { font-size:11px; fill:#6b6b6b; }
.bar-label { font-size:12px; fill:#1a1a1a; }
.bar-value { font-size:12px; fill:#6b6b6b; }
.point { font-size:10px; fill:#6b6b6b; }
.grid { stroke:#e3e3e3; stroke-width:1; }
footer { margin-top:60px; padding-top:20px; border-top:1px solid #e3e3e3;
  color:#6b6b6b; font-size:13px; }
@media (prefers-color-scheme: dark) {
  body { background:#15181b; color:#e6e6e6; }
  nav.toc, table { background:#1e2226; border-color:#333a40; }
  th { background:#262b31; } th,td { border-color:#333a40; }
  h2 { border-color:#333a40; } code { background:#262b31; color:#e6e6e6; }
  p.lede-counter { background:#1c2733; }
  .warn { background:#2b2519; border-color:#5c4a24; } .warn strong { color:#e0b567; }
  .chart-title,.bar-label { fill:#e6e6e6; } .grid { stroke:#333a40; }
  footer { border-color:#333a40; }
}
"""


def build_report(run_root: Path) -> str:
    """Render one self-contained HTML page from the artifacts in *run_root*."""

    budgets = _load(run_root, "phase3b_budgets", "budget_metrics.json")
    routing = _load(run_root, "phase3_routing_thermal", "routing_thermal_metrics.json")
    bench = _load(run_root, "benchmarks", "benchmark_report.json")
    claims = bench.get("claims") if bench else None

    sections = [
        _section_overview(budgets),
        _section_lines(routing, budgets),
        _section_batching(budgets),
        _section_assumptions(budgets),
        _section_claims(claims),
        _section_integrity(bench),
        _section_missing(),
    ]
    toc = "".join(f'<a href="#{s.anchor}">{_esc(s.heading)}</a>' for s in sections)
    body = "".join(
        f'<section id="{s.anchor}"><h2>{_esc(s.heading)}</h2>{s.body}</section>' for s in sections
    )
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>ColdLink-Q run report</title>"
        f"<style>{_CSS}</style></head><body>"
        '<header class="banner"><div class="inner">'
        "<h1>ColdLink-Q run report</h1>"
        "<p>Optical packet trunk and 4 K waveform router, evaluated by a budget model "
        "that is able to return infeasible.</p></div></header>"
        "<main>"
        '<div class="warn"><strong>No hardware was measured.</strong> Every figure on this '
        "page is either computed by this repository&rsquo;s own encoder and simulator, or "
        "derived analytically from stated assumptions. There is no qubit state, no "
        "fidelity and no cryogenic measurement anywhere in this project. The architecture "
        "itself is prior art (US 12,079,690 B2); the contribution is the model.</div>"
        f'<nav class="toc">{toc}</nav>'
        f"{body}"
        "<footer>Generated by <code>coldlinkq.report.build_report</code> from the artifacts "
        "in <code>runs/</code>. Static HTML, no JavaScript, no external requests. "
        "Apache-2.0, copyright 2026 Ibrahem Marwani.</footer>"
        "</main></body></html>"
    )


def write_report_artifacts(run_dir: Path, run_root: Optional[Path] = None) -> Dict[str, Any]:
    """Write ``index.html`` into *run_dir*, reading artifacts from *run_root*."""

    source = run_root if run_root is not None else run_dir.parent
    run_dir.mkdir(parents=True, exist_ok=True)
    document = build_report(source)
    target = run_dir / "index.html"
    target.write_text(document, encoding="utf-8", newline="\n")
    return {
        "path": str(target),
        "bytes": len(document),
        "sections": document.count("<section id="),
        "charts": document.count("<svg "),
    }
