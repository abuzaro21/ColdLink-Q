# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 8: one-command benchmark suite, and a drift check against the paper.

Two jobs, and the second one is the reason this file exists.

**Job 1 - regenerate every artifact from one entry point.** ``10-paper-and-open-
source-package.md`` says the package is shareable when a third party can clone
it and reproduce the main report. Five separate example scripts is not that.
``run_benchmark_suite`` calls the same ``write_*_artifacts`` functions the
example scripts call, so there is exactly one implementation of each phase and
no chance of the suite and the scripts drifting apart.

**Job 2 - check the paper against the artifacts, number by number.** Every
result in ``docs/paper-draft.md`` is a transcription of a generated file. A
transcription is a copy, and a copy goes stale silently: the model changes, the
run is regenerated, and the prose keeps asserting the old figure with total
confidence. That already happened in this project - the README claimed a
realistic limit of 10 qubits and an aggressive bound of 4472 for several
sessions after grounding moved them to 17 and 1959, and nothing detected it
because nothing was comparing the two.

So the checker parses the paper's own Markdown tables and compares each cell
against a freshly computed value. It does NOT re-state the expected numbers in
Python - that would just move the copy, not remove it. The paper is the only
place a number is written down by hand, and this file's job is to prove that
what is written there is what the code produces.

Design notes:

- Tables are located by their **header signature**, not by section number, so
  renumbering a section does not silently disable a check.
- A check that cannot find its table reports ``MISSING``, which is a failure.
  Silently skipping an unfindable table would let someone delete a table and
  see a green suite - the same "absence looks like success" failure this
  repository keeps finding elsewhere.
- Tolerances are per-check and explicit. Rounded display values (the paper
  prints 9.2x, the model computes 9.2) need a real tolerance; integers do not.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .budget import (
    SRAM_MEASURED_UPPER_MW_PER_KB,
    LinkBudgetConfig,
    PowerBudgetConfig,
    aggressive_scenario,
    batching_sweep,
    cache_placement_comparison,
    evaluate_architecture,
    find_scaling_limit,
    measured_packet_bytes,
    optimistic_power_config,
    sensitivity_analysis,
    write_budget_artifacts,
)
from .compiler import write_compiler_artifacts
from .faults import write_fault_artifacts
from .protocol import AUTH_TAG_LEN, BATCH_OP_LEN, HEADER_LEN, MAX_BATCH_OPS
from .readout import write_readout_artifacts
from .report import write_report_artifacts
from .simulator import write_demo_artifacts
from .thermal import compare_architectures, write_comparison_artifacts
from .waveform import write_waveform_demo_artifacts

__all__ = [
    "BenchmarkReport",
    "Claim",
    "MarkdownTable",
    "MvpCriterion",
    "PaperCheck",
    "build_claims_table",
    "check_paper",
    "evaluate_mvp_criteria",
    "find_table",
    "parse_markdown_tables",
    "parse_number",
    "regenerate_artifacts",
    "render_benchmark_summary",
    "render_claims_table",
    "run_benchmark_suite",
]

DEFAULT_QUBIT_COUNTS: Tuple[int, ...] = (16, 64, 256, 1024, 4096)


# ---------------------------------------------------------------------------
# Markdown table parsing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarkdownTable:
    """One pipe table, with the heading it appeared under."""

    heading: str
    header: Tuple[str, ...]
    rows: Tuple[Tuple[str, ...], ...]

    def column(self, name: str) -> int:
        """Index of the column whose header contains *name* (case-insensitive)."""

        needle = name.strip().lower()
        for index, cell in enumerate(self.header):
            if needle in cell.strip().lower():
                return index
        raise KeyError(f"no column matching {name!r} in {self.header!r}")


def _split_row(line: str) -> Tuple[str, ...]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return tuple(cell.strip() for cell in stripped.split("|"))


_SEPARATOR = re.compile(r"^\s*\|?[\s:\-|]+\|?\s*$")


def _is_separator(line: str) -> bool:
    return "|" in line and "-" in line and bool(_SEPARATOR.match(line))


def parse_markdown_tables(text: str) -> List[MarkdownTable]:
    """Extract every pipe table, tagged with its nearest preceding heading."""

    tables: List[MarkdownTable] = []
    lines = text.splitlines()
    heading = ""
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            index += 1
            continue
        is_table_head = (
            "|" in line
            and index + 1 < len(lines)
            and _is_separator(lines[index + 1])
            and not _is_separator(line)
        )
        if not is_table_head:
            index += 1
            continue
        header = _split_row(line)
        index += 2
        rows: List[Tuple[str, ...]] = []
        while index < len(lines) and "|" in lines[index] and lines[index].strip():
            rows.append(_split_row(lines[index]))
            index += 1
        tables.append(MarkdownTable(heading=heading, header=header, rows=tuple(rows)))
    return tables


def find_table(tables: Sequence[MarkdownTable], *header_fragments: str) -> Optional[MarkdownTable]:
    """First table whose header contains every fragment, in any column.

    Header-signature matching, not section numbers: renumbering section 5.3 must
    not quietly turn its check off.
    """

    wanted = [fragment.strip().lower() for fragment in header_fragments]
    for table in tables:
        joined = " | ".join(cell.lower() for cell in table.header)
        if all(fragment in joined for fragment in wanted):
            return table
    return None


_NUMBER = re.compile(r"-?\d+(?:[\d,]*\d)?(?:\.\d+)?")


def parse_number(cell: str) -> Optional[float]:
    """First number in *cell*, ignoring Markdown emphasis, units and commas."""

    cleaned = cell.replace("**", "").replace("`", "")
    match = _NUMBER.search(cleaned)
    if match is None:
        return None
    return float(match.group(0).replace(",", ""))


def parse_numbers(cell: str) -> List[float]:
    """Every number in *cell*, in order. For cells like ``3.2 / 4.8 / 64.8 mW``."""

    cleaned = cell.replace("**", "").replace("`", "")
    return [float(token.replace(",", "")) for token in _NUMBER.findall(cleaned)]


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


@dataclass
class PaperCheck:
    check_id: str
    description: str
    paper_value: Any
    computed_value: Any
    ok: bool
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check_id": self.check_id,
            "description": self.description,
            "paper_value": self.paper_value,
            "computed_value": self.computed_value,
            "ok": self.ok,
            "detail": self.detail,
        }


def _compare(
    check_id: str,
    description: str,
    paper: Any,
    computed: Any,
    tolerance: float = 0.0,
) -> PaperCheck:
    if paper is None:
        return PaperCheck(check_id, description, None, computed, False, "no value parsed from paper")
    if isinstance(paper, (int, float)) and isinstance(computed, (int, float)):
        ok = abs(float(paper) - float(computed)) <= tolerance
        detail = "" if ok else f"delta={float(paper) - float(computed):+.6g} tolerance={tolerance}"
    else:
        ok = paper == computed
        detail = "" if ok else "values differ"
    return PaperCheck(check_id, description, paper, computed, ok, detail)


def _missing(check_id: str, description: str) -> PaperCheck:
    return PaperCheck(
        check_id,
        description,
        None,
        None,
        False,
        "MISSING: no table in the paper matches this check's header signature",
    )


