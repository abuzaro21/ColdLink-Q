# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 4 cold waveform-router resource and conflict model.

This is a *static schedule screening* model, not a microwave simulation. It
answers one architecture question: can the limited 4 K routing fabric issue
these macro operations without running out of a finite resource or putting two
tones somewhere they should not be at the same time?

Every spectral criterion in this file (guard bands, crosstalk detuning roll-off)
is a screening heuristic with an ``assumption`` provenance, in the sense used by
``budget.py``: engineering judgement with no measured source. Nothing here is
calibrated against hardware.

Each new check added in this revision can be switched back to its previous
behaviour with a single config field, so the delta is auditable:

- ``crosstalk_linewidth_hz = 0``    -> crosstalk loses its frequency dependence.
- ``cross_line_guard_band_hz = 0``  -> cross-line spectral proximity is not checked.
- ``macro_cache_entries = 0``       -> the macro cache is treated as unbounded.

``tests/test_waveform.py`` pins the difference between those settings and the
defaults, so "the new check changed the answer" is a measured claim rather than
a described one.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple


# Severities that make a schedule invalid. ``advisory`` deliberately does not:
# a schedule can be perfectly executable and still be inefficient, and folding
# "this costs extra link bandwidth" into "this is illegal" would make the
# validator unable to express the difference.
BLOCKING_SEVERITIES = frozenset({"hard", "soft"})


@dataclass(frozen=True)
class RouterResourceConfig:
    """Finite resources available in the 4 K waveform router.

    All fields added after the initial Phase 4 model carry defaults, so existing
    callers keep their previous construction sites.

    Provenance of the spectral/capacity defaults: ``assumption``. See the
    per-field notes below for the reasoning, and treat every one of them as
    unverified until replaced by a measured isolation figure or a real SRAM
    macro from a control-ASIC datasheet.
    """

    waveform_generators: int
    drive_lines: int
    readout_lanes: int

    # Same-line spectral separation required between two overlapping tones on
    # one physical line. Conducted coupling on a shared line has no isolation
    # term at all, so this is the strict case.
    guard_band_hz: int = 20_000_000

    crosstalk_threshold: float = 0.02

    # Characteristic linewidth of the crosstalk detuning roll-off (see
    # ``WaveformRouterModel._crosstalk_score``). Assumption. Chosen equal to
    # ``guard_band_hz`` on purpose: the model already states 20 MHz as "close
    # enough in frequency to interact" for the guard band, and inventing a
    # second, unrelated spectral scale would mean the model contradicts itself
    # about how wide "nearby in frequency" is. 0 disables the roll-off and
    # restores the original frequency-blind crosstalk score.
    crosstalk_linewidth_hz: int = 20_000_000

    # Spectral separation required between two overlapping tones on DIFFERENT
    # lines. Assumption. Set to a quarter of ``guard_band_hz`` because
    # cross-line coupling travels a radiated/substrate/package path that carries
    # a real isolation term, so the same collision is weaker and needs less
    # separation to be tolerable. The ratio is judgement, not measurement - a
    # measured line-to-line isolation figure should replace it. 0 disables the
    # check entirely.
    cross_line_guard_band_hz: int = 5_000_000

    # Distinct calibrated pulse recipes the 4 K macro cache can hold at once.
    # Assumption. Sizing basis: a parametric macro record (envelope type,
    # duration, carrier, amplitude, phase, DRAG terms, calibration version,
    # safety limits) is order 128 B, so 256 entries is order 32 KB of 4 K SRAM -
    # small enough to be plausible in a cryo-CMOS router, large enough not to be
    # the binding constraint on a small tile. Replace with a real SRAM macro
    # area/power figure before quoting. 0 (or negative) means unbounded, which
    # is the model's original behaviour.
    macro_cache_entries: int = 256


@dataclass(frozen=True)
class MacroOperation:
    """One scheduled waveform/readout operation."""

    op_id: str
    macro_id: str
    targets: Tuple[str, ...]
    kind: str  # drive or measure
    start_tick: int
    duration_ticks: int
    frequency_hz: int
    amplitude: float
    line: str

    @property
    def end_tick(self) -> int:
        return self.start_tick + self.duration_ticks

    def overlaps(self, other: "MacroOperation") -> bool:
        return self.start_tick < other.end_tick and other.start_tick < self.end_tick


