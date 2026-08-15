# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning is [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

This project's public surface is as much its **numbers** as its API, so a
released figure that changes is recorded here as a breaking change to a result,
with the before and after. A result that moves silently is the failure this
repository is built to prevent.

## [Unreleased]

### Added

- **Fault-injection sweep and config-driven scenarios** (`faults.py`, doc 08
  Scenario D — the last unbuilt item in the plan). Six axes swept from a healthy
  control point, five seeds per point, a point passing only if every seed
  passes. Breaking points: jitter 80 ticks, packet error 1%, router ingress
  queue below 168 in flight, crosstalk 3.5x, drift 1.5x, readout SNR 0.6x.
  Scenarios A-D live in `configs/*.json` and are genuinely what runs — a test
  asserts the shipped configs are executed rather than sitting beside a
  hardcoded list, and an unknown key in one is an error rather than ignored.
- `CryoRouter4K` gained a bounded ingress queue (`max_queue_depth`, 0 =
  unbounded = the previous behaviour exactly). Doc 08 lists router queue
  overflow as a fault axis and nothing modelled it. Overflow is a counted
  rejection, not a silent drop.

### Changed

- **Stated the delta against QIsim** (paper §2.1). The prior-art pass had named
  QIsim as occupying this niche and recorded the comparison as `NOT DONE`; the
  repository README and published abstract have now been read. Two findings run
  against this project's interest and are published as such: QIsim **already
  supports a photonic link**, which is a larger overlap than the prior-art pass
  assumed and retires any "no open tool models the optical trunk" framing; and
  QIsim is the more capable tool on nearly every axis — gate error, timing,
  workload simulation, CMOS and SFQ, nodes 45/22/14/7 nm. The surviving delta is
  the protocol and wire-overhead layer, the assumption ledger, and cost of entry:
  QIsim's stack requires Design Compiler Ultra, a commercial EDA licence, while
  this runs on the standard library.
  Its paper body was not read and the tool was not run, so every "QIsim does not
  do X" in §2.1 is written as "its README does not describe X". No numeric
  side-by-side is claimed.

## [0.1.0] - 2026-08-15

First public release. Nine phases, 10 modules, 258 tests, zero dependencies.

### Added

- **OPQCP protocol** (`protocol.py`) — binary framing, CRC32C (Castagnoli),
  truncated HMAC-SHA256, replay window, absolute `execute_tick`, late-packet
  validation, and `RUN_BATCH`: up to 8191 8-byte operation records per packet.
- **Discrete-event simulator** (`simulator.py`) — deterministic heapq kernel,
  warm controller to optical link to 4 K router, per-packet safety checks.
- **Routing and thermal proxy** (`thermal.py`) — line inventory, passive
  conduction, baseline against proposed.
- **Link and power budgets** (`budget.py`) — the two models that can return
  `feasible = false`, plus scaling-limit search and single-parameter sensitivity.
- **4 K waveform router model** (`waveform.py`) — generator capacity, guard
  bands, detuning-dependent crosstalk, finite macro cache.
- **Readout model** (`readout.py`) — IQ discrimination, drift, frequency-
  multiplexed crowding, and a bounded calibration loop with four honest statuses.
  Contains no quantum measurement; see the boundary note in the README.
- **Compiler** (`compiler.py`) — gate list to layered schedule to macro cache to
  packets, executed on the real simulator and verified against intent.
- **Benchmark suite and paper audit** (`benchmarks.py`) — one command
  regenerates every artifact and compares every numeric cell of the paper draft
  against a freshly computed value.
- **Static HTML report** (`report.py`) — self-contained, no JavaScript, no
  external requests, including a section naming the views that were not built.
- **Paper draft** (`docs/paper-draft.md`) and the prior-art pass
  (`docs/prior-art-and-datasheets.md`).
- Apache-2.0 licence, `NOTICE`, and an SPDX header on every source file — the
  presence of which is itself asserted by a test.

### Results as of this release

| Claim | Value |
|---|---|
| Scaling limit, realistic assumptions, 1.5 W stage | 17 qubits |
| Scaling limit, all assumptions favourable, 3.6 W stage | 1959 qubits |
| Binding constraint | 4 K cooling, every scenario tested |
| `RUN_BATCH` gain on the optimistic limit | 3.0x (260 to 783 qubits) |
| `RUN_BATCH` saturation versus raw streaming | 80.2x |
| Room-temperature line reduction at 1024 qubits | 36x |
| Cache-at-4K margin over the measured SRAM upper bound | 1.8x |

### Corrections made before release

Recorded because the size of a correction is information about the process that
produced it.

- **Room-temperature line reduction: 192x to 36x.** The Phase 3 proxy pinned the
  proposed architecture at two fibres regardless of qubit count, making its
  reduction factor an assumption restated as arithmetic. The fibre count is now
  derived from the packet rate required to sustain a 1 µs surface-code cycle.
- **Cache-placement margin: 18x to 1.8x.** The 4 K SRAM constant was grounded to
  a measured upper bound (≤ 0.5 mW/KB, from a 32 KB SRAM in a 14 nm FinFET AWG
  at 4 K) instead of being compared against this project's own assumed value.
  The verdict survives; the margin does not.
- **Realistic scaling limit: 10 to 17 qubits**, and the aggressive limit 4472 to
  1959. Stale transcriptions in the README and doc 06, found by the audit that
  now runs on every commit.
- **Dropped claim: "the constraint flips to feedthrough count at scale".** It did
  not survive grounding. Cooling binds everywhere.
- **Two fabricated citations removed** from the reference list — an invented
  author attribution and an invented title. The affected entry now records only
  what the prior-art document actually contains, and says so.
- **A silent protocol hazard closed.** A `RUN_BATCH` operation names a cache
  *slot*, not a macro, so an unguarded batch could evict slots its own open
  batch still referenced and execute the wrong pulses with every router counter
  clean — 30 mismatched operations, 0 blocked. `BatchOp.slot_epoch` turns those
  into explicit refusals. It reuses a previously reserved byte, so detection
  costs zero additional wire bytes.
- **A grader that manufactured failures.** Whitespace normalisation collapsed
  `[1, 3, 5, 6]` to `[1356]`, so correct answers graded as wrong.

### Known limitations at release

Eight are enumerated in section 9 of the paper. The three that matter most:

- No hardware was measured, anywhere, at any point.
- Several constants that decide verdicts remain ungrounded —
  `macro_cache_bytes_per_qubit`, `fixed_control_mw`, `thermal_margin`,
  `max_fibers`, `lanes_per_fiber`.
- Single-parameter sensitivity understates coupling between constants.

[Unreleased]: https://github.com/abuzaro21/ColdLink-Q/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/abuzaro21/ColdLink-Q/releases/tag/v0.1.0