def _scenario_configs(label: str) -> Tuple[LinkBudgetConfig, PowerBudgetConfig]:
    """Map a paper scenario label onto the configs that produce it."""

    lowered = label.lower()
    if "aggressive" in lowered:
        return aggressive_scenario()
    power = optimistic_power_config() if "optimistic" in lowered else PowerBudgetConfig()
    # "batched" as well as "32-way": the paper spells the scenario one way and
    # the README another, and a label the mapper does not recognise silently
    # returns the UNBATCHED config - which is not an error, just a wrong number.
    # That exact miss produced a batching gain of 1.0x on its first run.
    batched = "32-way" in lowered or "batched" in lowered
    link = LinkBudgetConfig(ops_per_packet=32) if batched else LinkBudgetConfig()
    return link, power


def _check_packet_sizes(tables: Sequence[MarkdownTable]) -> List[PaperCheck]:
    table = find_table(tables, "field", "bytes")
    if table is None:
        return [_missing("packet_sizes", "OPQCP wire sizes (paper section 3.1)")]
    raw = measured_packet_bytes(authenticated=False)
    authed = measured_packet_bytes(authenticated=True)
    expected: Dict[str, int] = {
        "header": HEADER_LEN,
        "hmac": AUTH_TAG_LEN,
        "run_macro, unauthenticated": raw["run_macro_bytes"],
        "run_macro, authenticated": authed["run_macro_bytes"],
        "measure, authenticated": authed["measure_bytes"],
        "operation record": BATCH_OP_LEN,
        "maximum operations": MAX_BATCH_OPS,
    }
    checks: List[PaperCheck] = []
    for row in table.rows:
        label = row[0].replace("`", "").replace("**", "").strip().lower()
        for key, value in expected.items():
            if key in label:
                checks.append(
                    _compare(
                        f"packet_size.{key.replace(' ', '_').replace(',', '')}",
                        f"wire size: {row[0]}",
                        parse_number(row[1]),
                        float(value),
                    )
                )
                break
    if not checks:
        return [_missing("packet_sizes", "OPQCP wire sizes (paper section 3.1)")]
    return checks


def _check_scaling_limits(tables: Sequence[MarkdownTable]) -> List[PaperCheck]:
    table = find_table(tables, "scenario", "max feasible qubits", "limited by")
    if table is None:
        return [_missing("scaling_limits", "scaling limit per scenario (paper section 5.1)")]
    checks: List[PaperCheck] = []
    for row in table.rows:
        label = row[0]
        link, power = _scenario_configs(label)
        limit = find_scaling_limit(link, power)
        checks.append(
            _compare(
                f"scaling_limit.{_slug(label)}",
                f"max feasible qubits: {label}",
                parse_number(row[1]),
                float(limit["max_feasible_qubits"]),
            )
        )
        checks.append(
            PaperCheck(
                f"scaling_limit_cause.{_slug(label)}",
                f"binding constraint: {label}",
                row[2].strip(),
                str(limit["limiting_factor"]),
                _limiting_matches(row[2], str(limit["limiting_factor"])),
            )
        )
    return checks


def _limiting_matches(paper_cell: str, computed: str) -> bool:
    """The paper writes '4 K cooling budget'; the model returns '4K_cooling_budget'."""

    normalize = lambda text: re.sub(r"[^a-z]", "", text.lower())  # noqa: E731
    return normalize(paper_cell) == normalize(computed)


def _check_realistic_load(tables: Sequence[MarkdownTable]) -> List[PaperCheck]:
    table = find_table(tables, "qubits", "fibres", "4 k load", "verdict")
    if table is None:
        return [_missing("realistic_load", "realistic 4 K load table (paper section 5.1)")]
    checks: List[PaperCheck] = []
    for row in table.rows:
        qubits = parse_number(row[0])
        if qubits is None:
            continue
        verdict = evaluate_architecture(int(qubits))
        checks.append(
            _compare(
                f"realistic_load.fibres.{int(qubits)}",
                f"fibres required at {int(qubits)} qubits",
                parse_number(row[1]),
                float(verdict.fibers_required),
            )
        )
        checks.append(
            _compare(
                f"realistic_load.mw.{int(qubits)}",
                f"4 K load at {int(qubits)} qubits",
                parse_number(row[2]),
                round(verdict.total_4k_mw, 1),
                tolerance=0.05,
            )
        )
        paper_pass = "pass" in row[3].strip().lower()
        checks.append(
            PaperCheck(
                f"realistic_load.verdict.{int(qubits)}",
                f"feasibility at {int(qubits)} qubits",
                "pass" if paper_pass else "fail",
                "pass" if verdict.feasible else "fail",
                paper_pass == verdict.feasible,
            )
        )
    return checks


def _check_rt_reduction(tables: Sequence[MarkdownTable]) -> List[PaperCheck]:
    table = find_table(tables, "rt line reduction, constant fibres", "derived from packet rate")
    if table is None:
        return [_missing("rt_reduction", "room-temperature line reduction (paper section 5.2)")]
    checks: List[PaperCheck] = []
    for row in table.rows:
        qubits = parse_number(row[0])
        if qubits is None:
            continue
        naive = compare_architectures(int(qubits))
        budgeted = compare_architectures(int(qubits), derive_fibers=True)
        checks.append(
            _compare(
                f"rt_reduction.constant.{int(qubits)}",
                f"RT reduction with constant fibres at {int(qubits)} qubits",
                parse_number(row[1]),
                round(float(naive["line_reduction_factor_rt"]), 4),
                tolerance=0.05,
            )
        )
        checks.append(
            _compare(
                f"rt_reduction.derived.{int(qubits)}",
                f"RT reduction with derived fibres at {int(qubits)} qubits",
                parse_number(row[2]),
                round(float(budgeted["line_reduction_factor_rt"]), 4),
                tolerance=0.05,
            )
        )
        checks.append(
            _compare(
                f"rt_reduction.mw.{int(qubits)}",
                f"4 K active power at {int(qubits)} qubits",
                parse_number(row[3]),
                round(float(budgeted["active_4k_verdict"]["total_4k_mw"])),
                tolerance=1.0,
            )
        )
    return checks