@dataclass(frozen=True)
class Conflict:
    """A schedule conflict detected by the router model.

    ``severity`` is one of:

    - ``hard``     - the schedule cannot be executed as written.
    - ``soft``     - executable, but expected to degrade the operation; the
                     scheduler should move it. Still invalidates the schedule.
    - ``advisory`` - executable and correct, but pays a cost elsewhere (link
                     bandwidth, latency). Reported, does NOT invalidate.
    """

    kind: str
    severity: str
    op_ids: Tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class WaveformValidationReport:
    """Validation result for a waveform schedule."""

    valid: bool
    conflicts: Tuple[Conflict, ...]
    metrics: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "conflicts": [asdict(conflict) for conflict in self.conflicts],
            "metrics": self.metrics,
        }


class WaveformRouterModel:
    """Static schedule validator for the cold waveform router.

    It does not produce physical waveforms. It answers the architecture question:
    can the limited 4 K routing fabric schedule these macro operations without
    resource, frequency, or crosstalk conflicts?
    """

    def __init__(self, config: RouterResourceConfig, crosstalk: Dict[Tuple[str, str], float] | None = None) -> None:
        self.config = config
        self.crosstalk = crosstalk or {}

    def validate(self, operations: Iterable[MacroOperation]) -> WaveformValidationReport:
        ops = sorted(list(operations), key=lambda op: (op.start_tick, op.op_id))
        conflicts: List[Conflict] = []
        conflicts.extend(self._pairwise_conflicts(ops))
        conflicts.extend(self._resource_conflicts(ops))
        conflicts.extend(self._macro_cache_conflicts(ops))
        metrics = self._metrics(ops, conflicts)
        valid = not any(conflict.severity in BLOCKING_SEVERITIES for conflict in conflicts)
        return WaveformValidationReport(valid=valid, conflicts=tuple(conflicts), metrics=metrics)

    def _pairwise_conflicts(self, ops: List[MacroOperation]) -> List[Conflict]:
        conflicts: List[Conflict] = []
        for i, a in enumerate(ops):
            for b in ops[i + 1 :]:
                if b.start_tick >= a.end_tick:
                    break
                if not a.overlaps(b):
                    continue
                shared_targets = set(a.targets) & set(b.targets)
                if shared_targets:
                    conflicts.append(
                        Conflict(
                            kind="same_target_overlap",
                            severity="hard",
                            op_ids=(a.op_id, b.op_id),
                            detail=f"overlap on targets {sorted(shared_targets)}",
                        )
                    )
                conflicts.extend(self._guard_band_conflicts(a, b))
                xtalk_score = self._crosstalk_score(a, b)
                if xtalk_score > self.config.crosstalk_threshold:
                    conflicts.append(
                        Conflict(
                            kind="crosstalk_threshold",
                            severity="soft",
                            op_ids=(a.op_id, b.op_id),
                            detail=f"estimated score {xtalk_score:.6f} above threshold {self.config.crosstalk_threshold}",
                        )
                    )
        return conflicts

    def _guard_band_conflicts(self, a: MacroOperation, b: MacroOperation) -> List[Conflict]:
        """Spectral proximity between two time-overlapping operations.

        The original model only checked pairs that shared BOTH the same line and
        the same kind. That missed two real cases, because neither radiated nor
        conducted coupling respects the router's line assignment:

        1. A drive tone and a measure tone on the SAME physical line that land
           close in frequency. They share one conductor, so there is no isolation
           term whatsoever between them - being different "kinds" of operation
           is a bookkeeping property of the scheduler, not a physical barrier.
           Reported ``hard``, same as a same-line same-kind collision.

        2. Two tones on DIFFERENT lines that land close in frequency. Reported
           ``soft``, not ``hard``, and this choice is deliberate: cross-line
           coupling has to cross a real isolation path (line-to-line crosstalk in
           the harness, package modes, substrate return currents), which
           attenuates it by an amount this model does not know. Calling it
           ``hard`` would assert that the collision is fatal, which requires an
           isolation measurement nobody here has. Calling it clean would assert
           the opposite. ``soft`` says what is actually known: the scheduler
           should move one of these tones, and if it cannot, the pair needs a
           measurement before it ships. It still invalidates the schedule.

        The two thresholds are separately configurable because they are not the
        same physical constraint - see ``RouterResourceConfig``.
        """

        delta = abs(a.frequency_hz - b.frequency_hz)
        if a.line == b.line:
            if delta < self.config.guard_band_hz:
                same_kind = "same kind" if a.kind == b.kind else f"{a.kind} vs {b.kind}"
                return [
                    Conflict(
                        kind="frequency_guard_band",
                        severity="hard",
                        op_ids=(a.op_id, b.op_id),
                        detail=(
                            f"same line {a.line} ({same_kind}), frequency spacing {delta} Hz "
                            f"below guard band {self.config.guard_band_hz} Hz"
                        ),
                    )
                ]
            return []

        cross_band = self.config.cross_line_guard_band_hz
        if cross_band > 0 and delta < cross_band:
            return [
                Conflict(
                    kind="cross_line_frequency_proximity",
                    severity="soft",
                    op_ids=(a.op_id, b.op_id),
                    detail=(
                        f"lines {a.line}/{b.line}, frequency spacing {delta} Hz below cross-line "
                        f"guard band {cross_band} Hz (weaker than a same-line collision: "
                        f"attenuated by unmeasured line-to-line isolation)"
                    ),
                )
            ]
        return []

    def _resource_conflicts(self, ops: List[MacroOperation]) -> List[Conflict]:
        conflicts: List[Conflict] = []
        ticks = sorted({tick for op in ops for tick in (op.start_tick, op.end_tick)})
        for tick in ticks:
            active = [op for op in ops if op.start_tick <= tick < op.end_tick]
            active_drive = [op for op in active if op.kind == "drive"]
            active_measure = [op for op in active if op.kind == "measure"]
            if len(active_drive) > self.config.waveform_generators:
                conflicts.append(
                    Conflict(
                        kind="waveform_generator_capacity",
                        severity="hard",
                        op_ids=tuple(op.op_id for op in active_drive),
                        detail=f"{len(active_drive)} active drive ops at tick {tick}, capacity {self.config.waveform_generators}",
                    )
                )
            drive_lines = {op.line for op in active_drive}
            if len(drive_lines) > self.config.drive_lines:
                conflicts.append(
                    Conflict(
                        kind="drive_line_capacity",
                        severity="hard",
                        op_ids=tuple(op.op_id for op in active_drive),
                        detail=f"{len(drive_lines)} active drive lines at tick {tick}, capacity {self.config.drive_lines}",
                    )
                )
            readout_lines = {op.line for op in active_measure}
            if len(readout_lines) > self.config.readout_lanes:
                conflicts.append(
                    Conflict(
                        kind="readout_lane_capacity",
                        severity="hard",
                        op_ids=tuple(op.op_id for op in active_measure),
                        detail=f"{len(readout_lines)} active readout lanes at tick {tick}, capacity {self.config.readout_lanes}",
                    )
                )
        return conflicts

    def _macro_cache_conflicts(self, ops: List[MacroOperation]) -> List[Conflict]:
        """Check the schedule's distinct-macro count against 4 K cache capacity.

        The whole low-packet-rate argument for this architecture is that
        calibrated pulse recipes live at 4 K and are addressed by a slot index
        rather than streamed. That makes cache capacity a real finite resource:
        SRAM at 4 K costs power and area, and the model previously treated it as
        infinite.

        Reported as ``advisory``, NOT ``hard`` or ``soft``, because an overflow
        does not make the schedule wrong. It makes it more expensive: macros
        beyond capacity have to be re-loaded over the optical link mid-schedule,
        which spends the exact downlink budget ``budget.py`` says is the binding
        constraint at scale. A validator that refused such a schedule would be
        reporting a throughput cost as a correctness violation.

        Limitation, stated rather than hidden: this counts DISTINCT macros over
        the whole schedule, which is the capacity needed to never re-load
        anything. It is not a temporal working-set/LRU model, so
        ``cache_overflow_count`` is a LOWER bound on the number of re-loads - a
        schedule that thrashes between two macro sets can re-load far more times
        than this number. A real eviction model needs the access order and the
        cache policy, neither of which this static check has.
        """

        capacity = self.config.macro_cache_entries
        if capacity <= 0 or not ops:
            return []
        distinct = sorted({op.macro_id for op in ops})
        if len(distinct) <= capacity:
            return []
        overflow = len(distinct) - capacity
        return [
            Conflict(
                kind="macro_cache_overflow",
                severity="advisory",
                op_ids=tuple(op.op_id for op in ops),
                detail=(
                    f"{len(distinct)} distinct macros required, cache holds {capacity}; "
                    f"at least {overflow} macro(s) must be re-loaded over the link mid-schedule"
                ),
            )
        ]

    def _crosstalk_score(self, a: MacroOperation, b: MacroOperation) -> float:
        """Screening heuristic for how dangerous two simultaneous tones are.

        THIS IS NOT A PHYSICAL SIMULATION. It is a cheap ordering function whose
        only job is to let the scheduler reject the obviously bad pairs before
        anything expensive runs. A number out of here is not a predicted error
        rate and must never be quoted as one.

        The score is::

            max over target pairs of  |amp_a| * |amp_b| * C[qa][qb] * S(delta_f)

        where ``C`` is the static per-pair coupling matrix and ``S`` is a
        Lorentzian-like detuning suppression::

            S(delta_f) = 1 / (1 + (delta_f / linewidth)^2)

        The detuning term exists because the previous version had none, which
        made the score a lookup table rather than even a heuristic: two drives
        2 GHz apart scored identically to two drives 1 MHz apart at the same
        amplitudes, and they are not remotely equally dangerous. The Lorentzian
        shape is chosen because off-resonant driving of a two-level system falls
        off as a squared detuning in the weak-drive limit, so it is at least the
        right *shape*; the linewidth constant is an ``assumption``
        (``RouterResourceConfig.crosstalk_linewidth_hz``), not a fit.

        What this deliberately does NOT model:

        - package modes and box resonances, which can make a far-detuned pair
          dangerous again at specific frequencies;
        - line impedance, reflections, and frequency-dependent attenuation;
        - any measured calibration data - ``C`` is a synthetic neighbourhood
          matrix, not a measured crosstalk matrix;
        - AC-Stark shifts, leakage to higher levels, and time-domain effects of
          pulse envelopes (only the carrier frequency is used);
        - phase relationships between the two tones.

        Setting ``crosstalk_linewidth_hz = 0`` disables the suppression term and
        reproduces the original frequency-blind score exactly.
        """

        linewidth = self.config.crosstalk_linewidth_hz
        if linewidth > 0:
            detuning_ratio = abs(a.frequency_hz - b.frequency_hz) / float(linewidth)
            suppression = 1.0 / (1.0 + detuning_ratio * detuning_ratio)
        else:
            suppression = 1.0

        score = 0.0
        for qa in a.targets:
            for qb in b.targets:
                if qa == qb:
                    continue
                coupling = self.crosstalk.get((qa, qb), self.crosstalk.get((qb, qa), 0.0))
                score = max(score, abs(a.amplitude) * abs(b.amplitude) * coupling * suppression)
        return score

    def _metrics(self, ops: List[MacroOperation], conflicts: List[Conflict]) -> Dict[str, Any]:
        capacity = self.config.macro_cache_entries
        distinct_macros = len({op.macro_id for op in ops})
        cache_overflow_count = max(0, distinct_macros - capacity) if capacity > 0 else 0
        if not ops:
            return {
                "operation_count": 0,
                "makespan_ticks": 0,
                "hard_conflicts": 0,
                "soft_conflicts": 0,
                "advisory_conflicts": 0,
                "max_parallel_drive_ops": 0,
                "max_parallel_measure_ops": 0,
                "distinct_macros": 0,
                "macro_cache_entries": capacity,
                "cache_overflow_count": 0,
            }
        ticks = sorted({tick for op in ops for tick in (op.start_tick, op.end_tick)})
        max_drive = 0
        max_measure = 0
        for tick in ticks:
            active = [op for op in ops if op.start_tick <= tick < op.end_tick]
            max_drive = max(max_drive, sum(1 for op in active if op.kind == "drive"))
            max_measure = max(max_measure, sum(1 for op in active if op.kind == "measure"))
        return {
            "operation_count": len(ops),
            "makespan_ticks": max(op.end_tick for op in ops) - min(op.start_tick for op in ops),
            "hard_conflicts": sum(1 for conflict in conflicts if conflict.severity == "hard"),
            "soft_conflicts": sum(1 for conflict in conflicts if conflict.severity == "soft"),
            "advisory_conflicts": sum(1 for conflict in conflicts if conflict.severity == "advisory"),
            "max_parallel_drive_ops": max_drive,
            "max_parallel_measure_ops": max_measure,
            "distinct_macros": distinct_macros,
            "macro_cache_entries": capacity,
            "cache_overflow_count": cache_overflow_count,
        }


