# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 6 compiler and orchestrator: gate list -> OPQCP packet schedule.

This is the layer that turns a circuit into something the 4 K router can
actually execute. It exists to answer one question the earlier phases could
not: the Phase 3b link budget assumes a macro cache that works and a batch that
is full, and Phase 4 can only *validate* a schedule someone else produced.
Nothing in the repository actually produced one.

Pipeline (each stage is a separate, testable function):

    gates
      -> normalize + calibrate      (``_build_macro``)
      -> layer under dependencies   (``_pack_layers``)
      -> assign absolute ticks      (``_assign_ticks``)
      -> allocate macro cache slots (``_MacroCache``, LRU, finite)
      -> emit OPQCP packets         (``_Emitter``)
      -> verify against the router model (``WaveformRouterModel.validate``)

Three design decisions worth stating up front, because each one is a place a
compiler can quietly lie:

1. **The scheduler consults the validator instead of re-implementing it.**
   ``_layer_ok`` asks ``WaveformRouterModel.validate`` whether a candidate layer
   is legal. A hand-written copy of the guard-band and capacity rules would
   drift from ``waveform.py`` the first time either changed, and the drift would
   show up as a compiler that emits schedules the router rejects. The cost is a
   quadratic-ish scheduling loop, which is irrelevant at these circuit sizes.

2. **Packets are emitted unauthenticated, and the authenticated size is a
   counterfactual.** ``WarmController.schedule_packets`` calls ``packet.encode()``
   with no key, so an AUTH-flagged program would raise before it ever reached the
   router - the program would be unrunnable in the very simulator that verifies
   it. ``total_wire_bytes_authenticated`` is therefore computed by re-encoding a
   copy with the AUTH flag set, and is labelled as such.

3. **Every reported byte count is ``len(packet.encode())``**, not a formula.

**A defect this compiler found in the protocol, and how it was closed.** A
``RUN_BATCH`` operation references a macro cache *slot*, not a macro. The router
originally checked only that the slot was non-empty, so a compiler that evicted
a slot its own open batch still referenced executed the WRONG pulse - right
qubit, right tick, every metric reporting success. Measured end to end at 30
mismatched ops with zero blocked (`examples/run_phase6_compiler.py`).

Two independent defences now exist, and both are needed:

1. ``split_batches_on_cache_pressure`` (compiler-side) closes the batch before
   the eviction, so the hazard never reaches the wire. This is what should run.
2. ``BatchOp.slot_epoch`` (protocol-side) is a per-slot generation counter that
   the emitter mirrors from ``next_slot_epoch``. The router blocks an op whose
   epoch is stale. It costs zero extra wire bytes - it occupies the byte that
   used to be ``reserved`` - and it means the execution is safe even when the
   compiler is wrong. Turning defence 1 off now produces 30 explicit refusals
   instead of 30 silent mis-executions.

Being blocked is not being correct; defence 2 converts a wrong answer into a
failed run, which is the whole point.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .protocol import (
    MAX_BATCH_OPS,
    BatchOp,
    BatchOpKind,
    Flags,
    Opcode,
    Packet,
    SLOT_EPOCH_UNCHECKED,
    make_load_macro,
    make_measure,
    make_run_batch,
    make_run_macro,
    make_sync,
    next_slot_epoch,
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
    WaveformValidationReport,
    default_crosstalk_matrix,
)


class CompilerError(Exception):
    """Base class for compiler rejections."""


class CalibrationError(CompilerError):
    """A gate references a qubit or gate name with no calibration entry."""


class SchedulingError(CompilerError):
    """A gate cannot be placed in ANY layer, even alone.

    This is the honest failure mode of a finite-resource scheduler: pushing an
    op to a later layer repairs contention, but it cannot repair "the router has
    zero readout lanes and this is a measurement".
    """


# ---------------------------------------------------------------------------
# Circuit input format
# ---------------------------------------------------------------------------
#
# Deliberately tiny. Doc 05 lists five increasingly rich input levels; this
# implements level 1 (simple gate list) only. A half-built quantum IR would be
# more surface with no more decisiveness, which is the same trade Phase 3b
# already refused.

SINGLE_QUBIT_GATES = frozenset({"X90", "Y90", "X180", "Y180", "Z"})
TWO_QUBIT_GATES = frozenset({"CZ", "CNOT"})
MEASURE_GATE = "MEASURE"


@dataclass(frozen=True)
class Gate:
    """One gate in the input circuit."""

    name: str
    targets: Tuple[str, ...]

    @property
    def is_measure(self) -> bool:
        return self.name == MEASURE_GATE


def gate(name: str, *targets: str) -> Gate:
    """Convenience constructor: ``gate("CZ", "Q0", "Q1")``."""

    return Gate(name=name, targets=tuple(targets))


@dataclass(frozen=True)
class QubitCalibration:
    """Per-qubit calibration the scheduler needs (doc 05 'scheduling constraints')."""

    qubit: str
    drive_hz: int
    readout_hz: int
    drive_line: str
    readout_line: str
    channel_group: int


@dataclass(frozen=True)
class GateCalibration:
    """Per-gate-name pulse parameters."""

    duration_ticks: int
    amplitude: float
    phase_deg: float = 0.0


# Provenance: ``assumption``. Durations are order-of-magnitude plausible for
# superconducting qubits at a 1 ns tick (20-40 ns single-qubit, ~100 ns
# two-qubit, ~800 ns readout) but no device was measured. They exist so the
# scheduler has something to pack; they are not a calibration result.
DEFAULT_GATE_CALIBRATION: Dict[str, GateCalibration] = {
    "X90": GateCalibration(duration_ticks=32, amplitude=0.30),
    "Y90": GateCalibration(duration_ticks=32, amplitude=0.30, phase_deg=90.0),
    "X180": GateCalibration(duration_ticks=48, amplitude=0.50),
    "Y180": GateCalibration(duration_ticks=48, amplitude=0.50, phase_deg=90.0),
    "Z": GateCalibration(duration_ticks=16, amplitude=0.15),
    "CZ": GateCalibration(duration_ticks=96, amplitude=0.45),
    "CNOT": GateCalibration(duration_ticks=120, amplitude=0.45),
    MEASURE_GATE: GateCalibration(duration_ticks=800, amplitude=0.10),
}


