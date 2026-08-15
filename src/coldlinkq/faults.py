# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 8 fault-injection sweep and config-driven scenarios.

``docs/plan/08-validation-benchmarks.md`` states the purpose of Scenario D in
four words: **"discover when the architecture fails."** That is a harder thing
to build honestly than it looks, because a sweep is very good at producing a
confident threshold out of noise. Four rules follow from it, and each one
suppresses a specific way this file could lie.

**1. Every point is run at several seeds, and the spread is reported.**
Packet loss and jitter are stochastic. A single seed per point produces a
staircase that looks like a threshold and is actually one unlucky draw. Every
row carries ``seeds``, ``pass_fraction``, and the min/max of its metric, so a
"breaking point" derived from one bad seed is visible as one.

**2. A breaking point is only reported if the axis is MONOTONE.**
If a metric improves as the fault gets worse somewhere in the range, there is no
single threshold to report and the sweep says ``non_monotonic`` instead of
picking the first crossing. A threshold quoted from a non-monotone curve is an
artefact of where the grid happened to land.

**3. An axis that never breaks reports NO breaking point, not the last value.**
``breaking_point: None`` with ``reason: "no failure within the swept range"`` is
the honest output, and it is distinguishable from a real threshold. The budget
sweep in this project's history already found an axis where the entire upper
three quarters of the range was dead; reporting the range end as though it were
a limit would have hidden that.

**4. The pass criterion is stated per axis, up front, as a predicate.**
Not eyeballed from the table afterwards. ``AXES`` below carries the criterion
next to the axis it judges, so what counts as failure cannot be adjusted after
seeing the result.

**What this sweeps is the MODEL, not the architecture.** A breaking point here
is the point at which this repository's assumptions stop satisfying a criterion
this repository chose. It is not a hardware tolerance and must never be quoted
as one.
"""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .protocol import make_measure, make_run_macro, make_set_param, make_sync
from .readout import (
    DriftConfig,
    ReadoutConfig,
    analytic_assignment_fidelity,
    effective_sigma,
    example_readout_config,
    measure_fidelity,
    run_calibration_loop,
)
from .simulator import (
    CryoRouter4K,
    EventSimulator,
    OpticalLink,
    WarmController,
    summarize_metrics,
)
from .waveform import (
    MacroOperation,
    RouterResourceConfig,
    WaveformRouterModel,
    default_crosstalk_matrix,
)

__all__ = [
    "AXES",
    "DEFAULT_SEEDS",
    "SWEEP_PACKETS",
    "FaultAxis",
    "FaultConfig",
    "SweepRow",
    "AxisResult",
    "crosstalk_workload",
    "fault_workload",
    "run_fault_point",
    "sweep_axis",
    "sweep_all_axes",
    "load_scenario",
    "run_scenario",
    "write_fault_artifacts",
]

DEFAULT_SEEDS: Tuple[int, ...] = (11, 23, 37, 41, 59)
"""Five seeds per point. Not a tuning knob - see rule 1 in the module docstring.

Five is a compromise: enough that a single unlucky draw cannot create a
threshold on its own, few enough that the whole sweep stays under a second. It
is NOT enough to estimate a tail probability, and no result here claims to.
"""


SWEEP_PACKETS: int = 200
"""Packets per sweep point, set by the RESOLUTION of the finest rate swept.

A rate of p is not expressible in a stream of fewer than 1/p packets. At 24
packets a 1% packet-error rate produces zero drops about 79% of the time, so
that row passed at every seed and read as robustness when it was really the
workload being too short to represent the fault at all. A test now pins
`len(fault_workload) >= 1 / min(swept rate)`.