def legacy_router_config(waveform_generators: int, drive_lines: int, readout_lanes: int) -> RouterResourceConfig:
    """Config switching off every *configurable* check added after the Phase 4 MVP.

    This exists so "the new checks changed the answer" can be measured against
    the old answer in the same process, instead of being asserted from memory.
    Used by ``tests/test_waveform.py`` and by the demo artifact writer.

    NOT restored by this config, and deliberately so: same-line guard-band checks
    now run regardless of operation ``kind``. Two tones sharing one physical
    conductor collide whether the scheduler labels them ``drive`` or ``measure``,
    and there is no defensible parameter value that makes that untrue - so it
    gets no kill switch. The consequence is that a "legacy" report here is the
    old model on everything except that one case. ``tests/test_waveform.py``
    demonstrates that case against the old *predicate* instead.
    """

    return RouterResourceConfig(
        waveform_generators=waveform_generators,
        drive_lines=drive_lines,
        readout_lanes=readout_lanes,
        crosstalk_linewidth_hz=0,
        cross_line_guard_band_hz=0,
        macro_cache_entries=0,
    )


def default_crosstalk_matrix(qubits: int, nearest_neighbor: float = 0.08, next_neighbor: float = 0.015) -> Dict[Tuple[str, str], float]:
    """Create a simple line-neighborhood crosstalk matrix."""

    matrix: Dict[Tuple[str, str], float] = {}
    for i in range(qubits):
        if i + 1 < qubits:
            matrix[(f"Q{i}", f"Q{i+1}")] = nearest_neighbor
        if i + 2 < qubits:
            matrix[(f"Q{i}", f"Q{i+2}")] = next_neighbor
    return matrix