def linear_chip_calibration(
    qubit_count: int,
    drive_lines: int = 2,
    readout_lanes: int = 2,
    channel_groups: int = 4,
    drive_base_hz: int = 4_800_000_000,
    drive_spacing_hz: int = 60_000_000,
    readout_base_hz: int = 6_400_000_000,
    readout_spacing_hz: int = 40_000_000,
) -> Dict[str, QubitCalibration]:
    """Frequency-plan a linear chip so same-line neighbours clear the guard band.

    Qubit *i* sits on drive line ``i % drive_lines``, so two qubits sharing a
    line are at least ``drive_lines * drive_spacing_hz`` apart. With the default
    20 MHz guard band in ``RouterResourceConfig`` that is 120 MHz of margin -
    deliberately comfortable, so a guard-band conflict in a test means the
    compiler did something wrong rather than the frequency plan being tight.
    """

    if qubit_count < 1:
        raise CalibrationError("qubit_count must be at least 1")
    if drive_lines < 1 or readout_lanes < 1 or channel_groups < 1:
        raise CalibrationError("line/lane/group counts must be at least 1")

    return {
        f"Q{i}": QubitCalibration(
            qubit=f"Q{i}",
            drive_hz=drive_base_hz + i * drive_spacing_hz,
            readout_hz=readout_base_hz + i * readout_spacing_hz,
            drive_line=f"drive{i % drive_lines}",
            readout_line=f"readout{i % readout_lanes}",
            channel_group=i % channel_groups,
        )
        for i in range(qubit_count)
    }


@dataclass(frozen=True)
class CompilerConfig:
    """Everything the emitter needs that is not per-qubit calibration."""

    resources: RouterResourceConfig
    macro_cache_size: int = 32
    ops_per_packet: int = 16
    tile_id: int = 1
    tick_hz: int = 1_000_000_000
    sync_tick: int = 1_000
    program_start_tick: int = 2_000
    layer_gap_ticks: int = 8
    preload_margin_ticks: int = 8
    auth_key: bytes = b"\x00" * 32
    send_start_tick: int = 0
    send_spacing_ticks: int = 1
    link_latency_ticks: int = 50
    max_makespan_ticks: Optional[int] = None
    split_batches_on_cache_pressure: bool = True


# ---------------------------------------------------------------------------
# Intermediate representation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MacroDefinition:
    """One calibrated pulse. The cache key is ``macro_id``.

    ``macro_id`` encodes gate name, targets AND carrier frequency, because a
    re-tuned qubit is a different pulse even though it is the same gate on the
    same wire - collapsing them would let a stale calibration be replayed from
    cache with no way to notice.
    """

    macro_id: str
    kind: str  # "drive" or "measure", matching waveform.MacroOperation
    targets: Tuple[str, ...]
    duration_ticks: int
    carrier_hz: int
    amplitude: float
    phase_deg: float
    line: str
    channel_group: int


@dataclass(frozen=True)
class ScheduledOp:
    """One macro placed on the timeline."""

    op_id: str
    gate_index: int
    layer: int
    start_tick: int
    macro: MacroDefinition

    @property
    def end_tick(self) -> int:
        return self.start_tick + self.macro.duration_ticks

    def to_macro_operation(self) -> MacroOperation:
        return MacroOperation(
            op_id=self.op_id,
            macro_id=self.macro.macro_id,
            targets=self.macro.targets,
            kind=self.macro.kind,
            start_tick=self.start_tick,
            duration_ticks=self.macro.duration_ticks,
            frequency_hz=self.macro.carrier_hz,
            amplitude=self.macro.amplitude,
            line=self.macro.line,
        )


@dataclass(frozen=True)
class ExpectedExecution:
    """What the compiler INTENDED the router to do for one operation.

    Kept separately from the packets so ``verify_execution`` can compare intent
    against the simulator trace. Without this, "the router executed 214 ops" is
    not evidence that it executed the RIGHT 214 ops.
    """

    sequence_id: int
    index: Optional[int]  # None for a single-operation packet
    opcode: str
    kind: str
    macro_id: str
    targets: Tuple[str, ...]
    execute_tick: int


@dataclass(frozen=True)
class Diagnostic:
    """A problem the compiler found and is reporting rather than hiding."""

    kind: str
    severity: str  # "hard" | "soft" | "info"
    detail: str
    refs: Tuple[str, ...] = ()


@dataclass(frozen=True)
class CompiledProgram:
    """Compiler output: packets, intent, verification, and metrics."""

    packets: Tuple[Packet, ...]
    operations: Tuple[ScheduledOp, ...]
    expected_executions: Tuple[ExpectedExecution, ...]
    validation: WaveformValidationReport
    diagnostics: Tuple[Diagnostic, ...]
    metrics: Dict[str, Any]

    @property
    def feasible(self) -> bool:
        """True when nothing hard was found. Soft findings do not block."""

        return self.validation.valid and not any(d.severity == "hard" for d in self.diagnostics)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feasible": self.feasible,
            "metrics": self.metrics,
            "validation": self.validation.to_dict(),
            "diagnostics": [asdict(d) for d in self.diagnostics],
        }


# ---------------------------------------------------------------------------
# Stage 1: normalize + calibrate
# ---------------------------------------------------------------------------


def _build_macro(
    g: Gate,
    calibration: Mapping[str, QubitCalibration],
    gate_calibration: Mapping[str, GateCalibration],
) -> MacroDefinition:
    if g.name not in gate_calibration:
        raise CalibrationError(f"no gate calibration for '{g.name}'")
    if not g.targets:
        raise CalibrationError(f"gate '{g.name}' has no targets")
    for qubit in g.targets:
        if qubit not in calibration:
            raise CalibrationError(f"no qubit calibration for '{qubit}' (gate '{g.name}')")
    if len(set(g.targets)) != len(g.targets):
        raise CalibrationError(f"gate '{g.name}' repeats a target: {g.targets}")

    cal = gate_calibration[g.name]

    if g.name in SINGLE_QUBIT_GATES:
        if len(g.targets) != 1:
            raise CalibrationError(f"'{g.name}' is single-qubit but got {len(g.targets)} targets")
        q = calibration[g.targets[0]]
        return MacroDefinition(
            macro_id=f"{g.name}_{g.targets[0]}_f{q.drive_hz}",
            kind="drive",
            targets=g.targets,
            duration_ticks=cal.duration_ticks,
            carrier_hz=q.drive_hz,
            amplitude=cal.amplitude,
            phase_deg=cal.phase_deg,
            line=q.drive_line,
            channel_group=q.channel_group,
        )

    if g.name in TWO_QUBIT_GATES:
        if len(g.targets) != 2:
            raise CalibrationError(f"'{g.name}' is two-qubit but got {len(g.targets)} targets")
        a, b = calibration[g.targets[0]], calibration[g.targets[1]]
        # Carrier midway between the two qubits: a placeholder for a real
        # coupler calibration, chosen so the frequency plan stays deterministic.
        carrier = (a.drive_hz + b.drive_hz) // 2
        return MacroDefinition(
            macro_id=f"{g.name}_{'-'.join(g.targets)}_f{carrier}",
            kind="drive",
            targets=g.targets,
            duration_ticks=cal.duration_ticks,
            carrier_hz=carrier,
            amplitude=cal.amplitude,
            phase_deg=cal.phase_deg,
            line=a.drive_line,
            channel_group=a.channel_group,
        )

    if g.is_measure:
        first = calibration[g.targets[0]]
        return MacroDefinition(
            macro_id=f"MEAS_{'-'.join(g.targets)}_f{first.readout_hz}",
            kind="measure",
            targets=g.targets,
            duration_ticks=cal.duration_ticks,
            carrier_hz=first.readout_hz,
            amplitude=cal.amplitude,
            phase_deg=cal.phase_deg,
            line=first.readout_line,
            channel_group=first.channel_group,
        )

    raise CalibrationError(
        f"unknown gate '{g.name}'; known: {sorted(SINGLE_QUBIT_GATES | TWO_QUBIT_GATES | {MEASURE_GATE})}"
    )