def _check_batching(tables: Sequence[MarkdownTable]) -> List[PaperCheck]:
    table = find_table(tables, "ops/packet", "frame bytes", "vs raw streaming", "scaling limit")
    if table is None:
        return [_missing("batching", "RUN_BATCH sweep (paper section 5.3)")]
    rows = {int(row["ops_per_packet"]): row for row in batching_sweep()}
    checks: List[PaperCheck] = []
    for row in table.rows:
        ops = parse_number(row[0])
        if ops is None or int(ops) not in rows:
            checks.append(
                PaperCheck(
                    f"batching.{row[0]}",
                    "RUN_BATCH sweep row",
                    row[0],
                    None,
                    False,
                    "paper lists an ops/packet value the sweep does not compute",
                )
            )
            continue
        computed = rows[int(ops)]
        checks.append(
            _compare(
                f"batching.frame_bytes.{int(ops)}",
                f"frame bytes at {int(ops)} ops/packet",
                parse_number(row[1]),
                float(computed["frame_bytes"]),
            )
        )
        checks.append(
            _compare(
                f"batching.bytes_per_op.{int(ops)}",
                f"bytes per op at {int(ops)} ops/packet",
                parse_number(row[2]),
                float(computed["bytes_per_op"]),
                tolerance=0.002,
            )
        )
        checks.append(
            _compare(
                f"batching.downlink_gbps.{int(ops)}",
                f"downlink at {int(ops)} ops/packet",
                parse_number(row[3]),
                float(computed["downlink_gbps"]),
                tolerance=0.01,
            )
        )
        checks.append(
            _compare(
                f"batching.gain.{int(ops)}",
                f"gain vs streaming at {int(ops)} ops/packet",
                parse_number(row[4]),
                float(computed["gain_vs_streaming"]),
                tolerance=0.05,
            )
        )
        checks.append(
            _compare(
                f"batching.fibres.{int(ops)}",
                f"fibres at {int(ops)} ops/packet",
                parse_number(row[5]),
                float(computed["fibers_required"]),
            )
        )
        checks.append(
            _compare(
                f"batching.limit.{int(ops)}",
                f"scaling limit at {int(ops)} ops/packet",
                parse_number(row[6]),
                float(computed["scaling_limit_qubits"]),
            )
        )
    return checks


def _check_sensitivity(tables: Sequence[MarkdownTable]) -> List[PaperCheck]:
    table = find_table(tables, "parameter", "factor", "perturbed limit", "gain")
    if table is None:
        return [_missing("sensitivity", "single-parameter sensitivity (paper section 5.4)")]
    rows = {row["parameter"].split(".")[-1]: row for row in sensitivity_analysis()}
    checks: List[PaperCheck] = []
    for row in table.rows:
        name = row[0].replace("`", "").strip().split(".")[-1]
        computed = rows.get(name)
        if computed is None:
            checks.append(
                PaperCheck(
                    f"sensitivity.{name}",
                    "sensitivity row",
                    name,
                    None,
                    False,
                    "paper names a parameter the analysis does not perturb",
                )
            )
            continue
        checks.append(
            _compare(
                f"sensitivity.limit.{name}",
                f"perturbed limit for {name}",
                parse_number(row[2]),
                float(computed["perturbed_limit_qubits"]),
            )
        )
        checks.append(
            _compare(
                f"sensitivity.gain.{name}",
                f"limit gain for {name}",
                parse_number(row[3]),
                float(computed["limit_gain"]),
                tolerance=0.005,
            )
        )
    return checks


def _check_cache_placement(tables: Sequence[MarkdownTable]) -> List[PaperCheck]:
    table = find_table(tables, "4 k cache", "300 k memory", "winner", "break-even")
    if table is None:
        return [_missing("cache_placement", "cache placement comparison (paper section 6)")]
    rows = {
        int(row["qubits"]): row
        for row in cache_placement_comparison(
            (16, 64, 256, 1024),
            LinkBudgetConfig(ops_per_packet=32),
            optimistic_power_config(),
        )
    }
    checks: List[PaperCheck] = []
    for row in table.rows:
        qubits = parse_number(row[0])
        if qubits is None or int(qubits) not in rows:
            continue
        computed = rows[int(qubits)]
        paper_4k = parse_numbers(row[1])
        paper_300k = parse_numbers(row[2])
        if len(paper_4k) == 3:
            for value, key, label in zip(
                paper_4k,
                ("sram_mw", "serdes_mw", "total_4k_mw"),
                ("SRAM", "SerDes", "total"),
            ):
                checks.append(
                    _compare(
                        f"cache.4k.{key}.{int(qubits)}",
                        f"4 K cache {label} at {int(qubits)} qubits",
                        value,
                        round(float(computed["cached_4k"][key]), 1),
                        tolerance=0.05,
                    )
                )
        if len(paper_300k) == 2:
            for value, key, label in zip(
                paper_300k, ("serdes_mw", "total_4k_mw"), ("SerDes", "total")
            ):
                checks.append(
                    _compare(
                        f"cache.300k.{key}.{int(qubits)}",
                        f"300 K memory {label} at {int(qubits)} qubits",
                        value,
                        round(float(computed["memory_at_300k"][key]), 1),
                        tolerance=0.05,
                    )
                )
        paper_winner = "cache_at_4k" if "4 k" in row[3].lower() else "memory_at_300k"
        checks.append(
            PaperCheck(
                f"cache.winner.{int(qubits)}",
                f"placement winner at {int(qubits)} qubits",
                paper_winner,
                computed["winner"],
                paper_winner == computed["winner"],
            )
        )
        checks.append(
            _compare(
                f"cache.breakeven.{int(qubits)}",
                f"SRAM break-even at {int(qubits)} qubits",
                parse_number(row[4]),
                float(computed["sram_breakeven_mw_per_kb"]),
                tolerance=0.0002,
            )
        )
    return checks


def _check_compiler(tables: Sequence[MarkdownTable], run_root: Path) -> List[PaperCheck]:
    table = find_table(tables, "circuit", "gates", "makespan", "executed as intended")
    if table is None:
        return [_missing("compiler", "compiler circuit table (paper section 8)")]
    metrics_path = run_root / "phase6_compiler" / "metrics.json"
    if not metrics_path.exists():
        return [
            PaperCheck(
                "compiler",
                "compiler circuit table (paper section 8)",
                None,
                None,
                False,
                f"MISSING artifact: {metrics_path}",
            )
        ]
    data = json.loads(metrics_path.read_text(encoding="utf-8"))
    by_name = {entry["name"]: entry for entry in data["circuits"]}
    checks: List[PaperCheck] = []
    columns = [
        (1, "gate_count", "gates", 0.0),
        (2, "layer_count", "layers", 0.0),
        (3, "makespan_ticks", "makespan", 0.0),
        (4, "total_packets", "packets", 0.0),
        (5, "total_wire_bytes", "wire bytes", 0.0),
    ]
    for row in table.rows:
        name = row[0].replace("`", "").strip()
        entry = by_name.get(name)
        if entry is None:
            checks.append(
                PaperCheck(
                    f"compiler.{name}",
                    "compiler circuit row",
                    name,
                    None,
                    False,
                    "paper names a circuit the run does not produce",
                )
            )
            continue
        metrics = entry["compile"]["metrics"]
        for index, key, label, tolerance in columns:
            checks.append(
                _compare(
                    f"compiler.{name}.{key}",
                    f"{name} {label}",
                    parse_number(row[index]),
                    float(metrics[key]),
                    tolerance,
                )
            )
        checks.append(
            _compare(
                f"compiler.{name}.hit_rate",
                f"{name} cache hit rate",
                parse_number(row[6]),
                round(float(metrics["macro_cache"]["hit_rate"]), 2),
                tolerance=0.005,
            )
        )
        paper_intent = row[7].strip().lower().startswith("true")
        checks.append(
            PaperCheck(
                f"compiler.{name}.matches_intent",
                f"{name} executed as intended",
                paper_intent,
                bool(entry["simulate"]["matches_intent"]),
                paper_intent == bool(entry["simulate"]["matches_intent"]),
            )
        )
    return checks


