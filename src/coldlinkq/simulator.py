# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 2 deterministic event simulator for ColdLink-Q.

The simulator is intentionally small and dependency-free. It models the first
software-verifiable path:

WarmController -> OpticalLink -> CryoRouter4K

Later phases can attach waveform, thermal, qubit, and readout models to the
same event bus.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import heapq
import json
import random
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .protocol import (
    AuthError,
    BatchError,
    BatchOpKind,
    CrcError,
    HeaderError,
    LatePacketError,
    Opcode,
    Packet,
    ReplayError,
    ReplayWindow,
    SLOT_EPOCH_UNCHECKED,
    decode_batch_payload,
    decode_frame,
    make_load_macro,
    make_measure,
    make_run_macro,
    make_set_param,
    make_sync,
    next_slot_epoch,
    validate_arrival,
)


@dataclass(order=True)
class Event:
    """One deterministic simulator event."""

    tick: int
    priority: int
    event_id: int = field(compare=True)
    source: str = field(compare=False)
    target: str = field(compare=False)
    event_type: str = field(compare=False)
    payload: Dict[str, Any] = field(compare=False, default_factory=dict)


class EventSimulator:
    """Small discrete-event simulation kernel."""

    def __init__(self, seed: int = 1) -> None:
        self.seed = seed
        self.random = random.Random(seed)
        self.now = 0
        self._counter = 0
        self._queue: List[Event] = []
        self.components: Dict[str, Component] = {}
        self.trace: List[Dict[str, Any]] = []

    def add(self, component: "Component") -> "Component":
        component.sim = self
        self.components[component.name] = component
        return component

    def emit(
        self,
        tick: int,
        source: str,
        target: str,
        event_type: str,
        payload: Optional[Dict[str, Any]] = None,
        priority: int = 100,
    ) -> None:
        if tick < self.now:
            raise ValueError(f"cannot schedule event in the past: tick={tick}, now={self.now}")
        self._counter += 1
        event = Event(
            tick=tick,
            priority=priority,
            event_id=self._counter,
            source=source,
            target=target,
            event_type=event_type,
            payload=payload or {},
        )
        heapq.heappush(self._queue, event)

    def record(self, kind: str, **fields: Any) -> None:
        row = {"tick": self.now, "kind": kind, **fields}
        self.trace.append(row)

    def run(self, until_tick: Optional[int] = None) -> None:
        while self._queue:
            event = heapq.heappop(self._queue)
            if until_tick is not None and event.tick > until_tick:
                heapq.heappush(self._queue, event)
                break
            self.now = event.tick
            self.record(
                "event",
                source=event.source,
                target=event.target,
                event_type=event.event_type,
                payload=_compact_payload(event.payload),
            )
            component = self.components.get(event.target)
            if component is None:
                self.record("dropped", reason="unknown_target", target=event.target)
                continue
            component.handle(event)