# ---------------------------------------------------------------------------
# Stage 2: layering
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _PendingOp:
    op_id: str
    gate_index: int
    macro: MacroDefinition


def _layer_ok(ops: Sequence[_PendingOp], model: WaveformRouterModel) -> bool:
    """Ask the ROUTER MODEL whether these ops may run simultaneously.

    All ops in a layer start at the same tick, so validating them at tick 0 is
    exactly the intra-layer question. Layers are later spaced by the longest op
    in the preceding layer, so no two layers overlap and this local check is
    sufficient for the whole schedule - asserted by the full-schedule
    ``validate`` call at the end of ``compile_circuit``.

    The verdict is ``report.valid``, NOT ``not report.conflicts``. The router
    model has an ``advisory`` severity for findings that cost throughput without
    making the schedule illegal (macro-cache overflow is one). Treating those as
    blocking would make the scheduler serialize a circuit forever trying to
    repair something serialization cannot change.
    """

    candidate = [
        MacroOperation(
            op_id=op.op_id,
            macro_id=op.macro.macro_id,
            targets=op.macro.targets,
            kind=op.macro.kind,
            start_tick=0,
            duration_ticks=op.macro.duration_ticks,
            frequency_hz=op.macro.carrier_hz,
            amplitude=op.macro.amplitude,
            line=op.macro.line,
        )
        for op in ops
    ]
    return model.validate(candidate).valid


def _pack_layers(pending: Sequence[_PendingOp], model: WaveformRouterModel) -> List[List[_PendingOp]]:
    """Greedy as-soon-as-possible list scheduling under router resources.

    Repair strategy is "push to a later layer". That is the only repair a
    resource conflict admits without changing the circuit, and it is why the
    compiler never emits a schedule the validator rejects. A gate that conflicts
    with an EMPTY layer cannot be repaired at all and raises.
    """

    layers: List[List[_PendingOp]] = []
    last_layer_for_qubit: Dict[str, int] = {}

    for op in pending:
        earliest = 0
        for qubit in op.macro.targets:
            earliest = max(earliest, last_layer_for_qubit.get(qubit, -1) + 1)
        while len(layers) < earliest:
            layers.append([])

        placed: Optional[int] = None
        for index in range(earliest, len(layers)):
            candidate = layers[index] + [op]
            if _layer_ok(candidate, model):
                layers[index] = candidate
                placed = index
                break

        if placed is None:
            if not _layer_ok([op], model):
                raise SchedulingError(
                    f"{op.op_id} ({op.macro.macro_id}, kind={op.macro.kind}) conflicts with the router "
                    f"model even alone in an empty layer; no amount of serialization repairs this"
                )
            layers.append([op])
            placed = len(layers) - 1

        for qubit in op.macro.targets:
            last_layer_for_qubit[qubit] = placed

    return [layer for layer in layers if layer]


def _assign_ticks(layers: Sequence[Sequence[_PendingOp]], config: CompilerConfig) -> Tuple[ScheduledOp, ...]:
    """Give every op an absolute tick. Layers never overlap, by construction."""

    scheduled: List[ScheduledOp] = []
    tick = config.program_start_tick
    for layer_index, layer in enumerate(layers):
        for op in layer:
            scheduled.append(
                ScheduledOp(
                    op_id=op.op_id,
                    gate_index=op.gate_index,
                    layer=layer_index,
                    start_tick=tick,
                    macro=op.macro,
                )
            )
        tick += max(op.macro.duration_ticks for op in layer) + config.layer_gap_ticks
    return tuple(scheduled)


# ---------------------------------------------------------------------------
# Stage 3: finite macro cache
# ---------------------------------------------------------------------------


class _MacroCache:
    """LRU macro-slot cache with a hard slot count.

    The whole low-packet-rate argument for this architecture assumes the router
    keeps calibrated pulses locally. A cache that is modelled as infinite proves
    that assumption by asserting it, so this one is finite and reports its own
    miss and reload counts.
    """

    def __init__(self, size: int) -> None:
        if size < 1:
            raise CompilerError("macro_cache_size must be at least 1")
        self.size = size
        self.slot_of: Dict[str, int] = {}
        self.macro_in_slot: Dict[int, str] = {}
        self._recency: List[str] = []  # least-recently-used first
        self._free: List[int] = list(range(size))
        self.requests = 0
        self.hits = 0
        self.misses = 0
        self.reloads = 0
        self.evictions = 0
        self._ever_seen: Set[str] = set()

    def lookup(self, macro_id: str) -> Optional[int]:
        self.requests += 1
        slot = self.slot_of.get(macro_id)
        if slot is None:
            self.misses += 1
            if macro_id in self._ever_seen:
                self.reloads += 1
            return None
        self.hits += 1
        self._touch(macro_id)
        return slot

    def victim(self) -> Optional[str]:
        """The macro that ``insert`` would evict right now, or None if a slot is free."""

        if self._free:
            return None
        return self._recency[0]

    def insert(self, macro_id: str) -> Tuple[int, Optional[str]]:
        evicted: Optional[str] = None
        if not self._free:
            evicted = self._recency.pop(0)
            slot = self.slot_of.pop(evicted)
            del self.macro_in_slot[slot]
            self._free.append(slot)
            self.evictions += 1
        slot = self._free.pop(0)
        self.slot_of[macro_id] = slot
        self.macro_in_slot[slot] = macro_id
        self._recency.append(macro_id)
        self._ever_seen.add(macro_id)
        return slot, evicted

    def _touch(self, macro_id: str) -> None:
        self._recency.remove(macro_id)
        self._recency.append(macro_id)

    def stats(self) -> Dict[str, Any]:
        return {
            "size": self.size,
            "distinct_macros": len(self._ever_seen),
            "requests": self.requests,
            "hits": self.hits,
            "misses": self.misses,
            "reloads": self.reloads,
            "evictions": self.evictions,
            "hit_rate": (self.hits / self.requests) if self.requests else 0.0,
        }


# ---------------------------------------------------------------------------
# Stage 4: packet emission
# ---------------------------------------------------------------------------