def _check_constants(tables: Sequence[MarkdownTable]) -> List[PaperCheck]:
    """The assumption ledger in section 4.1, against the configs it describes.

    This table is the paper's whole credibility argument - every result is
    downstream of it. It is also the easiest thing in the document to leave
    behind when a constant is regrounded, which has already happened once here
    (the aggressive cryostat went 20 W -> 3.6 W and three documents kept saying
    20 W).
    """

    table = find_table(tables, "constant", "value", "provenance")
    if table is None:
        return [_missing("constants", "grounded constants ledger (paper section 4.1)")]
    realistic = PowerBudgetConfig()
    optimistic = optimistic_power_config()
    _, aggressive_power = aggressive_scenario()
    link = LinkBudgetConfig()
    expected: Dict[str, List[float]] = {
        "waveform_mw_per_qubit`, realistic": [realistic.waveform_mw_per_qubit],
        "waveform_mw_per_qubit`, optimistic": [optimistic.waveform_mw_per_qubit],
        "serdes_pj_per_bit`, realistic": [realistic.serdes_pj_per_bit],
        "serdes_pj_per_bit`, optimistic": [optimistic.serdes_pj_per_bit],
        "lane_rate_gbps": [link.lane_rate_gbps],
        "cooling_budget_w`, conventional": [realistic.cooling_budget_w],
        "cooling_budget_w`, aggressive": [aggressive_power.cooling_budget_w],
        "sram_mw_per_kb": [realistic.sram_mw_per_kb, SRAM_MEASURED_UPPER_MW_PER_KB],
    }
    checks: List[PaperCheck] = []
    for row in table.rows:
        label = row[0].replace("**", "").strip().lower()
        for key, values in expected.items():
            if key.lower() not in label:
                continue
            found = parse_numbers(row[1])
            if len(found) != len(values):
                checks.append(
                    PaperCheck(
                        f"constants.{_slug(key)}",
                        f"constant: {row[0]}",
                        row[1],
                        values,
                        False,
                        f"expected {len(values)} number(s) in the value cell, parsed {found}",
                    )
                )
                break
            for index, (paper_value, computed) in enumerate(zip(found, values)):
                suffix = "" if len(values) == 1 else f".{index}"
                checks.append(
                    _compare(
                        f"constants.{_slug(key)}{suffix}",
                        f"constant: {row[0]}",
                        paper_value,
                        float(computed),
                    )
                )
            break
    if not checks:
        return [_missing("constants", "grounded constants ledger (paper section 4.1)")]
    return checks