def example_valid_schedule() -> List[MacroOperation]:
    return [
        MacroOperation("op1", "X90_Q0", ("Q0",), "drive", 100, 32, 5_100_000_000, 0.30, "drive0"),
        MacroOperation("op2", "X90_Q3", ("Q3",), "drive", 100, 32, 5_180_000_000, 0.30, "drive0"),
        MacroOperation("op3", "X90_Q6", ("Q6",), "drive", 140, 32, 5_260_000_000, 0.30, "drive1"),
        MacroOperation("op4", "MEAS_Q0_Q1", ("Q0", "Q1"), "measure", 220, 800, 6_700_000_000, 0.10, "readout0"),
    ]


def example_invalid_schedule() -> List[MacroOperation]:
    return [
        MacroOperation("bad1", "X90_Q0", ("Q0",), "drive", 100, 64, 5_100_000_000, 0.70, "drive0"),
        MacroOperation("bad2", "Y90_Q0", ("Q0",), "drive", 110, 64, 5_105_000_000, 0.70, "drive0"),
        MacroOperation("bad3", "X90_Q1", ("Q1",), "drive", 115, 64, 5_110_000_000, 0.70, "drive0"),
        MacroOperation("bad4", "X90_Q2", ("Q2",), "drive", 120, 64, 5_500_000_000, 0.70, "drive1"),
    ]