class _Emitter:
    """Turns scheduled ops into real OPQCP packets.

    Two emission modes share one cache so the batched-vs-unbatched comparison
    measures the packet format and nothing else:

    - ``ops_per_packet == 1``: ``RUN_MACRO`` / ``MEASURE``, one op per packet.
    - ``ops_per_packet >= 2``: ``RUN_BATCH`` with binary op records.

    ``LOAD_MACRO`` is emitted in BOTH modes, including for readout macros that
    only the batched mode strictly needs. Keeping the load traffic identical is
    what makes the compression ratio attributable to the execution packets
    rather than to an accounting difference.
    """

    def __init__(self, config: CompilerConfig) -> None:
        if config.ops_per_packet < 1:
            raise CompilerError("ops_per_packet must be at least 1")
        if config.ops_per_packet > MAX_BATCH_OPS:
            raise CompilerError(f"ops_per_packet {config.ops_per_packet} exceeds MAX_BATCH_OPS={MAX_BATCH_OPS}")
        self.config = config
        self.cache = _MacroCache(config.macro_cache_size)
        self.packets: List[Packet] = []
        self.expected: List[ExpectedExecution] = []
        self.diagnostics: List[Diagnostic] = []
        self.batches_split_for_cache = 0
        self.ops_tick_shifted = 0
        self.max_op_tick_shift = 0
        self._sequence = 0
        self._last_batch_base = config.sync_tick
        self._open_base: Optional[int] = None
        self._open_ops: List[BatchOp] = []
        self._open_slots: Set[int] = set()
        self._open_loads: List[Tuple[MacroDefinition, int]] = []
        self._open_expected: List[ExpectedExecution] = []
        # Emitter-side mirror of the router's per-slot generation counters.
        self._slot_epochs: Dict[int, int] = {}

    # -- helpers ----------------------------------------------------------

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    def _duration_ns(self, duration_ticks: int) -> int:
        return duration_ticks * 1_000_000_000 // self.config.tick_hz

    def _load_packet(self, macro: MacroDefinition, slot: int, execute_tick: int) -> Packet:
        return make_load_macro(
            tile_id=self.config.tile_id,
            channel_group=macro.channel_group,
            sequence_id=self._next_sequence(),
            execute_tick=execute_tick,
            macro_id=macro.macro_id,
            targets=macro.targets,
            duration_ns=self._duration_ns(macro.duration_ticks),
            carrier_hz=macro.carrier_hz,
            amplitude=macro.amplitude,
            phase_deg=macro.phase_deg,
            macro_slot=slot,
        )

    # -- public -----------------------------------------------------------

    def emit_sync(self) -> None:
        self.packets.append(
            make_sync(
                tile_id=self.config.tile_id,
                sequence_id=self._next_sequence(),
                execute_tick=self.config.sync_tick,
                tick_hz=self.config.tick_hz,
            )
        )

    def emit(self, ops: Sequence[ScheduledOp]) -> None:
        ordered = sorted(ops, key=lambda op: (op.start_tick, op.op_id))
        if self.config.ops_per_packet == 1:
            self._emit_unbatched(ordered)
        else:
            self._emit_batched(ordered)

    # -- unbatched --------------------------------------------------------

    def _emit_unbatched(self, ops: Sequence[ScheduledOp]) -> None:
        for op in ops:
            macro = op.macro
            slot = self.cache.lookup(macro.macro_id)
            if slot is None:
                slot, _evicted = self.cache.insert(macro.macro_id)
                load_tick = max(self.config.sync_tick + 1, op.start_tick - self.config.preload_margin_ticks)
                if load_tick >= op.start_tick:
                    self.diagnostics.append(
                        Diagnostic(
                            kind="preload_window_too_small",
                            severity="hard",
                            detail=(
                                f"{op.op_id} starts at tick {op.start_tick} but the earliest legal "
                                f"LOAD_MACRO tick is {load_tick}; the macro cannot be resident in time"
                            ),
                            refs=(op.op_id, macro.macro_id),
                        )
                    )
                self.packets.append(self._load_packet(macro, slot, load_tick))

            sequence_id = self._next_sequence()
            if macro.kind == "measure":
                self.packets.append(
                    make_measure(
                        tile_id=self.config.tile_id,
                        channel_group=macro.channel_group,
                        sequence_id=sequence_id,
                        execute_tick=op.start_tick,
                        targets=macro.targets,
                        integration_ns=self._duration_ns(macro.duration_ticks),
                    )
                )
                opcode = Opcode.MEASURE.name
            else:
                self.packets.append(
                    make_run_macro(
                        tile_id=self.config.tile_id,
                        channel_group=macro.channel_group,
                        sequence_id=sequence_id,
                        execute_tick=op.start_tick,
                        macro_id=macro.macro_id,
                    )
                )
                opcode = Opcode.RUN_MACRO.name

            self.expected.append(
                ExpectedExecution(
                    sequence_id=sequence_id,
                    index=None,
                    opcode=opcode,
                    kind=macro.kind,
                    macro_id=macro.macro_id,
                    targets=macro.targets,
                    execute_tick=op.start_tick,
                )
            )

    # -- batched ----------------------------------------------------------

    def _open_batch(self, op: ScheduledOp) -> None:
        margin = self.config.preload_margin_ticks
        base = op.start_tick
        if base - margin <= self._last_batch_base:
            # The loads for this batch must execute AFTER the previous batch has
            # run, or they can overwrite a slot that batch still refers to. When
            # two batches would otherwise share a base tick, this batch moves
            # later - and the shift is reported, not hidden, because it means
            # the emitted timing has departed from the validated schedule.
            base = self._last_batch_base + margin + 1
        shift = base - op.start_tick
        if shift > 0:
            self.ops_tick_shifted += 1
            self.max_op_tick_shift = max(self.max_op_tick_shift, shift)
        self._open_base = base
        self._open_ops = []
        self._open_slots = set()
        self._open_loads = []
        self._open_expected = []

    def _close_batch(self) -> None:
        if self._open_base is None or not self._open_ops:
            self._open_base = None
            return
        base = self._open_base
        load_tick = max(self.config.sync_tick + 1, base - self.config.preload_margin_ticks)
        if self._open_loads and load_tick >= base:
            self.diagnostics.append(
                Diagnostic(
                    kind="preload_window_too_small",
                    severity="hard",
                    detail=f"RUN_BATCH at tick {base} has no legal LOAD_MACRO tick before it",
                    refs=tuple(macro.macro_id for macro, _slot in self._open_loads),
                )
            )
        for macro, slot in self._open_loads:
            self.packets.append(self._load_packet(macro, slot, load_tick))

        sequence_id = self._next_sequence()
        self.packets.append(
            make_run_batch(
                tile_id=self.config.tile_id,
                sequence_id=sequence_id,
                execute_tick=base,
                ops=self._open_ops,
            )
        )
        for pending in self._open_expected:
            self.expected.append(replace(pending, sequence_id=sequence_id))

        self._last_batch_base = base
        self._open_base = None
        self._open_ops = []
        self._open_slots = set()
        self._open_loads = []
        self._open_expected = []

    def _emit_batched(self, ops: Sequence[ScheduledOp]) -> None:
        for op in ops:
            if self._open_base is None:
                self._open_batch(op)
            elif (
                len(self._open_ops) >= self.config.ops_per_packet
                or (op.start_tick - self._open_base) > 0xFFFF
            ):
                self._close_batch()
                self._open_batch(op)

            assert self._open_base is not None  # narrowed by the branches above
            macro = op.macro
            slot = self.cache.lookup(macro.macro_id)
            if slot is None:
                victim = self.cache.victim()
                if victim is not None and self.cache.slot_of[victim] in self._open_slots:
                    # Evicting a slot the OPEN batch already references would
                    # make earlier ops in that batch resolve to the wrong macro.
                    # The router cannot detect this: _execute_batch only checks
                    # that a slot is non-empty.
                    if self.config.split_batches_on_cache_pressure and self._open_ops:
                        self._close_batch()
                        self._open_batch(op)
                        self.batches_split_for_cache += 1
                        victim = self.cache.victim()
                    else:
                        self.diagnostics.append(
                            Diagnostic(
                                kind="cache_hazard",
                                severity="hard",
                                detail=(
                                    f"loading {macro.macro_id} evicts {victim} from slot "
                                    f"{self.cache.slot_of[victim]}, which is already referenced by the "
                                    f"open RUN_BATCH at tick {self._open_base}; those ops will execute "
                                    f"the wrong macro and the router cannot tell"
                                ),
                                refs=(op.op_id, macro.macro_id, victim),
                            )
                        )
                slot, _evicted = self.cache.insert(macro.macro_id)
                self._open_loads.append((macro, slot))
                # Mirror the router's per-slot generation counter. The LOAD_MACRO
                # for this slot is emitted before the batch that references it
                # (see _close_batch), so the router will have advanced to exactly
                # this value by the time the batch executes.
                self._slot_epochs[slot] = next_slot_epoch(
                    self._slot_epochs.get(slot, SLOT_EPOCH_UNCHECKED)
                )

            tick_offset = max(0, op.start_tick - self._open_base)
            kind = BatchOpKind.MEASURE if macro.kind == "measure" else BatchOpKind.RUN_MACRO
            self._open_ops.append(
                BatchOp(
                    kind=kind,
                    channel_group=macro.channel_group,
                    macro_slot=slot,
                    tick_offset=tick_offset,
                    # An op built BEFORE a later reload of this same slot keeps
                    # the older epoch, so the router blocks it instead of firing
                    # whatever macro happens to be resident. That is the whole
                    # point: the compiler no longer has to be correct for the
                    # execution to be safe.
                    slot_epoch=self._slot_epochs.get(slot, SLOT_EPOCH_UNCHECKED),
                )
            )
            self._open_slots.add(slot)
            self._open_expected.append(
                ExpectedExecution(
                    sequence_id=-1,  # filled in at close, when the batch gets its id
                    index=len(self._open_ops) - 1,
                    opcode=Opcode.RUN_BATCH.name,
                    kind=macro.kind,
                    macro_id=macro.macro_id,
                    targets=macro.targets,
                    execute_tick=self._open_base + tick_offset,
                )
            )
        self._close_batch()