def _third_party_imports(src_dir: Path) -> List[str]:
    """Top-level imports in the package that are not in the standard library.

    ``sys.stdlib_module_names`` is the interpreter's own list, so this does not
    need a hand-maintained allowlist that would rot.

    Parsed with ``ast``, not with a regular expression. The regex this replaced
    matched any line beginning with ``from`` or ``import`` including inside
    docstrings, so a sentence reading "re-estimates centroids / from labelled
    calibration shots" registered ``labelled`` as a third-party dependency of a
    zero-dependency project. ``ast`` sees imports and nothing that merely looks
    like one.
    """

    import ast
    import sys

    stdlib = set(getattr(sys, "stdlib_module_names", ()))
    local = {path.stem for path in src_dir.glob("*.py")}
    found: set[str] = set()
    for path in sorted(src_dir.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            roots: List[str] = []
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                # level > 0 is a relative import, which is by definition local.
                if node.level == 0 and node.module:
                    roots = [node.module.split(".")[0]]
            for root in roots:
                if root and root not in stdlib and root not in local and root != "coldlinkq":
                    found.add(root)
    return sorted(found)


SPDX_MARKER = "SPDX-License-Identifier: Apache-2.0"
LICENCE_SPDX_ID = "Apache-2.0"


def unlicensed_source_files(repo_root: Path) -> List[str]:
    """Every .py under coldlink-q whose first block lacks the SPDX identifier.

    A new module added without a header is silently unlicensed, and that is
    invisible: the file imports, the tests pass, and only a downstream licence
    scanner ever notices. Counting them is the cheapest possible guard.
    """

    missing: List[str] = []
    for pattern in ("src/coldlinkq/*.py", "tests/*.py", "examples/*.py"):
        for path in sorted(repo_root.glob(pattern)):
            head = path.read_text(encoding="utf-8").split("\n\n", 1)[0]
            if SPDX_MARKER not in head:
                missing.append(str(path.relative_to(repo_root)).replace("\\", "/"))
    return missing


def _check_repo_facts(tables: Sequence[MarkdownTable], repo_root: Path) -> List[PaperCheck]:
    """Module count, test count, dependency count and licence, counted not remembered."""

    table = find_table(tables, "property", "value")
    if table is None:
        return [_missing("repo", "repository facts table (paper section 3)")]
    src_dir = repo_root / "src" / "coldlinkq"
    tests_dir = repo_root / "tests"
    modules = sorted(path for path in src_dir.glob("*.py") if path.name != "__init__.py")
    test_count = sum(
        len(re.findall(r"^\s*def test_", path.read_text(encoding="utf-8"), re.MULTILINE))
        for path in sorted(tests_dir.glob("test_*.py"))
    )
    third_party = _third_party_imports(src_dir)
    unlicensed = unlicensed_source_files(repo_root)
    expected: Dict[str, Tuple[float, str]] = {
        "source modules": (float(len(modules)), ", ".join(path.stem for path in modules)),
        "tests": (float(test_count), f"{test_count} `def test_` definitions under tests/"),
        "third-party dependencies": (
            float(len(third_party)),
            ", ".join(third_party) or "none outside the standard library",
        ),
        "source files missing an spdx header": (
            float(len(unlicensed)),
            ", ".join(unlicensed) or "every .py carries the SPDX identifier",
        ),
    }
    checks: List[PaperCheck] = []
    for row in table.rows:
        label = row[0].strip().lower()
        if "licence" in label or "license" in label:
            checks.append(_check_licence_row(row, repo_root))
            continue
        for key, (value, detail) in expected.items():
            if key in label:
                check = _compare(f"repo.{_slug(key)}", f"{row[0]} count", parse_number(row[1]), value)
                if not check.ok:
                    check.detail = f"{check.detail}; counted: {detail}"
                checks.append(check)
                break
    if not checks:
        return [_missing("repo", "repository facts table (paper section 3)")]
    return checks


def _check_licence_row(row: Sequence[str], repo_root: Path) -> PaperCheck:
    """The paper names a licence; a LICENSE file must exist and be that licence."""

    declared = row[1].replace("`", "").replace("**", "").strip()
    licence_path = repo_root / "LICENSE"
    if not licence_path.exists():
        return PaperCheck(
            "repo.licence",
            "declared licence",
            declared,
            None,
            False,
            f"MISSING: {licence_path} does not exist, so the declared licence is unbacked",
        )
    text = licence_path.read_text(encoding="utf-8")
    is_apache = "Apache License" in text and "Version 2.0, January 2004" in text
    has_copyright = "Copyright 2026 Ibrahem Marwani" in text
    notice_exists = (repo_root / "NOTICE").exists()
    problems: List[str] = []
    if declared != LICENCE_SPDX_ID:
        problems.append(f"paper declares {declared!r}, expected {LICENCE_SPDX_ID!r}")
    if not is_apache:
        problems.append("LICENSE is not the Apache License 2.0 text")
    if not has_copyright:
        problems.append("LICENSE appendix does not carry the copyright line")
    if not notice_exists:
        problems.append("NOTICE file is absent")
    return PaperCheck(
        "repo.licence",
        "declared licence",
        declared,
        LICENCE_SPDX_ID,
        not problems,
        "; ".join(problems),
    )


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _headline_facts() -> Dict[str, float]:
    """The numbers a reader meets first, computed fresh.

    Keyed by a stable slug rather than by row position, so reordering a table in
    a document cannot silently re-point a check at a different number.
    """

    realistic = find_scaling_limit(*_scenario_configs("realistic"))
    aggressive = find_scaling_limit(*_scenario_configs("aggressive upper bound"))
    optimistic = find_scaling_limit(*_scenario_configs("optimistic"))
    batched = find_scaling_limit(*_scenario_configs("optimistic batched"))
    cache = cache_placement_comparison()
    at_1024 = next((row for row in cache if row["qubits"] == 1024), cache[-1])
    return {
        "realistic_limit": float(realistic["max_feasible_qubits"]),
        "aggressive_limit": float(aggressive["max_feasible_qubits"]),
        "optimistic_limit": float(optimistic["max_feasible_qubits"]),
        "optimistic_batched_limit": float(batched["max_feasible_qubits"]),
        "batching_gain": round(
            float(batched["max_feasible_qubits"]) / float(optimistic["max_feasible_qubits"]), 1
        ),
        "sram_breakeven_mw_per_kb": float(at_1024["sram_breakeven_mw_per_kb"]),
        "sram_measured_upper_mw_per_kb": float(SRAM_MEASURED_UPPER_MW_PER_KB),
        "cache_margin": round(
            float(at_1024["sram_breakeven_mw_per_kb"]) / float(SRAM_MEASURED_UPPER_MW_PER_KB), 1
        ),
    }


# Row label -> (slug, which cell of the row carries the number). A document's
# headline table is matched by row TEXT, so a renamed row reports MISSING rather
# than passing against the wrong value.
_HEADLINE_ROWS: Tuple[Tuple[str, str], ...] = (
    ("realistic", "realistic_limit"),
    ("stacked", "aggressive_limit"),
    ("favourable", "aggressive_limit"),
    ("batch", "batching_gain"),
    ("measured sram upper bound", "cache_margin"),
    ("measured upper bound", "cache_margin"),
)


def _check_faults(tables: Sequence[MarkdownTable], run_root: Path) -> List[PaperCheck]:
    """Section 8.5's breaking-point table against the generated sweep.

    Read from the artifact rather than recomputed here: re-running the sweep
    inside the audit would take five seconds and, worse, would compare the paper
    against a SECOND run whose stochastic axes may land elsewhere. The artifact
    is the thing the paper was written from, so it is the thing to check against.
    """

    table = find_table(tables, "axis", "criterion", "breaks at")
    if table is None:
        return [_missing("faults", "fault-injection breaking points (paper section 8.5)")]
    path = run_root / "phase8_faults" / "metrics.json"
    if not path.exists():
        return [_missing("faults", "runs/phase8_faults/metrics.json")]
    data = json.loads(path.read_text(encoding="utf-8"))
    by_axis = {axis["axis"]: axis for axis in data["axes"]}

    checks: List[PaperCheck] = []
    seen = 0
    for row in table.rows:
        name = row[0].replace("`", "").strip()
        axis = by_axis.get(name)
        if axis is None:
            checks.append(
                PaperCheck(
                    f"faults.unknown.{_slug(name)}",
                    f"paper names an axis the sweep does not produce: {name}",
                    name, None, False,
                    f"known axes: {sorted(by_axis)}",
                )
            )
            continue
        seen += 1
        checks.append(
            _compare(
                f"faults.breaking_point.{name}",
                f"breaking point: {name}",
                parse_number(row[-1]),
                axis["breaking_point"],
            )
        )
        passing = [r["value"] for r in axis["rows"] if r["passed"]]
        checks.append(
            _compare(
                f"faults.last_passing.{name}",
                f"last passing value: {name}",
                parse_number(row[-2]),
                passing[-1] if passing else None,
            )
        )
    checks.append(
        PaperCheck(
            "faults.coverage",
            "every swept axis appears in the paper",
            float(seen),
            float(len(by_axis)),
            seen == len(by_axis),
            f"paper lists {seen} of {len(by_axis)} swept axes; a swept axis missing "
            "from the paper is a result that was run and not reported",
        )
    )
    return checks


def _check_reader_facing_docs(repo_root: Path) -> List[PaperCheck]:
    """Audit README.md and CHANGELOG.md, not only the paper.

    The paper is audited cell by cell, which is exactly why the stale numbers
    that survived longest were the ones in the README - it was the document
    nothing checked, and it claimed a realistic limit of 10 qubits while the
    model said 17. A reader meets the README first and the paper possibly never.

    This is deliberately NOT a full table audit: it locates each document's
    headline table by header signature, matches rows by a distinctive substring
    of their label, and compares the number. A row whose label changes is
    reported as MISSING and FAILS, on the same rule as everywhere else - a check
    that cannot find its subject must never contribute a silent zero.
    """

    facts = _headline_facts()
    checks: List[PaperCheck] = []
    for filename, signature in (
        ("README.md", ("result", "value")),
        ("CHANGELOG.md", ("claim", "value")),
    ):
        path = repo_root / filename
        slug = filename.split(".")[0].lower()
        if not path.exists():
            checks.append(_missing(f"docs.{slug}", f"{filename} is absent"))
            continue
        table = find_table(parse_markdown_tables(path.read_text(encoding="utf-8")), *signature)
        if table is None:
            checks.append(_missing(f"docs.{slug}", f"{filename} headline table"))
            continue
        matched = 0
        for label, key in _HEADLINE_ROWS:
            for row in table.rows:
                if label not in row[0].lower():
                    continue
                value = parse_number(row[-1])
                if value is None:
                    continue
                matched += 1
                checks.append(
                    _compare(
                        f"docs.{slug}.{key}",
                        f"{filename}: {row[0].strip()}",
                        value,
                        facts[key],
                        tolerance=0.05,
                    )
                )
                break
        checks.append(
            PaperCheck(
                f"docs.{slug}.coverage",
                f"{filename} headline table was actually audited",
                float(matched),
                None,
                matched >= 3,
                f"matched {matched} headline row(s); fewer than 3 means the table stopped "
                "being recognised, not that the document got shorter",
            )
        )
    return checks


CHECKS: Tuple[str, ...] = (
    "repo",
    "docs",
    "faults",
    "constants",
    "packet_sizes",
    "scaling_limits",
    "realistic_load",
    "rt_reduction",
    "batching",
    "sensitivity",
    "cache_placement",
    "compiler",
)


def check_paper(paper_path: Path, run_root: Path) -> List[PaperCheck]:
    """Compare every checkable table in the paper against freshly computed values."""

    text = paper_path.read_text(encoding="utf-8")
    tables = parse_markdown_tables(text)
    checks: List[PaperCheck] = []
    repo_root = paper_path.resolve().parents[1]
    checks.extend(_check_repo_facts(tables, repo_root))
    checks.extend(_check_reader_facing_docs(repo_root))
    checks.extend(_check_constants(tables))
    checks.extend(_check_packet_sizes(tables))
    checks.extend(_check_scaling_limits(tables))
    checks.extend(_check_realistic_load(tables))
    checks.extend(_check_rt_reduction(tables))
    checks.extend(_check_batching(tables))
    checks.extend(_check_sensitivity(tables))
    checks.extend(_check_cache_placement(tables))
    checks.extend(_check_compiler(tables, run_root))
    checks.extend(_check_faults(tables, run_root))
    return checks


# ---------------------------------------------------------------------------
# MVP pass/fail criteria (from docs/plan/08-validation-benchmarks.md)
# ---------------------------------------------------------------------------


@dataclass
class MvpCriterion:
    name: str
    passed: bool
    evidence: str

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "passed": self.passed, "evidence": self.evidence}


