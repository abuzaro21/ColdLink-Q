# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 3 routing and thermal-budget proxy model.

This is a transparent first-order model, not a physical cryogenic heat solver.
It is useful because every assumption is explicit and reproducible.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List


STAGES = ("300K", "50K", "4K", "100mK", "10mK")

LINE_TYPE_WEIGHTS = {
    "coax": 1.00,
    "twisted_pair": 0.45,
    "superconducting_flex": 0.12,
    "optical_fiber": 0.04,
    "power_rail": 0.70,
    "sync_line": 0.35,
}

SPAN_WEIGHTS = {
    ("300K", "50K"): 1.00,
    ("50K", "4K"): 0.55,
    ("4K", "100mK"): 0.18,
    ("100mK", "10mK"): 0.08,
    ("300K", "4K"): 1.55,
    ("4K", "10mK"): 0.26,
    ("300K", "10mK"): 1.81,
}


@dataclass(frozen=True)
class LineItem:
    """One line group in the architecture inventory."""

    name: str
    line_type: str
    count: int
    from_stage: str
    to_stage: str
    role: str
    bandwidth_class: str = "unknown"
    noise_risk: str = "medium"
    crosstalk_group: str = "none"

    def proxy_heat(self) -> float:
        if self.count < 0:
            raise ValueError("line count cannot be negative")
        type_weight = LINE_TYPE_WEIGHTS.get(self.line_type)
        if type_weight is None:
            raise ValueError(f"unknown line_type: {self.line_type}")
        span_weight = SPAN_WEIGHTS.get((self.from_stage, self.to_stage))
        if span_weight is None:
            raise ValueError(f"unknown stage span: {self.from_stage}->{self.to_stage}")
        return self.count * type_weight * span_weight


def baseline_awg_inventory(qubits: int, readout_group_size: int = 8) -> List[LineItem]:
    """Conservative coax-heavy baseline.

    Assumption: one room-temperature microwave drive line per qubit plus shared
    readout lines. This is intentionally simple and editable.
    """

    readout_lines = math.ceil(qubits / readout_group_size)
    return [
        LineItem(
            name="per_qubit_drive_coax",
            line_type="coax",
            count=qubits,
            from_stage="300K",
            to_stage="10mK",
            role="microwave drive from room-temperature AWG",
            bandwidth_class="GHz analog",
            noise_risk="high",
            crosstalk_group="drive",
        ),
        LineItem(
            name="shared_readout_coax",
            line_type="coax",
            count=readout_lines,
            from_stage="300K",
            to_stage="10mK",
            role="readout feedline return to room-temperature digitizer",
            bandwidth_class="GHz analog",
            noise_risk="high",
            crosstalk_group="readout",
        ),
    ]


def proposed_optical_router_inventory(
    qubits: int,
    drive_group_size: int = 8,
    readout_group_size: int = 8,
    optical_fibers: int = 2,
    dc_sync_lines: int = 4,
    derive_fibers: bool = False,
) -> List[LineItem]:
    """Optical packet trunk + 4 K waveform-router inventory.

    With ``derive_fibers=False`` (the default, kept for backward compatibility)
    the fiber count is the flat ``optical_fibers`` constant. That constant is the
    reason this model cannot produce a negative result: the proposed side does
    not scale with ``qubits`` while the baseline does, so the reduction factor is
    the assumption restated as arithmetic.

    With ``derive_fibers=True`` the count comes from ``budget.evaluate_link_budget``,
    which sizes the trunk against the real measured OPQCP packet rate. Use that
    for any comparison intended to be believed.
    """

    if derive_fibers:
        from .budget import evaluate_link_budget

        optical_fibers = int(evaluate_link_budget(qubits)["fibers_required"])

    drive_groups = math.ceil(qubits / drive_group_size)
    readout_groups = math.ceil(qubits / readout_group_size)
    return [
        LineItem(
            name="wdm_optical_packet_trunk",
            line_type="optical_fiber",
            count=optical_fibers,
            from_stage="300K",
            to_stage="4K",
            role="bidirectional OPQCP packets, clock, compressed results",
            bandwidth_class="digital optical",
            noise_risk="low",
            crosstalk_group="none",
        ),
        LineItem(
            name="dc_power_and_sync",
            line_type="power_rail",
            count=dc_sync_lines,
            from_stage="300K",
            to_stage="4K",
            role="power rails and optional sync reference for 4 K controller",
            bandwidth_class="DC/low-speed",
            noise_risk="medium",
            crosstalk_group="power",
        ),
        LineItem(
            name="4k_to_mk_drive_flex",
            line_type="superconducting_flex",
            count=drive_groups,
            from_stage="4K",
            to_stage="10mK",
            role="frequency/time-multiplexed local drive from 4 K router",
            bandwidth_class="GHz analog",
            noise_risk="medium",
            crosstalk_group="drive",
        ),
        LineItem(
            name="4k_to_mk_readout_flex",
            line_type="superconducting_flex",
            count=readout_groups,
            from_stage="4K",
            to_stage="10mK",
            role="shared resonator readout feedlines to cold amplifier path",
            bandwidth_class="GHz analog",
            noise_risk="medium",
            crosstalk_group="readout",
        ),
    ]