200 packets makes the smallest swept rate (0.01) expected to drop 2 packets.
The whole six-axis sweep costs about 5 seconds at this length, measured, versus
3 at 24 - so the shorter workload was not buying anything worth the ambiguity.
"""


@dataclass(frozen=True)
class FaultConfig:
    """The six fault axes doc 08 names, with defaults equal to a healthy run.

    A default-constructed ``FaultConfig`` must inject nothing at all: it is the
    control point of every sweep, and a control that quietly perturbs something
    makes every delta meaningless.
    """

    jitter_ticks: int = 0
    """Optical link jitter, plus or minus this many ticks. Provenance: assumption."""

    packet_error_rate: float = 0.0
    """Probability an optical packet is lost outright. Provenance: assumption."""

    router_queue_depth: int = 0
    """Bound on packets accepted but not yet executed. 0 = unbounded."""

    crosstalk_scale: float = 1.0
    """Multiplier on every entry of the crosstalk matrix. 1.0 = the Phase 4 default."""

    drift_scale: float = 0.0
    """Multiplier on the readout drift rates. 0.0 = no drift."""

    readout_snr_scale: float = 1.0
    """Multiplier on cloud separation. Below 1.0 degrades SNR; sigma is untouched
    so the analytic cross-check stays valid."""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# One fault point
# ---------------------------------------------------------------------------


def fault_workload(packets: int = 24) -> List[Any]:
    """A repeatable command stream long enough for a rate to mean something.

    The Phase 2 demo is five packets, which cannot express a 5% packet error
    rate - the nearest achievable rates are 0% and 20%. This generates a stream
    of the requested length from the same packet constructors.
    """

    if packets < 1:
        raise ValueError("packets must be >= 1")
    out: List[Any] = [make_sync(tile_id=1, sequence_id=1, execute_tick=100)]
    tick = 200
    for index in range(1, packets):
        sequence_id = index + 1
        if index % 4 == 3:
            out.append(make_measure(1, 2, sequence_id, tick, ["Q0", "Q1"], 800))
        elif index % 4 == 2:
            out.append(make_set_param(1, 1, sequence_id, tick, "Q0", "phase_deg", -1.2))
        else:
            out.append(make_run_macro(1, 1, sequence_id, tick, "X90_Q0"))
        tick += 60
    return out


def _run_link(fault: FaultConfig, seed: int, packets: int) -> Dict[str, Any]:
    """Warm controller -> optical link -> 4 K router, under the injected faults."""

    sim = EventSimulator(seed=seed)
    warm = sim.add(WarmController())
    link = sim.add(
        OpticalLink(
            latency_ticks=50,
            jitter_ticks=fault.jitter_ticks,
            drop_probability=fault.packet_error_rate,
        )
    )
    router = sim.add(
        CryoRouter4K(max_amplitude=1.0, max_queue_depth=fault.router_queue_depth)
    )
    assert isinstance(warm, WarmController)
    assert isinstance(link, OpticalLink)
    assert isinstance(router, CryoRouter4K)

    # The macro every RUN_MACRO refers to must exist before it is run, or the
    # sweep measures a broken workload rather than the injected fault.
    router.macros["X90_Q0"] = {
        "macro_id": "X90_Q0",
        "qubits": ["Q0"],
        "samples": 32,
        "carrier_hz": 5_123_400_000,
        "amplitude": 0.35,
        "phase_deg": 0.0,
    }

    warm.schedule_packets(
        fault_workload(packets), send_start_tick=0, spacing_ticks=10, link_name=link.name
    )
    sim.run()
    metrics = summarize_metrics(router, warm, link)
    sent = max(1, int(metrics["packets_sent"]))
    metrics["delivery_rate"] = metrics["link_transmitted"] and (
        1.0 - metrics["link_dropped"] / sent
    )
    metrics["execution_rate"] = metrics["packets_executed"] / sent
    metrics["acceptance_rate"] = metrics["packets_accepted"] / sent
    return metrics


def crosstalk_workload() -> List[MacroOperation]:
    """Two overlapping drives on ADJACENT qubits, on separate lines.

    ``example_valid_schedule`` cannot be used here, and finding out why was the
    whole value of building this axis. It drives Q0, Q3 and Q6, while
    ``default_crosstalk_matrix`` only contains nearest- and next-nearest pairs -
    so no pair in that schedule has an entry in the matrix, and
    ``_crosstalk_score`` returns 0.0 for every comparison. Swept against it, the
    crosstalk axis reported "no failure" all the way to a 1000x multiplier.

    That reads exactly like a robustness finding and is nothing of the kind: the
    parameter was never consulted. An axis that cannot fail because the code
    never reads it must not be reported beside axes that genuinely held.

    So this schedule is built to make the coupling term reachable: Q0 and Q1 are
    neighbours (so the matrix has an entry), the two operations overlap in time
    (so the pairwise check runs at all), they sit on different drive lines (so
    the hard same-line rules do not fire first and mask the effect), and their
    carriers are 10 MHz apart - inside the 20 MHz crosstalk linewidth so the
    detuning roll-off does not suppress the score to nothing, and outside the
    5 MHz cross-line guard band so that check stays quiet.
    """

    return [
        MacroOperation("xt_a", "X90_Q0", ("Q0",), "drive", 100, 64, 5_100_000_000, 0.30, "drive0"),
        MacroOperation("xt_b", "X90_Q1", ("Q1",), "drive", 110, 64, 5_110_000_000, 0.30, "drive1"),
    ]


def _run_waveform(fault: FaultConfig) -> Dict[str, Any]:
    """The crosstalk-sensitive schedule under a scaled coupling matrix."""

    matrix = {
        pair: value * fault.crosstalk_scale
        for pair, value in default_crosstalk_matrix(8).items()
    }
    # The FULL model, not `legacy_router_config` - that one exists to switch
    # checks off for an A/B against the Phase 4 MVP, and sweeping crosstalk
    # against a model with the crosstalk checks disabled would measure nothing.
    config = RouterResourceConfig(waveform_generators=2, drive_lines=2, readout_lanes=1)
    model = WaveformRouterModel(config, crosstalk=matrix)
    report = model.validate(crosstalk_workload())
    return {
        "valid": report.valid,
        "conflicts": len(report.conflicts),
        "blocking_conflicts": sum(
            1 for conflict in report.conflicts if conflict.severity in ("hard", "soft")
        ),
    }


def _run_readout(fault: FaultConfig, seed: int) -> Dict[str, Any]:
    """Readout fidelity and the calibration verdict under scaled SNR and drift."""

    base = example_readout_config()
    config = ReadoutConfig(
        carrier_offset_i=base.carrier_offset_i,
        carrier_offset_q=base.carrier_offset_q,
        cloud_separation=base.cloud_separation * fault.readout_snr_scale,
        cloud_angle_rad=base.cloud_angle_rad,
        sigma_ground=base.sigma_ground,
        sigma_excited=base.sigma_excited,
        amplifier_noise_sigma=base.amplifier_noise_sigma,
        integration_ns=base.integration_ns,
        reference_integration_ns=base.reference_integration_ns,
        adc_bits=base.adc_bits,
        adc_full_scale=base.adc_full_scale,
        adc_sample_rate_gsps=base.adc_sample_rate_gsps,
        confidence_bits=base.confidence_bits,
        prepared_state_error_rate=base.prepared_state_error_rate,
    )
    drift = DriftConfig(
        gain_drift_per_shot=-4.0e-5 * fault.drift_scale,
        phase_drift_rad_per_shot=1.2e-4 * fault.drift_scale,
        sigma_growth_per_shot=0.0,
        onset_shot=0,
    )
    report = measure_fidelity(config, 1200, seed)
    analytic = analytic_assignment_fidelity(
        config.cloud_separation, effective_sigma(config, 0), effective_sigma(config, 1)
    )
    outcome = run_calibration_loop(config, drift if fault.drift_scale else None, seed=seed)
    return {
        "assignment_fidelity": report.assignment_fidelity,
        "analytic_assignment_fidelity": analytic["assignment_fidelity"],
        "snr": analytic["snr"],
        "calibration_status": outcome.status,
    }


def run_fault_point(
    fault: FaultConfig, seed: int = 11, packets: int = 24
) -> Dict[str, Any]:
    """Every subsystem at one point in fault space, one seed."""

    return {
        "fault": fault.to_dict(),
        "seed": seed,
        "link": _run_link(fault, seed, packets),
        "waveform": _run_waveform(fault),
        "readout": _run_readout(fault, seed),
    }


# ---------------------------------------------------------------------------
# Axes, each with the criterion that judges it
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FaultAxis:
    """One swept parameter, its grid, the metric read, and the pass predicate.

    The criterion lives HERE, beside the axis, so that what counts as failure is
    fixed before the sweep runs and cannot be chosen after seeing the curve.
    """

    name: str
    values: Tuple[float, ...]
    apply: Callable[[FaultConfig, float], FaultConfig]
    metric: Callable[[Dict[str, Any]], Optional[float]]
    passes: Callable[[Dict[str, Any]], bool]
    criterion: str
    metric_name: str
    higher_is_better: bool = True


AXES: Tuple[FaultAxis, ...] = (
    FaultAxis(
        name="jitter_ticks",
        values=(0, 1, 2, 5, 10, 20, 40, 80, 160),
        apply=lambda f, v: replace(f, jitter_ticks=int(v)),
        metric=lambda r: r["link"]["execution_rate"],
        passes=lambda r: r["link"]["packets_executed"] == r["link"]["packets_sent"],
        criterion="every sent packet is executed",
        metric_name="execution_rate",
    ),
    FaultAxis(
        name="packet_error_rate",
        values=(0.0, 0.01, 0.02, 0.05, 0.1, 0.2, 0.4),
        apply=lambda f, v: replace(f, packet_error_rate=float(v)),
        metric=lambda r: r["link"]["execution_rate"],
        passes=lambda r: r["link"]["packets_executed"] == r["link"]["packets_sent"],
        criterion="every sent packet is executed",
        metric_name="execution_rate",
    ),
    # This axis measures "how much ingress buffering THIS traffic pattern
    # needs", not a router capacity. `fault_workload` sends packets 10 ticks
    # apart while their execute_ticks are 60 apart, so they necessarily pile up:
    # measured peak in-flight is ~0.84 x the packet count (21 at 24 packets, 168
    # at 200). A different send-to-execute ratio moves the threshold directly.
    #
    # The grid is SIZED FROM THAT MEASUREMENT rather than guessed. An earlier
    # version topped out at 64, which is below the 168 this workload needs, so
    # every point in the range failed and the axis measured nothing. The sweep
    # said so - "the control point itself fails the criterion" - which is how
    # the mis-sizing was caught, but an axis that only reports its own
    # misconfiguration is not a result.
    FaultAxis(
        name="router_queue_depth",
        # Descending: the FAULT worsens as the queue shrinks, so the sweep still
        # runs from healthy to broken and monotonicity means what it usually means.
        values=(256, 192, 176, 168, 128, 64, 16, 1),
        apply=lambda f, v: replace(f, router_queue_depth=int(v)),
        metric=lambda r: r["link"]["execution_rate"],
        passes=lambda r: r["link"]["queue_overflows"] == 0,
        criterion="no packet is rejected for queue overflow",
        metric_name="execution_rate",
    ),
    FaultAxis(
        name="crosstalk_scale",
        values=(1.0, 1.5, 2.0, 3.0, 3.5, 5.0, 8.0, 12.0),
        apply=lambda f, v: replace(f, crosstalk_scale=float(v)),
        metric=lambda r: float(r["waveform"]["blocking_conflicts"]),
        passes=lambda r: r["waveform"]["valid"],
        criterion="the Phase 4 schedule remains valid",
        metric_name="blocking_conflicts",
        higher_is_better=False,
    ),
    FaultAxis(
        name="drift_scale",
        values=(0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0),
        apply=lambda f, v: replace(f, drift_scale=float(v)),
        metric=lambda r: 1.0 if r["readout"]["calibration_status"] in ("nominal", "recovered") else 0.0,
        passes=lambda r: r["readout"]["calibration_status"] in ("nominal", "recovered"),
        criterion="calibration reports nominal or recovered",
        metric_name="calibration_ok",
    ),
    FaultAxis(
        name="readout_snr_scale",
        values=(1.0, 0.8, 0.6, 0.5, 0.4, 0.3, 0.2),
        apply=lambda f, v: replace(f, readout_snr_scale=float(v)),
        metric=lambda r: r["readout"]["assignment_fidelity"],
        passes=lambda r: (r["readout"]["assignment_fidelity"] or 0.0) >= 0.95,
        criterion="assignment fidelity stays at or above 0.95",
        metric_name="assignment_fidelity",
    ),
)


# ---------------------------------------------------------------------------
# Sweeping
# ---------------------------------------------------------------------------


@dataclass
class SweepRow:
    value: float
    seeds: int
    pass_fraction: float
    metric_mean: Optional[float]
    metric_min: Optional[float]
    metric_max: Optional[float]

    @property
    def passed(self) -> bool:
        """Conservative: a point passes only if EVERY seed passed.

        Using the mean here would let a 4-of-5 point read as healthy, which is
        exactly the reading a stochastic fault axis invites and the reason the
        spread is carried in the row at all.
        """

        return self.pass_fraction >= 1.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "value": self.value,
            "seeds": self.seeds,
            "pass_fraction": self.pass_fraction,
            "passed": self.passed,
            "metric_mean": self.metric_mean,
            "metric_min": self.metric_min,
            "metric_max": self.metric_max,
        }


@dataclass
class AxisResult:
    axis: str
    metric_name: str
    criterion: str
    rows: List[SweepRow] = field(default_factory=list)
    breaking_point: Optional[float] = None
    monotonic: bool = True
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "axis": self.axis,
            "metric": self.metric_name,
            "criterion": self.criterion,
            "breaking_point": self.breaking_point,
            "monotonic": self.monotonic,
            "reason": self.reason,
            "rows": [row.to_dict() for row in self.rows],
        }


def _is_monotonic(values: Sequence[Optional[float]], higher_is_better: bool) -> bool:
    """Does the metric only degrade as the fault worsens?

    A tolerance is applied because several metrics here are Monte Carlo
    estimates, and demanding exact monotonicity from a sampled quantity would
    report almost every axis as non-monotone regardless of its shape.
    """

    seen = [v for v in values if v is not None]
    if len(seen) < 3:
        return True
    tolerance = 0.02 * (max(seen) - min(seen) or 1.0)
    for earlier, later in zip(seen, seen[1:]):
        if higher_is_better and later > earlier + tolerance:
            return False
        if not higher_is_better and later < earlier - tolerance:
            return False
    return True


def sweep_axis(
    axis: FaultAxis,
    base: Optional[FaultConfig] = None,
    seeds: Sequence[int] = DEFAULT_SEEDS,
    packets: int = SWEEP_PACKETS,
) -> AxisResult:
    """Sweep one axis from healthy to broken, several seeds per point."""

    base = base or FaultConfig()
    result = AxisResult(axis=axis.name, metric_name=axis.metric_name, criterion=axis.criterion)
    for value in axis.values:
        fault = axis.apply(base, value)
        metrics: List[float] = []
        passes = 0
        for seed in seeds:
            point = run_fault_point(fault, seed=seed, packets=packets)
            measured = axis.metric(point)
            if measured is not None:
                metrics.append(float(measured))
            if axis.passes(point):
                passes += 1
        result.rows.append(
            SweepRow(
                value=float(value),
                seeds=len(seeds),
                pass_fraction=passes / len(seeds),
                metric_mean=statistics.fmean(metrics) if metrics else None,
                metric_min=min(metrics) if metrics else None,
                metric_max=max(metrics) if metrics else None,
            )
        )

    result.monotonic = _is_monotonic(
        [row.metric_mean for row in result.rows], axis.higher_is_better
    )
    failures = [row for row in result.rows if not row.passed]

    if not failures:
        result.reason = (
            f"no failure within the swept range (up to {axis.values[-1]}); this is NOT "
            "evidence the axis is safe beyond it"
        )
    elif not result.monotonic:
        result.reason = (
            f"{axis.metric_name} is not monotone in {axis.name}, so no single threshold "
            "describes this axis; the first failing value is "
            f"{failures[0].value} but the curve does not support quoting it"
        )
    elif result.rows[0].passed is False:
        result.breaking_point = result.rows[0].value
        result.reason = (
            "the control point itself fails the criterion, so this axis breaks before "
            "any fault is injected - read the criterion, not the axis"
        )
    else:
        result.breaking_point = failures[0].value
        result.reason = (
            f"first value at which any seed violates '{axis.criterion}'; the last "
            f"fully passing value is {[r.value for r in result.rows if r.passed][-1]}"
        )
    return result


def sweep_all_axes(
    seeds: Sequence[int] = DEFAULT_SEEDS, packets: int = SWEEP_PACKETS
) -> List[AxisResult]:
    return [sweep_axis(axis, seeds=seeds, packets=packets) for axis in AXES]


# ---------------------------------------------------------------------------
# Config-driven scenarios (doc 08, scenarios A-D)
# ---------------------------------------------------------------------------


def load_scenario(path: Path) -> Dict[str, Any]:
    """Read a scenario JSON file and reject anything it does not understand.

    Unknown keys are an ERROR, not ignored. A typo in a config that is silently
    dropped produces a run that looks like the one you asked for and is not, and
    that is precisely the class of silent failure this repository exists to
    surface.
    """

    data = json.loads(path.read_text(encoding="utf-8"))
    known = {"name", "purpose", "qubits", "packets", "seeds", "faults", "sweep_axes"}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"{path.name}: unknown key(s) {unknown}; known keys are {sorted(known)}")
    fault_fields = set(FaultConfig().to_dict())
    bad = sorted(set(data.get("faults", {})) - fault_fields)
    if bad:
        raise ValueError(f"{path.name}: unknown fault axis/axes {bad}")
    return data


def run_scenario(scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one scenario definition and return its metrics."""

    fault = FaultConfig(**scenario.get("faults", {}))
    seeds = tuple(scenario.get("seeds", DEFAULT_SEEDS))
    packets = int(scenario.get("packets", 24))
    out: Dict[str, Any] = {
        "name": scenario.get("name", "unnamed"),
        "purpose": scenario.get("purpose", ""),
        "qubits": scenario.get("qubits"),
        "faults": fault.to_dict(),
        "packets": packets,
        "seeds": list(seeds),
        "points": [run_fault_point(fault, seed=seed, packets=packets) for seed in seeds],
    }
    axis_names = scenario.get("sweep_axes") or []
    if axis_names:
        by_name = {axis.name: axis for axis in AXES}
        missing = sorted(set(axis_names) - set(by_name))
        if missing:
            raise ValueError(f"unknown sweep axis/axes {missing}")
        out["sweeps"] = [
            sweep_axis(by_name[name], base=fault, seeds=seeds, packets=packets).to_dict()
            for name in axis_names
        ]
    return out