def _load(run_root: Path, *parts: str) -> Optional[Dict[str, Any]]:
    path = run_root.joinpath(*parts)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate_mvp_criteria(run_root: Path) -> List[MvpCriterion]:
    """The six pass/fail bullets Phase 8's plan document names, checked from artifacts.

    Each one is answered by re-reading what the run actually produced, not by a
    developer ticking a box. Determinism and packet rejection are re-executed
    live because no artifact records them.
    """

    criteria: List[MvpCriterion] = []

    # 1. Deterministic simulator run.
    from .simulator import (
        CryoRouter4K,
        EventSimulator,
        OpticalLink,
        WarmController,
        demo_packets,
    )

    def _trace_once() -> str:
        sim = EventSimulator(seed=7)
        warm = sim.add(WarmController())
        link = sim.add(OpticalLink(latency_ticks=50, jitter_ticks=3))
        sim.add(CryoRouter4K(max_amplitude=1.0))
        assert isinstance(warm, WarmController)
        assert isinstance(link, OpticalLink)
        warm.schedule_packets(
            demo_packets(), send_start_tick=0, spacing_ticks=10, link_name=link.name
        )
        sim.run()
        return json.dumps(sim.trace, sort_keys=True)

    first, second = _trace_once(), _trace_once()
    criteria.append(
        MvpCriterion(
            "simulator run is deterministic",
            first == second,
            "two runs at seed 7 produce byte-identical traces"
            if first == second
            else "traces diverge at the same seed",
        )
    )

    # 2. All assumptions printed.
    budgets = _load(run_root, "phase3b_budgets", "budget_metrics.json")
    has_provenance = bool(budgets and budgets.get("assumption_provenance"))
    criteria.append(
        MvpCriterion(
            "all assumptions are printed",
            has_provenance,
            "budget_metrics.json carries assumption_provenance"
            if has_provenance
            else "no provenance block found in budget_metrics.json",
        )
    )

    # 3. Invalid packets are rejected.
    from .protocol import CrcError, decode_frame, make_run_macro

    packet = make_run_macro(1, 1, 3, 300, "X90_Q0")
    frame = bytearray(packet.encode())
    frame[HEADER_LEN + 2] ^= 0xFF
    try:
        decode_frame(bytes(frame))
    except CrcError:
        rejected = True
        evidence = "a single flipped payload byte raises CrcError"
    except Exception as exc:  # pragma: no cover - any rejection counts, but name it
        rejected = True
        evidence = f"corrupted frame rejected as {type(exc).__name__}"
    else:
        rejected = False
        evidence = "a corrupted frame decoded without error"
    criteria.append(MvpCriterion("invalid packets are rejected", rejected, evidence))

    # 4. Invalid schedules are rejected.
    waveform = _load(run_root, "phase4_waveform_router", "waveform_conflict_report.json")
    schedule_rejected = bool(
        waveform
        and waveform.get("invalid_schedule", {}).get("valid") is False
        and waveform.get("valid_schedule", {}).get("valid") is True
    )
    criteria.append(
        MvpCriterion(
            "invalid schedules are rejected",
            schedule_rejected,
            "the invalid schedule reports valid=false while the valid one reports true"
            if schedule_rejected
            else "the waveform report does not separate valid from invalid",
        )
    )

    # 5. Baseline vs proposed comparison produced.
    routing = _load(run_root, "phase3_routing_thermal", "routing_thermal_metrics.json")
    has_comparison = bool(routing)
    criteria.append(
        MvpCriterion(
            "baseline vs proposed comparison is produced",
            has_comparison,
            "runs/phase3_routing_thermal/routing_thermal_metrics.json"
            if has_comparison
            else "no routing/thermal comparison artifact",
        )
    )

    # 6. At least one failure case demonstrated honestly.
    failures: List[str] = []
    if budgets:
        for name, scenario in budgets.get("scenarios", {}).items():
            if any(not row.get("feasible", True) for row in scenario.get("sweep", [])):
                failures.append(f"budget scenario `{name}` reports feasible=false")
                break
    compiler = _load(run_root, "phase6_compiler", "metrics.json")
    if compiler:
        unguarded = compiler.get("cache_pressure_study", {}).get("unguarded", {})
        if unguarded.get("matches_intent") is False:
            failures.append(
                "the unguarded cache-pressure run reports matches_intent=false "
                f"({unguarded.get('cache_hazards')} hazards)"
            )
    criteria.append(
        MvpCriterion(
            "at least one failure case is demonstrated honestly",
            bool(failures),
            "; ".join(failures) if failures else "every artifact reports success",
        )
    )

    return criteria


# ---------------------------------------------------------------------------
# Claims table (format from docs/plan/08-validation-benchmarks.md)
# ---------------------------------------------------------------------------


@dataclass
class Claim:
    claim: str
    evidence: str
    status: str

    def to_dict(self) -> Dict[str, Any]:
        return {"claim": self.claim, "evidence": self.evidence, "status": self.status}


STATUS_MEASURED = "measured in simulation"
STATUS_ANALYTICAL = "analytical estimate from stated assumptions"
STATUS_EXTERNAL = "externally supported, not measured here"
STATUS_UNCLAIMED = "unclaimed"