class Component:
    """Base simulator component."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.sim: EventSimulator

    def handle(self, event: Event) -> None:  # pragma: no cover - interface method
        raise NotImplementedError


class WarmController(Component):
    """Room-temperature controller that sends encoded packets."""

    def __init__(self, name: str = "warm") -> None:
        super().__init__(name)
        self.sent = 0

    def schedule_packets(self, packets: Iterable[Packet], send_start_tick: int, spacing_ticks: int, link_name: str) -> None:
        for offset, packet in enumerate(packets):
            self.sim.emit(
                tick=send_start_tick + offset * spacing_ticks,
                source=self.name,
                target=self.name,
                event_type="send_packet",
                payload={"frame": packet.encode().hex(), "sequence_id": packet.sequence_id, "link": link_name},
            )

    def handle(self, event: Event) -> None:
        if event.event_type != "send_packet":
            self.sim.record("warning", component=self.name, reason="unknown_event", event_type=event.event_type)
            return
        self.sent += 1
        self.sim.record("packet_sent", sequence_id=event.payload["sequence_id"], link=event.payload["link"])
        self.sim.emit(
            tick=self.sim.now,
            source=self.name,
            target=event.payload["link"],
            event_type="tx_frame",
            payload={"frame": event.payload["frame"], "sent_tick": self.sim.now},
        )


class OpticalLink(Component):
    """Deterministic optical link model with configurable latency/jitter/drop."""

    def __init__(
        self,
        name: str = "optical_link",
        receiver_name: str = "router4k",
        latency_ticks: int = 50,
        jitter_ticks: int = 0,
        drop_probability: float = 0.0,
    ) -> None:
        super().__init__(name)
        self.receiver_name = receiver_name
        self.latency_ticks = latency_ticks
        self.jitter_ticks = jitter_ticks
        self.drop_probability = drop_probability
        self.transmitted = 0
        self.dropped = 0

    def handle(self, event: Event) -> None:
        if event.event_type != "tx_frame":
            self.sim.record("warning", component=self.name, reason="unknown_event", event_type=event.event_type)
            return
        self.transmitted += 1
        if self.sim.random.random() < self.drop_probability:
            self.dropped += 1
            self.sim.record("packet_dropped", component=self.name, reason="drop_probability")
            return
        jitter = self.sim.random.randint(-self.jitter_ticks, self.jitter_ticks) if self.jitter_ticks else 0
        deliver_tick = max(self.sim.now, self.sim.now + self.latency_ticks + jitter)
        self.sim.record("link_tx", latency_ticks=deliver_tick - self.sim.now, receiver=self.receiver_name)
        self.sim.emit(
            tick=deliver_tick,
            source=self.name,
            target=self.receiver_name,
            event_type="rx_frame",
            payload={"frame": event.payload["frame"], "sent_tick": event.payload["sent_tick"]},
        )


class CryoRouter4K(Component):
    """Minimal 4 K router model for Phase 2.

    It validates packet integrity/timing, performs simple safety checks, stores
    macros, and executes scheduled commands.
    """

    def __init__(
        self,
        name: str = "router4k",
        max_amplitude: float = 1.0,
        max_queue_depth: int = 0,
    ) -> None:
        """*max_queue_depth* bounds packets accepted but not yet executed.

        ``0`` means unbounded, which is the historical behaviour and remains the
        default: every existing run is byte-identical with this parameter added.
        A finite depth models a real 4 K router with finite ingress buffering -
        doc 08 lists "router queue overflow" as a fault-injection axis and
        nothing here modelled it.

        Overflow is a REJECTION, not a silent drop, and it is counted
        separately from every other rejection reason. A queue that overflows and
        reports the same counter as a CRC error would make the two
        indistinguishable in a sweep, which defeats the point of sweeping.
        """

        super().__init__(name)
        self.max_amplitude = max_amplitude
        self.max_queue_depth = max(0, int(max_queue_depth))
        self.in_flight = 0
        self.peak_queue_depth = 0
        self.replay_window = ReplayWindow()
        self.macros: Dict[str, Dict[str, Any]] = {}
        self.metrics: Dict[str, Any] = {
            "packets_received": 0,
            "packets_accepted": 0,
            "packets_rejected": 0,
            "packets_executed": 0,
            "missed_deadlines": 0,
            "crc_errors": 0,
            "auth_errors": 0,
            "replay_errors": 0,
            "safety_rejections": 0,
            "batch_ops_executed": 0,
            "batch_ops_blocked": 0,
            "batch_ops_stale_slot": 0,
            "batch_ops_epoch_unchecked": 0,
            "queue_overflows": 0,
            "latency_samples_ticks": [],
        }
        self.macro_slots: Dict[int, str] = {}
        self.slot_epochs: Dict[int, int] = {}

    def handle(self, event: Event) -> None:
        if event.event_type == "rx_frame":
            self._handle_rx_frame(event)
            return
        if event.event_type == "execute_packet":
            self._execute_packet(event)
            return
        self.sim.record("warning", component=self.name, reason="unknown_event", event_type=event.event_type)

    def _reject(self, reason: str, sequence_id: Optional[int] = None) -> None:
        self.metrics["packets_rejected"] += 1
        self.sim.record("packet_rejected", component=self.name, reason=reason, sequence_id=sequence_id)

    def _handle_rx_frame(self, event: Event) -> None:
        self.metrics["packets_received"] += 1
        frame = bytes.fromhex(event.payload["frame"])
        try:
            decoded = decode_frame(frame)
            packet = decoded.packet
            validate_arrival(packet, arrival_tick=self.sim.now)
            self.replay_window.accept(packet)
            self._safety_check(packet)
        except CrcError:
            self.metrics["crc_errors"] += 1
            self._reject("crc_error")
            return
        except AuthError:
            self.metrics["auth_errors"] += 1
            self._reject("auth_error")
            return
        except ReplayError:
            self.metrics["replay_errors"] += 1
            self._reject("replay_error")
            return
        except LatePacketError:
            self.metrics["missed_deadlines"] += 1
            self._reject("late_packet")
            return
        except (HeaderError, ValueError, TypeError) as exc:
            self._reject(type(exc).__name__)
            return

        if self.max_queue_depth and self.in_flight >= self.max_queue_depth:
            self.metrics["queue_overflows"] += 1
            self._reject("queue_overflow", sequence_id=packet.sequence_id)
            return

        latency = self.sim.now - int(event.payload["sent_tick"])
        self.metrics["latency_samples_ticks"].append(latency)
        self.metrics["packets_accepted"] += 1
        self.in_flight += 1
        self.peak_queue_depth = max(self.peak_queue_depth, self.in_flight)
        self.sim.record(
            "packet_accepted",
            component=self.name,
            opcode=packet.opcode.name,
            sequence_id=packet.sequence_id,
            execute_tick=packet.execute_tick,
            latency_ticks=latency,
        )
        self.sim.emit(
            tick=packet.execute_tick,
            source=self.name,
            target=self.name,
            event_type="execute_packet",
            payload={"frame": event.payload["frame"]},
            priority=10,
        )

    def _safety_check(self, packet: Packet) -> None:
        if packet.opcode == Opcode.RUN_BATCH:
            # Binary payload - no JSON to inspect. Structural validation happens
            # at execution, where an undecodable batch blocks the whole packet.
            return
        payload = packet.payload_json
        if packet.opcode == Opcode.LOAD_MACRO:
            amplitude = float(payload.get("amplitude", 0.0))
            carrier_hz = int(payload.get("carrier_hz", 0))
            if amplitude < 0 or amplitude > self.max_amplitude:
                self.metrics["safety_rejections"] += 1
                raise ValueError("amplitude_out_of_range")
            if carrier_hz <= 0:
                self.metrics["safety_rejections"] += 1
                raise ValueError("carrier_hz_invalid")
        if packet.opcode == Opcode.SET_PARAM:
            if payload.get("parameter") == "amplitude" and float(payload.get("value", 0.0)) > self.max_amplitude:
                self.metrics["safety_rejections"] += 1
                raise ValueError("set_param_amplitude_out_of_range")

    def _execute_packet(self, event: Event) -> None:
        packet = decode_frame(bytes.fromhex(event.payload["frame"])).packet
        # Leaves the ingress queue whatever the outcome of executing it.
        self.in_flight = max(0, self.in_flight - 1)

        if packet.opcode == Opcode.RUN_BATCH:
            # Must precede payload_json: the batch payload is binary, not JSON.
            self._execute_batch(packet)
            return

        payload = packet.payload_json
        status = "executed"
        detail: Dict[str, Any] = {}

        if packet.opcode == Opcode.LOAD_MACRO:
            macro_id = str(payload["macro_id"])
            self.macros[macro_id] = payload
            slot = payload.get("macro_slot")
            if slot is not None:
                slot = int(slot)
                self.macro_slots[slot] = macro_id
                # Bump the generation counter so any batch op still carrying the
                # previous epoch for this slot is refused rather than executed
                # against a macro it was never compiled for.
                self.slot_epochs[slot] = next_slot_epoch(self.slot_epochs.get(slot, 0))
            detail = {"macro_id": macro_id, "macro_slot": slot, "slot_epoch": self.slot_epochs.get(slot)}
        elif packet.opcode == Opcode.RUN_MACRO:
            macro_id = str(payload["macro_id"])
            if macro_id not in self.macros:
                status = "blocked"
                detail = {"reason": "macro_not_loaded", "macro_id": macro_id}
            else:
                detail = {"macro_id": macro_id, "targets": self.macros[macro_id].get("targets", [])}
        elif packet.opcode == Opcode.MEASURE:
            detail = {"targets": payload.get("targets", []), "integration_ns": payload.get("integration_ns")}
        elif packet.opcode == Opcode.SET_PARAM:
            detail = {"target": payload.get("target"), "parameter": payload.get("parameter"), "value": payload.get("value")}
        elif packet.opcode == Opcode.SYNC:
            detail = {"tick_hz": payload.get("tick_hz"), "epoch": payload.get("epoch")}
        elif packet.opcode == Opcode.CANCEL:
            detail = {"reason": payload.get("reason")}

        if status == "executed":
            self.metrics["packets_executed"] += 1
        else:
            self.metrics["packets_rejected"] += 1
        self.sim.record(
            "packet_execution",
            component=self.name,
            status=status,
            opcode=packet.opcode.name,
            sequence_id=packet.sequence_id,
            detail=detail,
        )


    def _execute_batch(self, packet: Packet) -> None:
        """Expand a RUN_BATCH packet into its individual operations.

        Per-operation failures are counted and reported, but they do not fail the
        whole batch: an unloaded macro slot in one operation is not a reason to
        drop the other 15. A malformed payload IS a whole-packet failure, since
        nothing in it can be trusted.
        """

        try:
            ops = decode_batch_payload(packet.payload)
        except BatchError as exc:
            self.metrics["packets_rejected"] += 1
            self.sim.record(
                "packet_execution",
                component=self.name,
                status="blocked",
                opcode=packet.opcode.name,
                sequence_id=packet.sequence_id,
                detail={"reason": "batch_decode_failed", "error": str(exc)},
            )
            return

        executed = 0
        stale = 0
        unchecked = 0
        blocked: List[Dict[str, Any]] = []
        for index, op in enumerate(ops):
            macro_id = self.macro_slots.get(op.macro_slot)
            if op.kind == BatchOpKind.RUN_MACRO and macro_id is None:
                blocked.append({"index": index, "macro_slot": op.macro_slot, "reason": "slot_not_loaded"})
                continue

            current_epoch = self.slot_epochs.get(op.macro_slot, SLOT_EPOCH_UNCHECKED)
            if op.slot_epoch == SLOT_EPOCH_UNCHECKED:
                # Emitter did not track epochs. Execute for backward
                # compatibility, but count it: an unchecked stream must not look
                # identical to a verified one in the metrics.
                unchecked += 1
            elif op.slot_epoch != current_epoch:
                stale += 1
                blocked.append(
                    {
                        "index": index,
                        "macro_slot": op.macro_slot,
                        "reason": "stale_slot_epoch",
                        "expected_epoch": op.slot_epoch,
                        "current_epoch": current_epoch,
                        "loaded_macro_id": macro_id,
                    }
                )
                continue

            executed += 1
            self.sim.record(
                "batch_op_execution",
                component=self.name,
                sequence_id=packet.sequence_id,
                index=index,
                op_kind=op.kind.name,
                channel_group=op.channel_group,
                macro_slot=op.macro_slot,
                macro_id=macro_id,
                execute_tick=packet.execute_tick + op.tick_offset,
            )

        self.metrics["batch_ops_executed"] += executed
        self.metrics["batch_ops_blocked"] += len(blocked)
        self.metrics["batch_ops_stale_slot"] += stale
        self.metrics["batch_ops_epoch_unchecked"] += unchecked
        self.metrics["packets_executed"] += 1
        self.sim.record(
            "packet_execution",
            component=self.name,
            status="executed",
            opcode=packet.opcode.name,
            sequence_id=packet.sequence_id,
            detail={
                "ops_total": len(ops),
                "ops_executed": executed,
                "ops_stale_slot": stale,
                "ops_epoch_unchecked": unchecked,
                "ops_blocked": blocked,
            },
        )


def _compact_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Keep traces readable by shortening large hex frames."""

    compact = dict(payload)
    frame = compact.get("frame")
    if isinstance(frame, str) and len(frame) > 32:
        compact["frame"] = frame[:32] + f"...({len(frame)} hex chars)"
    return compact