def summarize_inventory(items: Iterable[LineItem]) -> Dict[str, Any]:
    item_list = list(items)
    rt_penetrations = sum(item.count for item in item_list if item.from_stage == "300K")
    mk_lines = sum(item.count for item in item_list if item.to_stage == "10mK")
    thermal_proxy = sum(item.proxy_heat() for item in item_list)
    electrical_rt_lines = sum(
        item.count
        for item in item_list
        if item.from_stage == "300K" and item.line_type != "optical_fiber"
    )
    emi_surface_score = sum(
        item.count * (1.0 if item.noise_risk == "high" else 0.5 if item.noise_risk == "medium" else 0.1)
        for item in item_list
        if item.line_type != "optical_fiber"
    )
    return {
        "rt_penetrations": rt_penetrations,
        "mK_lines": mk_lines,
        "thermal_proxy_score": round(thermal_proxy, 4),
        "electrical_rt_lines": electrical_rt_lines,
        "emi_surface_score": round(emi_surface_score, 4),
        "items": [asdict(item) | {"proxy_heat": round(item.proxy_heat(), 4)} for item in item_list],
    }


def compare_architectures(qubits: int, derive_fibers: bool = False) -> Dict[str, Any]:
    """Compare baseline and proposed line inventories.

    ``derive_fibers=True`` sizes the optical trunk from the measured packet rate
    instead of assuming a constant, and additionally reports the 4 K active power
    verdict - the term this proxy model omits entirely. Passive cable conduction
    is not the dominant heat term for the proposed design, so a comparison made
    with ``derive_fibers=False`` must not be quoted as a thermal result.
    """

    baseline = summarize_inventory(baseline_awg_inventory(qubits))
    proposed = summarize_inventory(
        proposed_optical_router_inventory(qubits, derive_fibers=derive_fibers)
    )

    def ratio(base: float, prop: float) -> float:
        if prop == 0:
            return float("inf")
        return round(base / prop, 4)

    result = {
        "qubits": qubits,
        "baseline": baseline,
        "proposed": proposed,
        "line_reduction_factor_rt": ratio(baseline["rt_penetrations"], proposed["rt_penetrations"]),
        "electrical_rt_line_reduction_factor": ratio(baseline["electrical_rt_lines"], proposed["electrical_rt_lines"]),
        "thermal_proxy_reduction_factor": ratio(baseline["thermal_proxy_score"], proposed["thermal_proxy_score"]),
        "fiber_count_source": "derived_from_packet_rate" if derive_fibers else "constant_assumption",
        "claim_boundary": "Proxy model only; not a measured cryogenic heat load.",
    }

    if derive_fibers:
        from .budget import evaluate_architecture

        verdict = evaluate_architecture(qubits)
        result["active_4k_verdict"] = {
            "feasible": verdict.feasible,
            "limiting_factor": verdict.limiting_factor,
            "total_4k_mw": verdict.total_4k_mw,
            "allowed_4k_mw": verdict.allowed_4k_mw,
            "dominant_term": verdict.power["dominant_term"],
            "note": (
                "Passive-conduction reduction above is meaningless on its own when this "
                "verdict is false: the proposed design's dominant 4 K heat term is the "
                "router's own dissipation, which the proxy score does not include."
            ),
        }

    return result


def write_comparison_artifacts(run_dir: Path, qubit_counts: Iterable[int]) -> Dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    comparisons = [compare_architectures(q) for q in qubit_counts]
    result = {"comparisons": comparisons}
    (run_dir / "routing_thermal_metrics.json").write_text(
        json.dumps(result, indent=2, sort_keys=True), encoding="utf-8", newline="\n"
    )

    lines = [
        "# Phase 3 Routing and Thermal Proxy Comparison",
        "",
        "This is a transparent first-order proxy model, not measured cryogenic heat load.",
        "",
        "| Qubits | Baseline RT lines | Proposed RT lines | RT reduction | Thermal proxy reduction |",
        "|---:|---:|---:|---:|---:|",
    ]
    for row in comparisons:
        lines.append(
            f"| {row['qubits']} | {row['baseline']['rt_penetrations']} | "
            f"{row['proposed']['rt_penetrations']} | {row['line_reduction_factor_rt']}x | "
            f"{row['thermal_proxy_reduction_factor']}x |"
        )
    lines.extend(
        [
            "",
            "## Claim boundary",
            "",
            "The numbers above are generated by an explicit line-inventory model. They should be used for architecture comparison and simulator planning, not as final hardware thermal claims.",
        ]
    )
    (run_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return result