def build_claims_table(run_root: Path) -> List[Claim]:
    """Every claim this project makes, with its evidence and its honesty label.

    Claims whose numbers come from an artifact read that artifact, so a claim
    cannot keep asserting a figure the run no longer produces. The last four
    rows are the ones with no evidence, and they are listed for that reason -
    a claims table that only lists supported claims is an advertisement.
    """

    claims: List[Claim] = []
    budgets = _load(run_root, "phase3b_budgets", "budget_metrics.json")
    routing = _load(run_root, "phase3_routing_thermal", "routing_thermal_metrics.json")
    compiler = _load(run_root, "phase6_compiler", "metrics.json")
    demo = _load(run_root, "phase2_demo", "metrics.json")
    waveform = _load(run_root, "phase4_waveform_router", "waveform_conflict_report.json")

    if routing:
        rows = routing.get("comparisons", routing.get("rows", []))
        row_64 = next((row for row in rows if row.get("qubits") == 64), None)
        if row_64:
            claims.append(
                Claim(
                    f"{row_64['line_reduction_factor_rt']}x fewer room-temperature lines at "
                    "64 qubits, with a constant fibre count",
                    "runs/phase3_routing_thermal/routing_thermal_metrics.json",
                    STATUS_ANALYTICAL,
                )
            )
    budgeted_1024 = compare_architectures(1024, derive_fibers=True)
    claims.append(
        Claim(
            "Sizing the trunk from the real packet rate cuts that reduction at 1024 qubits "
            f"to {budgeted_1024['line_reduction_factor_rt']}x",
            "thermal.compare_architectures(1024, derive_fibers=True)",
            STATUS_ANALYTICAL,
        )
    )
    if budgets:
        realistic = budgets["scenarios"]["realistic"]["scaling_limit"]
        aggressive = budgets["scenarios"]["aggressive_upper_bound"]["scaling_limit"]
        claims.append(
            Claim(
                f"The 4 K power budget is exhausted at {realistic['max_feasible_qubits']} qubits "
                "under realistic per-block assumptions",
                "runs/phase3b_budgets/budget_metrics.json",
                STATUS_ANALYTICAL,
            )
        )
        claims.append(
            Claim(
                "Stacking every favourable assumption reaches "
                f"{aggressive['max_feasible_qubits']} qubits, still cooling-limited",
                "runs/phase3b_budgets/budget_metrics.json",
                STATUS_ANALYTICAL,
            )
        )
        sweep_rows = budgets.get("batching_sweep", [])
        best = max(sweep_rows, key=lambda row: row["gain_vs_streaming"]) if sweep_rows else None
        if best:
            claims.append(
                Claim(
                    f"RUN_BATCH saturates at {best['gain_vs_streaming']}x versus raw streaming, "
                    f"at {best['ops_per_packet']} ops per packet",
                    "runs/phase3b_budgets/budget_metrics.json",
                    STATUS_ANALYTICAL,
                )
            )
        cache_rows = budgets.get("cache_placement", [])
        if cache_rows:
            row = cache_rows[-1]
            breakeven = row["sram_breakeven_mw_per_kb"]
            bound = row.get("sram_measured_upper_mw_per_kb")
            claims.append(
                Claim(
                    "Caching pulse macros at 4 K beats keeping memory at 300 K under these "
                    f"assumptions; 4 K SRAM would have to reach {breakeven} mW/KB to flip it",
                    "runs/phase3b_budgets/budget_metrics.json",
                    STATUS_ANALYTICAL,
                )
            )
            if bound:
                claims.append(
                    Claim(
                        f"That verdict survives the measured upper bound on 4 K SRAM "
                        f"({bound} mW/KB) by {round(breakeven / bound, 2)}x - "
                        f"survives_measured_upper_bound="
                        f"{row.get('survives_measured_upper_bound')}",
                        "Prathapan et al., ESSCIRC 2022 (arXiv:2211.02017), 32 KB SRAM at "
                        "4 K, digital block 8-16 mW",
                        STATUS_EXTERNAL,
                    )
                )
    if demo:
        claims.append(
            Claim(
                f"No missed deadlines in the Phase 2 scenario ({demo['missed_deadlines']} missed "
                f"of {demo['packets_executed']} executed)",
                "runs/phase2_demo/metrics.json",
                STATUS_MEASURED,
            )
        )
    if waveform:
        invalid = waveform.get("invalid_schedule", {}).get("metrics", {})
        claims.append(
            Claim(
                f"Invalid schedules are rejected with named causes "
                f"({invalid.get('hard_conflicts')} hard, {invalid.get('soft_conflicts')} soft)",
                "runs/phase4_waveform_router/waveform_conflict_report.json",
                STATUS_MEASURED,
            )
        )
    if compiler:
        unguarded = compiler.get("cache_pressure_study", {}).get("unguarded", {})
        claims.append(
            Claim(
                "A stale macro-slot reference is caught rather than silently executed "
                f"({unguarded.get('cache_hazards')} hazards refused, matches_intent="
                f"{unguarded.get('matches_intent')})",
                "runs/phase6_compiler/metrics.json",
                STATUS_MEASURED,
            )
        )
        intended = all(entry["simulate"]["matches_intent"] for entry in compiler["circuits"])
        claims.append(
            Claim(
                f"Compiled circuits execute the macros the compiler intended "
                f"({len(compiler['circuits'])} circuits, all matching={intended})",
                "runs/phase6_compiler/metrics.json",
                STATUS_MEASURED,
            )
        )

    claims.extend(
        [
            Claim(
                "The optical trunk, packet framing, WDM single-fibre argument and in-cryostat "
                "controller are prior art",
                "US 12,079,690 B2, claim text fetched directly",
                STATUS_EXTERNAL,
            ),
            Claim(
                "Direct optical control at the mK plane is risky",
                "prior art / physics argument (arXiv:2203.06577)",
                STATUS_EXTERNAL,
            ),
            Claim(
                "Physical qubit fidelity is preserved by this architecture",
                "not measured; no qubit state exists in this repository",
                STATUS_UNCLAIMED,
            ),
            Claim(
                "Real 4 K thermal load matches the model",
                "not measured; no cryogenic hardware was used",
                STATUS_UNCLAIMED,
            ),
            Claim(
                "4 K SRAM power per KB, isolated from the logic sharing its supply",
                "not published anywhere found; only bounded from above by a whole "
                "digital block's measured power. The value in the model is still an "
                "assumption",
                STATUS_UNCLAIMED,
            ),
        ]
    )
    return claims