def example_cross_line_cache_schedule() -> List[MacroOperation]:
    """Schedule that ONLY the post-revision checks can flag.

    Constructed so the pre-revision model reports it completely clean: no shared
    targets, no same-line pair inside the guard band, and target qubits spaced
    far enough apart that ``default_crosstalk_matrix`` gives every pair zero
    coupling. What is left is exactly the two blind spots this revision closes -
    a cross-line spectral collision (``x1``/``x2``, 2 MHz apart on ``drive0``
    versus ``drive1``) and a distinct-macro count above a small cache.

    It is a constructed demonstration case, not a realistic circuit.
    """

    return [
        MacroOperation("x1", "M0", ("Q0",), "drive", 100, 64, 5_100_000_000, 0.40, "drive0"),
        MacroOperation("x2", "M1", ("Q4",), "drive", 100, 64, 5_102_000_000, 0.40, "drive1"),
        MacroOperation("x3", "M2", ("Q8",), "drive", 100, 64, 5_400_000_000, 0.40, "drive0"),
        MacroOperation("x4", "M3", ("Q12",), "drive", 100, 64, 5_700_000_000, 0.40, "drive1"),
        MacroOperation("x5", "M4", ("Q16",), "drive", 100, 64, 6_000_000_000, 0.40, "drive0"),
    ]