# ---------------------------------------------------------------------------
# Stage 5: the compiler itself
# ---------------------------------------------------------------------------


def _packet_bytes(packet: Packet, auth_key: bytes) -> Tuple[int, int]:
    """(as-emitted bytes, counterfactual authenticated bytes) for one packet."""

    raw = len(packet.encode())
    authed = len(replace(packet, flags=packet.flags | Flags.AUTH).encode(auth_key=auth_key))
    return raw, authed


def compile_circuit(
    gates: Sequence[Gate],
    calibration: Mapping[str, QubitCalibration],
    config: CompilerConfig,
    gate_calibration: Optional[Mapping[str, GateCalibration]] = None,
    crosstalk: Optional[Dict[Tuple[str, str], float]] = None,
) -> CompiledProgram:
    """Compile a gate list into a deterministic OPQCP packet schedule."""

    gate_cal = dict(gate_calibration or DEFAULT_GATE_CALIBRATION)
    model = WaveformRouterModel(config.resources, crosstalk=crosstalk or {})

    pending = [
        _PendingOp(op_id=f"op{index:05d}", gate_index=index, macro=_build_macro(g, calibration, gate_cal))
        for index, g in enumerate(gates)
    ]

    layers = _pack_layers(pending, model)
    scheduled = _assign_ticks(layers, config)

    emitter = _Emitter(config)
    emitter.emit_sync()
    emitter.emit(scheduled)

    operations = [op.to_macro_operation() for op in scheduled]
    validation = model.validate(operations)
    diagnostics: List[Diagnostic] = list(emitter.diagnostics)

    for conflict in validation.conflicts:
        diagnostics.append(
            Diagnostic(
                kind=f"router_{conflict.kind}",
                severity=conflict.severity,
                detail=conflict.detail,
                refs=conflict.op_ids,
            )
        )

    # Timing risk: a packet that cannot physically arrive before its own
    # execute_tick is rejected by the router (protocol.validate_arrival), so the
    # compiler checks the send plan it is handing to the warm controller.
    late_packets: List[Dict[str, Any]] = []
    for index, packet in enumerate(emitter.packets):
        send_tick = config.send_start_tick + index * config.send_spacing_ticks
        arrival = send_tick + config.link_latency_ticks
        if arrival > packet.execute_tick:
            late_packets.append(
                {
                    "sequence_id": packet.sequence_id,
                    "opcode": packet.opcode.name,
                    "execute_tick": packet.execute_tick,
                    "arrival_tick": arrival,
                    "late_by_ticks": arrival - packet.execute_tick,
                }
            )
    if late_packets:
        diagnostics.append(
            Diagnostic(
                kind="late_packet",
                severity="hard",
                detail=(
                    f"{len(late_packets)} of {len(emitter.packets)} packets arrive after their execute_tick "
                    f"at send_spacing={config.send_spacing_ticks} ticks, latency={config.link_latency_ticks} ticks; "
                    f"worst case is {max(p['late_by_ticks'] for p in late_packets)} ticks late"
                ),
                refs=tuple(str(p["sequence_id"]) for p in late_packets[:8]),
            )
        )

    makespan = int(validation.metrics.get("makespan_ticks", 0))
    if config.max_makespan_ticks is not None and makespan > config.max_makespan_ticks:
        diagnostics.append(
            Diagnostic(
                kind="makespan_over_deadline",
                severity="hard",
                detail=f"makespan {makespan} ticks exceeds max_makespan_ticks {config.max_makespan_ticks}",
            )
        )

    packets_by_opcode: Dict[str, int] = {}
    bytes_by_opcode: Dict[str, int] = {}
    total_bytes = 0
    total_bytes_authed = 0
    for packet in emitter.packets:
        raw, authed = _packet_bytes(packet, config.auth_key)
        total_bytes += raw
        total_bytes_authed += authed
        name = packet.opcode.name
        packets_by_opcode[name] = packets_by_opcode.get(name, 0) + 1
        bytes_by_opcode[name] = bytes_by_opcode.get(name, 0) + raw

    execution_opcodes = (Opcode.RUN_MACRO.name, Opcode.MEASURE.name, Opcode.RUN_BATCH.name)
    execution_packets = sum(packets_by_opcode.get(name, 0) for name in execution_opcodes)
    execution_bytes = sum(bytes_by_opcode.get(name, 0) for name in execution_opcodes)

    diagnostics_by_kind: Dict[str, int] = {}
    for diag in diagnostics:
        diagnostics_by_kind[diag.kind] = diagnostics_by_kind.get(diag.kind, 0) + 1

    metrics: Dict[str, Any] = {
        "gate_count": len(gates),
        "operation_count": len(scheduled),
        "layer_count": len(layers),
        "makespan_ticks": makespan,
        "program_start_tick": config.program_start_tick,
        "program_end_tick": max((op.end_tick for op in scheduled), default=config.program_start_tick),
        "ops_per_packet": config.ops_per_packet,
        "total_packets": len(emitter.packets),
        "total_wire_bytes": total_bytes,
        "total_wire_bytes_authenticated": total_bytes_authed,
        "packets_by_opcode": packets_by_opcode,
        "bytes_by_opcode": bytes_by_opcode,
        "execution_packets": execution_packets,
        "execution_wire_bytes": execution_bytes,
        "bytes_per_operation": (total_bytes / len(scheduled)) if scheduled else 0.0,
        "execution_bytes_per_operation": (execution_bytes / len(scheduled)) if scheduled else 0.0,
        "macro_cache": emitter.cache.stats(),
        "schedule_valid": validation.valid,
        "hard_conflicts": validation.metrics.get("hard_conflicts", 0),
        "soft_conflicts": validation.metrics.get("soft_conflicts", 0),
        "advisory_conflicts": validation.metrics.get("advisory_conflicts", 0),
        "max_parallel_drive_ops": validation.metrics.get("max_parallel_drive_ops", 0),
        "max_parallel_measure_ops": validation.metrics.get("max_parallel_measure_ops", 0),
        "late_packets": len(late_packets),
        "late_packet_detail": late_packets[:8],
        "batches_split_for_cache": emitter.batches_split_for_cache,
        "ops_tick_shifted": emitter.ops_tick_shifted,
        "max_op_tick_shift_ticks": emitter.max_op_tick_shift,
        "diagnostics_by_kind": diagnostics_by_kind,
    }

    return CompiledProgram(
        packets=tuple(emitter.packets),
        operations=tuple(scheduled),
        expected_executions=tuple(emitter.expected),
        validation=validation,
        diagnostics=tuple(diagnostics),
        metrics=metrics,
    )