def summarize_metrics(router: CryoRouter4K, warm: WarmController, link: OpticalLink) -> Dict[str, Any]:
    samples = list(router.metrics["latency_samples_ticks"])
    samples_sorted = sorted(samples)

    def percentile(p: float) -> Optional[int]:
        if not samples_sorted:
            return None
        idx = min(len(samples_sorted) - 1, int(round((len(samples_sorted) - 1) * p)))
        return samples_sorted[idx]

    return {
        "packets_sent": warm.sent,
        "link_transmitted": link.transmitted,
        "link_dropped": link.dropped,
        **router.metrics,
        "peak_queue_depth": router.peak_queue_depth,
        "max_queue_depth": router.max_queue_depth,
        "latency_p50_ticks": percentile(0.50),
        "latency_p95_ticks": percentile(0.95),
        "latency_p99_ticks": percentile(0.99),
    }


def write_run_artifacts(run_dir: Path, trace: List[Dict[str, Any]], metrics: Dict[str, Any], title: str) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "trace.jsonl").write_text(
        "\n".join(json.dumps(row, sort_keys=True) for row in trace) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8", newline="\n")
    summary = [
        f"# {title}",
        "",
        "## Metrics",
        "",
        "| Metric | Value |",
        "|---|---:|",
    ]
    for key, value in metrics.items():
        if key == "latency_samples_ticks":
            value = len(value)
            key = "latency_sample_count"
        summary.append(f"| `{key}` | `{value}` |")
    summary.append("")
    summary.append("## Artifacts")
    summary.append("")
    summary.append("- `trace.jsonl`: event-level trace")
    summary.append("- `metrics.json`: machine-readable metrics")
    (run_dir / "summary.md").write_text("\n".join(summary), encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------
# Phase 2 demo scenario
# ---------------------------------------------------------------------------


def demo_packets() -> List[Packet]:
    """The Phase 2 demo command sequence: sync, load, run, retune, measure."""

    return [
        make_sync(tile_id=1, sequence_id=1, execute_tick=100),
        make_load_macro(1, 1, 2, 200, "X90_Q0", ["Q0"], 32, 5_123_400_000, 0.35, 0.0),
        make_run_macro(1, 1, 3, 300, "X90_Q0"),
        make_set_param(1, 1, 4, 320, "Q0", "phase_deg", -1.2),
        make_measure(1, 2, 5, 500, ["Q0", "Q1"], 800),
    ]


def write_demo_artifacts(run_dir: Path, seed: int = 7) -> Dict[str, Any]:
    """Run the Phase 2 demo end to end and write its artifacts.

    Lives here rather than in ``examples/run_phase2_demo.py`` so the example
    script and the Phase 8 benchmark suite run the same scenario. A demo defined
    inside a script cannot be re-run by anything else without being copied, and a
    copied scenario drifts.
    """

    sim = EventSimulator(seed=seed)
    warm = sim.add(WarmController())
    link = sim.add(OpticalLink(latency_ticks=50, jitter_ticks=3))
    router = sim.add(CryoRouter4K(max_amplitude=1.0))

    assert isinstance(warm, WarmController)
    assert isinstance(link, OpticalLink)
    assert isinstance(router, CryoRouter4K)

    warm.schedule_packets(
        demo_packets(), send_start_tick=0, spacing_ticks=10, link_name=link.name
    )
    sim.run()

    metrics = summarize_metrics(router, warm, link)
    write_run_artifacts(run_dir, sim.trace, metrics, "Phase 2 Demo: OPQCP Event Simulation")
    return metrics