def write_waveform_demo_artifacts(run_dir: Path) -> Dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    crosstalk = default_crosstalk_matrix(20)
    base_config = RouterResourceConfig(waveform_generators=2, drive_lines=2, readout_lanes=1)
    model = WaveformRouterModel(base_config, crosstalk=crosstalk)
    legacy_model = WaveformRouterModel(legacy_router_config(2, 2, 1), crosstalk=crosstalk)

    valid_report = model.validate(example_valid_schedule())
    invalid_report = model.validate(example_invalid_schedule())

    # The cross-line/cache demo needs headroom on the resource counters, or the
    # generator-capacity check fires first and hides the checks being shown.
    cross_config = RouterResourceConfig(
        waveform_generators=5,
        drive_lines=2,
        readout_lanes=1,
        macro_cache_entries=4,
    )
    cross_model = WaveformRouterModel(cross_config, crosstalk=crosstalk)
    legacy_cross_model = WaveformRouterModel(legacy_router_config(5, 2, 1), crosstalk=crosstalk)
    cross_report = cross_model.validate(example_cross_line_cache_schedule())

    # Same schedules, every new check disabled. This is what the model said
    # before this revision; the summary table prints both so the delta is a
    # measured number and not a recollection.
    legacy_valid = legacy_model.validate(example_valid_schedule())
    legacy_invalid = legacy_model.validate(example_invalid_schedule())
    legacy_cross = legacy_cross_model.validate(example_cross_line_cache_schedule())

    result = {
        "valid_schedule": valid_report.to_dict(),
        "invalid_schedule": invalid_report.to_dict(),
        "cross_line_cache_schedule": cross_report.to_dict(),
        "legacy_model": {
            "valid_schedule": legacy_valid.to_dict(),
            "invalid_schedule": legacy_invalid.to_dict(),
            "cross_line_cache_schedule": legacy_cross.to_dict(),
        },
        "claim_boundary": (
            "Static scheduling/resource model only; not physical microwave simulation. "
            "Guard bands, the crosstalk detuning linewidth, and the macro-cache capacity "
            "are all assumptions with no measured source."
        ),
    }
    (run_dir / "waveform_conflict_report.json").write_text(
        json.dumps(result, indent=2, sort_keys=True), encoding="utf-8", newline="\n"
    )

    def row(name: str, new: WaveformValidationReport, old: WaveformValidationReport) -> str:
        return (
            f"| {name} | {old.valid} -> {new.valid} "
            f"| {old.metrics['hard_conflicts']} -> {new.metrics['hard_conflicts']} "
            f"| {old.metrics['soft_conflicts']} -> {new.metrics['soft_conflicts']} "
            f"| {old.metrics['advisory_conflicts']} -> {new.metrics['advisory_conflicts']} "
            f"| {new.metrics['distinct_macros']} / {new.metrics['macro_cache_entries']} |"
        )

    lines = [
        "# Phase 4 Waveform Router Conflict Demo",
        "",
        "This validates finite 4 K waveform-router resources and reports schedule conflicts.",
        "",
        "Every number below is produced by this run. `legacy` is the same model with the",
        "three checks added in this revision switched off (`legacy_router_config`), so the",
        "before/after column is measured in-process rather than remembered.",
        "",
        "| Schedule | Valid (legacy -> now) | Hard | Soft | Advisory | Distinct macros / cache |",
        "|---|---|---|---|---|---|",
        row("valid", valid_report, legacy_valid),
        row("invalid", invalid_report, legacy_invalid),
        row("cross_line_cache", cross_report, legacy_cross),
        "",
        "## Invalid schedule conflicts",
        "",
    ]
    for conflict in invalid_report.conflicts:
        lines.append(f"- `{conflict.kind}` ({conflict.severity}) on {', '.join(conflict.op_ids)}: {conflict.detail}")
    lines.extend(
        [
            "",
            "## Cross-line / macro-cache schedule conflicts",
            "",
            "The legacy model reports this schedule as completely clean. It is not.",
            "",
        ]
    )
    for conflict in cross_report.conflicts:
        lines.append(f"- `{conflict.kind}` ({conflict.severity}) on {', '.join(conflict.op_ids)}: {conflict.detail}")
    lines.extend(
        [
            "",
            "## Claim boundary",
            "",
            "The model checks schedule/resource/crosstalk constraints only. It does not claim physical pulse fidelity.",
            "The crosstalk score is a screening heuristic: it ignores package modes, line impedance,",
            "and all measured calibration data. The guard bands, the crosstalk detuning linewidth,",
            "and the macro-cache capacity are assumptions with no measured source.",
            "",
            "`advisory` conflicts do not invalidate a schedule. A macro-cache overflow is executable;",
            "it costs downlink bandwidth for mid-schedule re-loads, and `cache_overflow_count` is a",
            "lower bound on those re-loads because this is a distinct-macro count, not an LRU model.",
        ]
    )
    (run_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return result