def render_claims_table(claims: Sequence[Claim]) -> str:
    lines = [
        "# Claims Table",
        "",
        "Generated by the Phase 8 suite. Numeric claims are read back out of the "
        "artifacts that produced them, so a claim cannot outlive its evidence.",
        "",
        "| Claim | Evidence source | Status |",
        "|---|---|---|",
    ]
    for claim in claims:
        lines.append(f"| {claim.claim} | `{claim.evidence}` | {claim.status} |")
    lines.append("")
    lines.append(
        "`analytical estimate from stated assumptions` is not `measured in "
        "simulation`, and neither is evidence about hardware. The `unclaimed` "
        "rows are the point of this table: they are the questions this project "
        "cannot answer, listed so nobody has to infer them from silence."
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Suite
# ---------------------------------------------------------------------------


def regenerate_artifacts(
    run_root: Path,
    qubit_counts: Sequence[int] = DEFAULT_QUBIT_COUNTS,
) -> Dict[str, Any]:
    """Rebuild every phase's artifacts through the same functions the examples call."""

    run_root.mkdir(parents=True, exist_ok=True)
    produced: Dict[str, Any] = {}
    produced["phase2_demo"] = write_demo_artifacts(run_root / "phase2_demo")
    produced["phase3_routing_thermal"] = write_comparison_artifacts(
        run_root / "phase3_routing_thermal", (16, 64, 256)
    )
    produced["phase3b_budgets"] = write_budget_artifacts(
        run_root / "phase3b_budgets", tuple(qubit_counts)
    )
    produced["phase4_waveform_router"] = write_waveform_demo_artifacts(
        run_root / "phase4_waveform_router"
    )
    produced["phase5_readout"] = write_readout_artifacts(run_root / "phase5_readout")
    produced["phase8_faults"] = write_fault_artifacts(
        run_root / "phase8_faults", config_dir=run_root.parent / "configs"
    )
    produced["phase6_compiler"] = write_compiler_artifacts(run_root / "phase6_compiler")
    return produced


@dataclass
class BenchmarkReport:
    checks: List[PaperCheck] = field(default_factory=list)
    artifacts: Dict[str, Any] = field(default_factory=dict)
    paper_path: str = ""
    criteria: List[MvpCriterion] = field(default_factory=list)
    claims: List[Claim] = field(default_factory=list)

    @property
    def failures(self) -> List[PaperCheck]:
        return [check for check in self.checks if not check.ok]

    @property
    def unmet_criteria(self) -> List[MvpCriterion]:
        return [criterion for criterion in self.criteria if not criterion.passed]

    @property
    def passed(self) -> bool:
        return not self.failures and not self.unmet_criteria

    def to_dict(self) -> Dict[str, Any]:
        return {
            "paper": self.paper_path,
            "checks_total": len(self.checks),
            "checks_failed": len(self.failures),
            "criteria_total": len(self.criteria),
            "criteria_unmet": len(self.unmet_criteria),
            "passed": self.passed,
            "checks": [check.to_dict() for check in self.checks],
            "mvp_criteria": [criterion.to_dict() for criterion in self.criteria],
            "claims": [claim.to_dict() for claim in self.claims],
        }


def render_benchmark_summary(report: BenchmarkReport) -> str:
    lines: List[str] = []
    lines.append("# Phase 8 Benchmark Suite")
    lines.append("")
    lines.append(
        "One entry point regenerates every phase artifact, then checks the paper "
        "draft's tables cell by cell against freshly computed values. A number "
        "written in prose is a copy, and this is what stops the copy going stale."
    )
    lines.append("")
    verdict = "PASS" if report.passed else "FAIL"
    lines.append(
        f"**{verdict}** - {len(report.checks) - len(report.failures)} of "
        f"{len(report.checks)} paper checks agree with the model, and "
        f"{len(report.criteria) - len(report.unmet_criteria)} of "
        f"{len(report.criteria)} MVP criteria are met."
    )
    lines.append("")

    if report.criteria:
        lines.append("## MVP pass/fail criteria")
        lines.append("")
        lines.append("From `docs/plan/08-validation-benchmarks.md`, answered from the artifacts.")
        lines.append("")
        lines.append("| Criterion | Result | Evidence |")
        lines.append("|---|---|---|")
        for criterion in report.criteria:
            mark = "PASS" if criterion.passed else "**FAIL**"
            lines.append(f"| {criterion.name} | {mark} | {criterion.evidence} |")
        lines.append("")

    if report.failures:
        lines.append("## Disagreements")
        lines.append("")
        lines.append("| Check | Paper says | Model says | Detail |")
        lines.append("|---|---|---|---|")
        for check in report.failures:
            lines.append(
                f"| `{check.check_id}` | {check.paper_value} | {check.computed_value} | {check.detail} |"
            )
        lines.append("")
        lines.append(
            "Fix the paper, not this file. If the model changed on purpose, the "
            "paper is the thing that is now wrong."
        )
        lines.append("")

    groups: Dict[str, List[PaperCheck]] = {}
    for check in report.checks:
        groups.setdefault(check.check_id.split(".")[0], []).append(check)
    lines.append("## Coverage by group")
    lines.append("")
    lines.append("| Group | Checks | Failed |")
    lines.append("|---|---:|---:|")
    for name in sorted(groups):
        members = groups[name]
        failed = sum(1 for check in members if not check.ok)
        lines.append(f"| `{name}` | {len(members)} | {failed} |")
    lines.append("")

    lines.append("## Regenerated artifacts")
    lines.append("")
    for name in sorted(report.artifacts):
        lines.append(f"- `runs/{name}/`")
    if report.claims:
        lines.append(f"- `runs/benchmarks/claims_table.md` ({len(report.claims)} claims)")
    lines.append("")

    lines.append("## Claim boundary")
    lines.append("")
    lines.append(
        "This suite proves the paper matches the model. It does not prove the "
        "model matches reality - the model's constants are listed with their "
        "provenance in `runs/phase3b_budgets/budget_metrics.json`, and several "
        "are still assumptions. A green suite means no transcription drift, "
        "nothing more."
    )
    return "\n".join(lines) + "\n"


def run_benchmark_suite(
    repo_root: Path,
    qubit_counts: Sequence[int] = DEFAULT_QUBIT_COUNTS,
    write_report: bool = True,
    run_root: Optional[Path] = None,
) -> BenchmarkReport:
    """Regenerate every artifact, then check the paper against it.

    *repo_root* is the ``coldlink-q`` directory. *run_root* defaults to
    ``repo_root/runs`` and exists so a caller can audit into a scratch directory
    without overwriting the committed artifacts - ``write_report=False`` is NOT
    enough for that, because regeneration writes the per-phase artifacts either
    way. A test that ran the suite over the real tree with a reduced qubit list
    silently truncated the committed Phase 3b tables before this parameter
    existed.
    """

    run_root = run_root if run_root is not None else repo_root / "runs"
    artifacts = regenerate_artifacts(run_root, qubit_counts)
    paper_path = repo_root / "docs" / "paper-draft.md"
    if not paper_path.exists():
        checks = [
            PaperCheck(
                "paper",
                "paper draft present",
                str(paper_path),
                None,
                False,
                "MISSING: docs/paper-draft.md does not exist",
            )
        ]
        label = str(paper_path)
    else:
        checks = check_paper(paper_path, run_root)
        label = "docs/paper-draft.md"

    report = BenchmarkReport(
        checks=checks,
        artifacts=artifacts,
        paper_path=label,
        criteria=evaluate_mvp_criteria(run_root),
        claims=build_claims_table(run_root),
    )

    if write_report:
        out_dir = run_root / "benchmarks"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "benchmark_report.json").write_text(
            json.dumps(report.to_dict(), indent=2, sort_keys=True),
            encoding="utf-8",
            newline="\n",
        )
        (out_dir / "summary.md").write_text(
            render_benchmark_summary(report), encoding="utf-8", newline="\n"
        )
        (out_dir / "claims_table.md").write_text(
            render_claims_table(report.claims), encoding="utf-8", newline="\n"
        )
        # Phase 7 last: the report renders the benchmark verdict and the claims
        # table, so it has to be written after both exist or it will honestly
        # report them as absent.
        report.artifacts["phase7_report"] = write_report_artifacts(
            run_root / "report", run_root
        )
    return report