DEFAULT_SCENARIOS: Tuple[Dict[str, Any], ...] = (
    {
        "name": "A_16q_mvp",
        "purpose": "Prove the pipeline runs end to end with no faults injected.",
        "qubits": 16,
        "packets": 24,
        "faults": {},
    },
    {
        "name": "B_64q_tile",
        "purpose": "A 64-qubit tile under mild, realistic link imperfection.",
        "qubits": 64,
        "packets": 48,
        "faults": {"jitter_ticks": 3, "packet_error_rate": 0.01},
    },
    {
        "name": "C_256q_stress",
        "purpose": "Scaling stress: finite router queue and elevated crosstalk.",
        "qubits": 256,
        "packets": 96,
        "faults": {"jitter_ticks": 5, "router_queue_depth": 8, "crosstalk_scale": 2.0},
    },
    {
        "name": "D_fault_sweep",
        "purpose": "Discover when the architecture fails, one axis at a time.",
        "qubits": 64,
        "packets": 24,
        "faults": {},
        "sweep_axes": [axis.name for axis in AXES],
    },
)


# ---------------------------------------------------------------------------
# Artifacts
# ---------------------------------------------------------------------------


def _render_summary(scenarios: List[Dict[str, Any]], sweeps: List[AxisResult]) -> str:
    lines: List[str] = ["# Phase 8 Fault Injection", ""]
    lines.append(
        "Every point is run at multiple seeds. A point passes only if EVERY seed "
        "passes. A breaking point is reported only when the axis is monotone; an "
        "axis that never fails reports `None`, which is not the same as safe."
    )
    lines.append("")
    lines.append("**This sweeps the model, not the architecture.** A breaking point")
    lines.append("here is where this repository's assumptions stop meeting a criterion")
    lines.append("this repository chose. It is not a hardware tolerance.")
    lines.append("")
    lines.append("## Breaking points")
    lines.append("")
    lines.append("| Axis | Criterion | Breaking point | Monotone |")
    lines.append("|---|---|---:|---|")
    for result in sweeps:
        point = "none in range" if result.breaking_point is None else f"{result.breaking_point:g}"
        lines.append(
            f"| `{result.axis}` | {result.criterion} | {point} | "
            f"{'yes' if result.monotonic else 'NO'} |"
        )
    lines.append("")
    for result in sweeps:
        lines.append(f"### `{result.axis}`")
        lines.append("")
        lines.append(result.reason)
        lines.append("")
        lines.append(f"| {result.axis} | {result.metric_name} (mean) | min | max | pass fraction |")
        lines.append("|---:|---:|---:|---:|---:|")
        for row in result.rows:
            fmt = lambda v: "-" if v is None else f"{v:.4f}"  # noqa: E731
            lines.append(
                f"| {row.value:g} | {fmt(row.metric_mean)} | {fmt(row.metric_min)} | "
                f"{fmt(row.metric_max)} | {row.pass_fraction:.2f} |"
            )
        lines.append("")
    lines.append("## Scenarios")
    lines.append("")
    lines.append("| Scenario | Purpose | Packets | Seeds |")
    lines.append("|---|---|---:|---:|")
    for scenario in scenarios:
        lines.append(
            f"| `{scenario['name']}` | {scenario['purpose']} | {scenario['packets']} | "
            f"{len(scenario['seeds'])} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_fault_artifacts(
    run_dir: Path,
    config_dir: Optional[Path] = None,
    seeds: Sequence[int] = DEFAULT_SEEDS,
) -> Dict[str, Any]:
    """Run every scenario and the full sweep, and write the artifacts.

    Scenario definitions are read from *config_dir* when it contains any
    ``*.json``, and fall back to ``DEFAULT_SCENARIOS`` otherwise - so the shipped
    config files are genuinely the thing being executed rather than decoration
    beside a hardcoded list.
    """

    run_dir.mkdir(parents=True, exist_ok=True)
    definitions: List[Dict[str, Any]] = []
    if config_dir is not None and config_dir.is_dir():
        definitions = [load_scenario(path) for path in sorted(config_dir.glob("*.json"))]
    source = "configs" if definitions else "built-in defaults"
    if not definitions:
        definitions = [dict(scenario) for scenario in DEFAULT_SCENARIOS]

    scenarios = [run_scenario(scenario) for scenario in definitions]
    sweeps = sweep_all_axes(seeds=seeds)

    payload: Dict[str, Any] = {
        "scenario_source": source,
        "seeds": list(seeds),
        "axes": [result.to_dict() for result in sweeps],
        "scenarios": scenarios,
        "claim_boundary": (
            "Breaking points are properties of this model under its own stated "
            "criteria, at the swept grid resolution, over "
            f"{len(seeds)} seeds. They are not hardware tolerances, and an axis "
            "reporting no breaking point was not shown to be safe - only "
            "unbroken within the range tested."
        ),
    }
    (run_dir / "metrics.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8", newline="\n"
    )
    (run_dir / "summary.md").write_text(
        _render_summary(scenarios, sweeps), encoding="utf-8", newline="\n"
    )
    return payload