# ---------------------------------------------------------------------------
# Stage 6: run it on the real simulator and check intent against reality
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SimulationOutcome:
    """Result of running a compiled program through the Phase 2 simulator."""

    router_metrics: Dict[str, Any]
    verification: Dict[str, Any]
    trace_rows: int

    @property
    def matches_intent(self) -> bool:
        return (
            not self.verification["mismatches"]
            and not self.verification["missing"]
            and self.verification["matched"] == self.verification["expected"]
        )


def verify_execution(program: CompiledProgram, trace: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Compare what the compiler INTENDED against what the router actually did.

    "N packets executed" is not evidence that the right pulses ran. This walks
    the simulator's own trace rows and checks the macro id per operation.
    """

    actual_batch: Dict[Tuple[int, int], Dict[str, Any]] = {}
    actual_single: Dict[int, Dict[str, Any]] = {}
    blocked_ops = 0
    for row in trace:
        kind = row.get("kind")
        if kind == "batch_op_execution":
            actual_batch[(int(row["sequence_id"]), int(row["index"]))] = row
        elif kind == "packet_execution":
            actual_single[int(row["sequence_id"])] = row
            detail = row.get("detail") or {}
            blocked_ops += len(detail.get("ops_blocked") or [])

    mismatches: List[Dict[str, Any]] = []
    missing: List[Dict[str, Any]] = []
    matched = 0

    for expected in program.expected_executions:
        if expected.index is None:
            row = actual_single.get(expected.sequence_id)
            if row is None or row.get("status") != "executed":
                missing.append({"sequence_id": expected.sequence_id, "macro_id": expected.macro_id})
                continue
            detail = row.get("detail") or {}
            if expected.opcode == Opcode.MEASURE.name:
                actual_targets = tuple(detail.get("targets") or ())
                if actual_targets != expected.targets:
                    mismatches.append(
                        {
                            "sequence_id": expected.sequence_id,
                            "expected_targets": list(expected.targets),
                            "actual_targets": list(actual_targets),
                        }
                    )
                    continue
            else:
                if detail.get("macro_id") != expected.macro_id:
                    mismatches.append(
                        {
                            "sequence_id": expected.sequence_id,
                            "expected_macro_id": expected.macro_id,
                            "actual_macro_id": detail.get("macro_id"),
                        }
                    )
                    continue
            matched += 1
            continue

        row = actual_batch.get((expected.sequence_id, expected.index))
        if row is None:
            missing.append(
                {
                    "sequence_id": expected.sequence_id,
                    "index": expected.index,
                    "macro_id": expected.macro_id,
                }
            )
            continue
        if row.get("macro_id") != expected.macro_id:
            mismatches.append(
                {
                    "sequence_id": expected.sequence_id,
                    "index": expected.index,
                    "expected_macro_id": expected.macro_id,
                    "actual_macro_id": row.get("macro_id"),
                }
            )
            continue
        matched += 1

    return {
        "expected": len(program.expected_executions),
        "matched": matched,
        "mismatches": mismatches,
        "missing": missing,
        "router_blocked_ops": blocked_ops,
    }


def run_on_simulator(program: CompiledProgram, config: CompilerConfig, seed: int = 1) -> SimulationOutcome:
    """Push the compiled packets through warm -> optical link -> 4 K router."""

    sim = EventSimulator(seed=seed)
    warm = sim.add(WarmController())
    link = sim.add(OpticalLink(latency_ticks=config.link_latency_ticks, receiver_name="router4k"))
    router = sim.add(CryoRouter4K())
    warm.schedule_packets(
        program.packets,
        send_start_tick=config.send_start_tick,
        spacing_ticks=config.send_spacing_ticks,
        link_name="optical_link",
    )
    sim.run()

    metrics = summarize_metrics(router, warm, link)  # type: ignore[arg-type]
    metrics.pop("latency_samples_ticks", None)
    return SimulationOutcome(
        router_metrics=metrics,
        verification=verify_execution(program, sim.trace),
        trace_rows=len(sim.trace),
    )


# ---------------------------------------------------------------------------
# Batched vs unbatched comparison
# ---------------------------------------------------------------------------


def compare_emission(
    gates: Sequence[Gate],
    calibration: Mapping[str, QubitCalibration],
    config: CompilerConfig,
    ops_per_packet_values: Sequence[int] = (1, 4, 16, 32),
    crosstalk: Optional[Dict[Tuple[str, str], float]] = None,
) -> Dict[str, Any]:
    """Compile the SAME circuit at several batch sizes and measure the ratio.

    The compression ratio is reported two ways on purpose. ``total`` includes
    ``LOAD_MACRO`` traffic, which batching does not shrink, so it is the number
    a real link sees. ``execution`` isolates the packets the batch format
    actually replaces, which is the number the format change is responsible for.
    Quoting only the second one would overstate the win.
    """

    rows: List[Dict[str, Any]] = []
    baseline_total: Optional[int] = None
    baseline_exec: Optional[int] = None
    for ops_per_packet in ops_per_packet_values:
        program = compile_circuit(
            gates,
            calibration,
            replace(config, ops_per_packet=ops_per_packet),
            crosstalk=crosstalk,
        )
        metrics = program.metrics
        if baseline_total is None:
            baseline_total = metrics["total_wire_bytes"]
            baseline_exec = metrics["execution_wire_bytes"]
        rows.append(
            {
                "ops_per_packet": ops_per_packet,
                "total_packets": metrics["total_packets"],
                "execution_packets": metrics["execution_packets"],
                "total_wire_bytes": metrics["total_wire_bytes"],
                "execution_wire_bytes": metrics["execution_wire_bytes"],
                "bytes_per_operation": round(metrics["bytes_per_operation"], 4),
                "compression_vs_unbatched_total": round(baseline_total / metrics["total_wire_bytes"], 4),
                "compression_vs_unbatched_execution": round(
                    (baseline_exec or 1) / metrics["execution_wire_bytes"], 4
                ),
                "cache_hit_rate": round(metrics["macro_cache"]["hit_rate"], 4),
                "batches_split_for_cache": metrics["batches_split_for_cache"],
                "feasible": program.feasible,
            }
        )
    return {"rows": rows}


# ---------------------------------------------------------------------------
# Example circuits
# ---------------------------------------------------------------------------


def small_demo_circuit() -> Tuple[Gate, ...]:
    """A 4-qubit circuit small enough to reason about by hand.

    Layer structure is deliberately non-trivial: the two CZs share Q1, so they
    cannot be simultaneous no matter how many waveform generators exist.
    """

    return (
        gate("X90", "Q0"),
        gate("X90", "Q1"),
        gate("Y90", "Q2"),
        gate("CZ", "Q0", "Q1"),
        gate("CZ", "Q1", "Q2"),
        gate("X90", "Q3"),
        gate("MEASURE", "Q0"),
        gate("MEASURE", "Q1"),
        gate("MEASURE", "Q2"),
        gate("MEASURE", "Q3"),
    )


def ghz_circuit(qubit_count: int = 16) -> Tuple[Gate, ...]:
    """GHZ-state preparation as a CNOT chain, then measure every qubit.

    ``X90`` stands in for the Hadamard: this compiler does not do gate synthesis,
    and inventing an ``H`` macro with no calibration entry would be a fabricated
    pulse. The scheduling structure - one long dependency chain - is what the
    circuit is here to exercise, and it is unaffected.
    """

    if qubit_count < 2:
        raise CompilerError("GHZ needs at least 2 qubits")
    gates: List[Gate] = [gate("X90", "Q0")]
    for i in range(qubit_count - 1):
        gates.append(gate("CNOT", f"Q{i}", f"Q{i+1}"))
    gates.extend(gate("MEASURE", f"Q{i}") for i in range(qubit_count))
    return tuple(gates)


def syndrome_round_circuit(rounds: int = 4) -> Tuple[Gate, ...]:
    """Repeated weight-2 syndrome extraction on a 9-data / 4-ancilla patch.

    This is syndrome-extraction STYLE, not a surface code: the stabilizers are
    weight 2, not weight 4, and there is no decoder. What it reproduces
    faithfully is the property the macro cache exists for - a small set of
    distinct pulses replayed every round - and the shared-data-qubit
    dependencies that stop all four ancillas from running in lockstep.
    """

    if rounds < 1:
        raise CompilerError("rounds must be at least 1")
    ancillas = {
        "Q9": ("Q0", "Q1"),
        "Q10": ("Q1", "Q2"),
        "Q11": ("Q3", "Q4"),
        "Q12": ("Q4", "Q5"),
    }
    gates: List[Gate] = []
    for _ in range(rounds):
        for ancilla, (data_a, data_b) in ancillas.items():
            gates.append(gate("X90", ancilla))
            gates.append(gate("CZ", ancilla, data_a))
            gates.append(gate("CZ", ancilla, data_b))
            gates.append(gate("X90", ancilla))
            gates.append(gate("MEASURE", ancilla))
    return tuple(gates)


def default_compiler_config(
    waveform_generators: int = 6,
    drive_lines: int = 3,
    readout_lanes: int = 2,
    **overrides: Any,
) -> CompilerConfig:
    """A config that a 16-qubit circuit can actually be scheduled against."""

    return replace(
        CompilerConfig(
            resources=RouterResourceConfig(
                waveform_generators=waveform_generators,
                drive_lines=drive_lines,
                readout_lanes=readout_lanes,
            )
        ),
        **overrides,
    )


# ---------------------------------------------------------------------------
# Artifacts
# ---------------------------------------------------------------------------


def _compile_and_run(
    name: str,
    gates: Sequence[Gate],
    calibration: Mapping[str, QubitCalibration],
    config: CompilerConfig,
    crosstalk: Dict[Tuple[str, str], float],
) -> Dict[str, Any]:
    program = compile_circuit(gates, calibration, config, crosstalk=crosstalk)
    outcome = run_on_simulator(program, config)
    return {
        "name": name,
        "compile": program.to_dict(),
        "simulate": {
            "router_metrics": outcome.router_metrics,
            "verification": outcome.verification,
            "trace_rows": outcome.trace_rows,
            "matches_intent": outcome.matches_intent,
        },
    }


def write_compiler_artifacts(run_dir: Path) -> Dict[str, Any]:
    """Compile, simulate and report three circuits plus the batching sweep."""

    run_dir.mkdir(parents=True, exist_ok=True)

    calibration = linear_chip_calibration(16, drive_lines=3, readout_lanes=2)
    crosstalk = default_crosstalk_matrix(16)
    config = default_compiler_config()

    circuits: List[Dict[str, Any]] = [
        _compile_and_run("small_demo_4q", small_demo_circuit(), calibration, config, crosstalk),
        _compile_and_run("ghz_16q", ghz_circuit(16), calibration, config, crosstalk),
        _compile_and_run("syndrome_4_rounds", syndrome_round_circuit(4), calibration, config, crosstalk),
    ]

    batching = compare_emission(ghz_circuit(16), calibration, config, crosstalk=crosstalk)

    # Cache pressure, measured both ways on the same circuit. The guarded run is
    # what ships; the unguarded run is the evidence that the guard is load
    # bearing rather than defensive decoration.
    tight = replace(config, macro_cache_size=2, ops_per_packet=8)
    guarded_program = compile_circuit(syndrome_round_circuit(2), calibration, tight, crosstalk=crosstalk)
    guarded_outcome = run_on_simulator(guarded_program, tight)
    unguarded_config = replace(tight, split_batches_on_cache_pressure=False)
    unguarded_program = compile_circuit(
        syndrome_round_circuit(2), calibration, unguarded_config, crosstalk=crosstalk
    )
    unguarded_outcome = run_on_simulator(unguarded_program, unguarded_config)

    cache_study = {
        "circuit": "syndrome_2_rounds",
        "macro_cache_size": tight.macro_cache_size,
        "ops_per_packet": tight.ops_per_packet,
        "guarded": {
            "cache_hazards": guarded_program.metrics["diagnostics_by_kind"].get("cache_hazard", 0),
            "batches_split_for_cache": guarded_program.metrics["batches_split_for_cache"],
            "cache_hit_rate": guarded_program.metrics["macro_cache"]["hit_rate"],
            "reloads": guarded_program.metrics["macro_cache"]["reloads"],
            "execution_packets": guarded_program.metrics["execution_packets"],
            "verification": guarded_outcome.verification,
            "matches_intent": guarded_outcome.matches_intent,
        },
        "unguarded": {
            "cache_hazards": unguarded_program.metrics["diagnostics_by_kind"].get("cache_hazard", 0),
            "batches_split_for_cache": unguarded_program.metrics["batches_split_for_cache"],
            "cache_hit_rate": unguarded_program.metrics["macro_cache"]["hit_rate"],
            "reloads": unguarded_program.metrics["macro_cache"]["reloads"],
            "execution_packets": unguarded_program.metrics["execution_packets"],
            "verification": unguarded_outcome.verification,
            "matches_intent": unguarded_outcome.matches_intent,
        },
    }

    result = {
        "circuits": circuits,
        "batching_sweep": batching["rows"],
        "cache_pressure_study": cache_study,
        "claim_boundary": (
            "Deterministic compiler and packet emitter. Packet sizes are measured from this "
            "repository's encoder; gate durations, amplitudes and the frequency plan are stated "
            "assumptions, not calibration results. The simulator verifies packet handling, not "
            "quantum state evolution."
        ),
    }

    (run_dir / "metrics.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, default=str), encoding="utf-8", newline="\n"
    )
    (run_dir / "summary.md").write_text(_render_summary(result), encoding="utf-8", newline="\n")
    return result


def _render_summary(result: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# Phase 6 Compiler and Orchestrator",
        "",
        "Gate list -> layered schedule -> finite macro cache -> OPQCP packets -> real",
        "`EventSimulator` run -> intent-vs-execution check. Every number below is computed",
        "by the run that wrote this file.",
        "",
        "## Circuits",
        "",
        "| Circuit | Gates | Ops | Layers | Makespan (ticks) | Packets | Wire bytes | Cache hit rate | Valid | Executed as intended |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for circuit in result["circuits"]:
        metrics = circuit["compile"]["metrics"]
        sim = circuit["simulate"]
        lines.append(
            "| `{name}` | {gates} | {ops} | {layers} | {makespan} | {packets} | {wire} | {hit:.4f} | {valid} | {intent} |".format(
                name=circuit["name"],
                gates=metrics["gate_count"],
                ops=metrics["operation_count"],
                layers=metrics["layer_count"],
                makespan=metrics["makespan_ticks"],
                packets=metrics["total_packets"],
                wire=metrics["total_wire_bytes"],
                hit=metrics["macro_cache"]["hit_rate"],
                valid=metrics["schedule_valid"],
                intent=sim["matches_intent"],
            )
        )

    opcodes = sorted(
        {
            opcode
            for circuit in result["circuits"]
            for opcode in circuit["compile"]["metrics"]["packets_by_opcode"]
        }
    )
    lines.extend(
        [
            "",
            "### Packets by opcode",
            "",
            "| Circuit | " + " | ".join(opcodes) + " |",
            "|---|" + "---:|" * len(opcodes),
        ]
    )
    for circuit in result["circuits"]:
        counts = circuit["compile"]["metrics"]["packets_by_opcode"]
        lines.append(
            f"| `{circuit['name']}` | " + " | ".join(str(counts.get(op, 0)) for op in opcodes) + " |"
        )

    lines.extend(
        [
            "",
            "## Batched vs unbatched emission of the SAME circuit (`ghz_16q`)",
            "",
            "`total` includes LOAD_MACRO traffic, which batching does not shrink. `execution`",
            "isolates the packets RUN_BATCH actually replaces.",
            "",
            "| ops/packet | packets | exec packets | total bytes | exec bytes | bytes/op | total ratio | exec ratio |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in result["batching_sweep"]:
        lines.append(
            "| {ops} | {packets} | {exec_packets} | {total} | {exec_bytes} | {bpo} | {tr}x | {er}x |".format(
                ops=row["ops_per_packet"],
                packets=row["total_packets"],
                exec_packets=row["execution_packets"],
                total=row["total_wire_bytes"],
                exec_bytes=row["execution_wire_bytes"],
                bpo=row["bytes_per_operation"],
                tr=row["compression_vs_unbatched_total"],
                er=row["compression_vs_unbatched_execution"],
            )
        )

    study = result["cache_pressure_study"]
    lines.extend(
        [
            "",
            "## Cache-pressure study: a slot reference the router cannot validate",
            "",
            f"Circuit `{study['circuit']}` compiled with `macro_cache_size="
            f"{study['macro_cache_size']}` and `ops_per_packet={study['ops_per_packet']}`.",
            "",
            "| | cache hazards | batches split | reloads | hit rate | exec packets | mismatched ops | executed as intended |",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for label in ("guarded", "unguarded"):
        block = study[label]
        lines.append(
            "| {label} | {hazards} | {split} | {reloads} | {hit:.4f} | {packets} | {mismatch} | {intent} |".format(
                label=label,
                hazards=block["cache_hazards"],
                split=block["batches_split_for_cache"],
                reloads=block["reloads"],
                hit=block["cache_hit_rate"],
                packets=block["execution_packets"],
                mismatch=len(block["verification"]["mismatches"]),
                intent=block["matches_intent"],
            )
        )

    lines.extend(
        [
            "",
            "A `RUN_BATCH` op names a macro cache SLOT. `CryoRouter4K._execute_batch` checks only",
            "that the slot is non-empty, so a compiler that evicts a slot its own open batch still",
            "references executes the wrong pulse with `packets_executed` and `batch_ops_blocked`",
            "both reporting success. The unguarded row above is that failure, measured end to end.",
            "",
            "## Claim boundary",
            "",
            result["claim_boundary"],
        ]
    )
    return "\n".join(lines) + "\n"
