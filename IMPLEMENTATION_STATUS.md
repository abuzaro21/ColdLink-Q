# ColdLink-Q Implementation Status

## Phase 1: OPQCP Protocol

Status: complete.

Implemented files:

| File | Purpose |
|---|---|
| `src/coldlinkq/protocol.py` | Dependency-free OPQCP binary encoder/decoder |
| `src/coldlinkq/__init__.py` | Public exports |
| `tests/test_protocol.py` | Unit tests for Phase 1 acceptance |
| `examples/example_packets.py` | Generates example quantum-control packets |
| `examples/example_packets.output.json` | Generated sample packet dump |
| `schema/opqcp-packet.schema.json` | JSON metadata schema |
| `docs/protocol.md` | Protocol reference |

Acceptance results:

| Requirement | Result |
|---|---|
| Packets round-trip through encode/decode | Pass |
| Corrupted packets are rejected | Pass |
| Late packets are rejected | Pass |
| Duplicate/replayed packets are rejected | Pass |
| At least five example quantum commands exist | Pass: six examples |
| Secure/authenticated mode exists | Pass: HMAC tag support |

Verification command:

```bash
python -m unittest discover tests -v
```

Observed result:

```text
Ran 7 tests in 0.001s
OK
```

## Phase 2: Event-driven simulator core

Status: complete for MVP.

Implemented files:

| File | Purpose |
|---|---|
| `src/coldlinkq/simulator.py` | Deterministic discrete-event simulation kernel |
| `tests/test_simulator.py` | Unit tests for simulator path, late rejection, artifact writing |
| `examples/run_phase2_demo.py` | End-to-end warm -> optical link -> 4 K router demo |
| `runs/phase2_demo/trace.jsonl` | Generated event trace |
| `runs/phase2_demo/metrics.json` | Generated machine-readable metrics |
| `runs/phase2_demo/summary.md` | Generated human-readable summary |

Phase 2 demo result:

```text
packets_sent=5 accepted=5 executed=5 rejected=0
latency_p95_ticks=51
```

Full verification command:

```bash
python -m unittest discover tests -v
```

Observed result:

```text
Ran 10 tests in 0.024s
OK
```

## Phase 3: Signal routing and thermal-budget model

Status: complete for proxy-model MVP.

Implemented files:

| File | Purpose |
|---|---|
| `src/coldlinkq/thermal.py` | First-order routing and thermal proxy model |
| `tests/test_thermal.py` | Unit tests for line-count, scaling, and artifact writing |
| `examples/run_phase3_routing_thermal.py` | Generates 16/64/256 qubit comparison |
| `runs/phase3_routing_thermal/routing_thermal_metrics.json` | Machine-readable comparison output |
| `runs/phase3_routing_thermal/summary.md` | Human-readable comparison summary |

Phase 3 demo result:

| Qubits | Baseline RT lines | Proposed RT lines | RT reduction | Thermal proxy reduction |
|---:|---:|---:|---:|---:|
| 16 | 18 | 6 | 3.0x | 7.0999x |
| 64 | 72 | 6 | 12.0x | 26.2573x |
| 256 | 288 | 6 | 48.0x | 80.6835x |

Claim boundary: these are explicit proxy-model outputs, not measured cryogenic heat loads.

Full verification command:

```bash
python -m unittest discover tests -v
```

Observed result:

```text
Ran 14 tests in 0.025s
OK
```

## Phase 4: Cold waveform-router resource model

Status: complete for static-conflict MVP.

Implemented files:

| File | Purpose |
|---|---|
| `src/coldlinkq/waveform.py` | Finite-resource waveform-router schedule validator |
| `tests/test_waveform.py` | Unit tests for valid schedule, invalid conflicts, artifact writing |
| `examples/run_phase4_waveform_router.py` | Generates valid/invalid conflict demo |
| `runs/phase4_waveform_router/waveform_conflict_report.json` | Machine-readable conflict report |
| `runs/phase4_waveform_router/summary.md` | Human-readable conflict summary |

Phase 4 demo result (after the Phase 4b fixes below):

```text
valid_schedule:            valid=True  hard=0 soft=0 advisory=0 macros=4/256
invalid_schedule:          valid=False hard=7 soft=2 advisory=0 macros=4/256
cross_line_cache_schedule: valid=False hard=0 soft=1 advisory=1 macros=5/4
```

## Phase 4b: three defects in the router model, found by review

All three were cases of the model being unable to detect a real problem.

**1. Crosstalk had no frequency dependence.** `_crosstalk_score` was
`max(amp_a * amp_b * coupling)` over target pairs — two drives 2 GHz apart
scored identically to two 1 MHz apart at the same amplitudes. That is a lookup
table, not a heuristic. Now multiplied by a Lorentzian suppression
`S(df) = 1 / (1 + (df/linewidth)^2)`. Verified numerically: the score is exactly
halved at `df = linewidth`, and falls from 0.080 on-resonance to 8e-6 at 2 GHz.
The *shape* is defensible (off-resonant driving of a two-level system falls off
as squared detuning in the weak-drive limit); the linewidth constant is an
`assumption`, not a fit. `crosstalk_linewidth_hz = 0` restores the old
frequency-blind score exactly, so the change is auditable.

**2. Guard band only fired on same-line AND same-kind pairs.** A drive and a
measure tone share one conductor — "kind" is a scheduler label, not a physical
barrier — and spectrally adjacent tones on different lines were never flagged at
all. Now: same line, **any** kind → `frequency_guard_band` (hard, no kill
switch); different lines → new `cross_line_frequency_proximity` (soft,
separately configurable via `cross_line_guard_band_hz`). Soft rather than hard
is the honest severity: `hard` would assert the pair is fatal, which needs an
isolation measurement nobody here has; clean would assert the opposite.

**3. No macro-cache capacity limit.** The architecture's whole low-packet-rate
argument depends on caching pulse recipes at 4 K, and 4 K SRAM costs real power
and area — yet the model treated capacity as infinite. Added
`macro_cache_entries` plus a `macro_cache_overflow` conflict at a **new third
severity, `advisory`**. That required one deliberate semantics change: `valid`
was `not conflicts`, now `not any(severity in BLOCKING_SEVERITIES)`, because an
overflowing schedule is executable — it just pays downlink re-loads. Reporting a
throughput cost as a correctness violation would be wrong. Documented limit:
`cache_overflow_count` counts distinct macros against capacity, not an LRU
trace, so it is a **lower bound** on re-loads.

The invalid demo lost exactly one soft conflict (7 hard unchanged): `bad3`/`bad4`
are 390 MHz apart and used to score like a 5 MHz pair. `example_valid_schedule()`
survived untouched with zero conflicts at every severity — no false positives
introduced. A new `example_cross_line_cache_schedule()` was added because neither
existing demo exercised the new checks; the legacy model reports it **completely
clean**, and it is not.

Defaults are guesses and are tagged `assumption` in the code:
`crosstalk_linewidth_hz = 20 MHz` (set equal to `guard_band_hz` on purpose, so
the model does not state two contradictory scales for "close in frequency"),
`cross_line_guard_band_hz = 5 MHz` (a quarter of the same-line band; the ratio is
judgement), `macro_cache_entries = 256` (~128 B per macro record → ~32 KB of 4 K
SRAM; `0` restores unbounded).

Negative-control check: the new tests were run against `waveform.py` restored
from HEAD — **15 of 22 failed**, so they genuinely pin new behaviour. Honest
caveat on that evidence: all five defect-3 tests fail as `TypeError`/`KeyError`
because the config field and metric keys did not exist, which is structurally
unavoidable but weaker than defects 1 and 2, which fail on real assertions.

Full verification command:

```bash
python -m unittest discover tests -v
```

Observed result:

```text
Ran 108 tests in 0.263s
OK
```

## Phase 3b: Link bandwidth and 4 K power budgets

Status: complete. This phase exists because Phase 3 could not fail.

The Phase 3 proxy model pins the proposed design at a constant 2 optical fibers
regardless of qubit count while the baseline scales linearly, and it counts only
passive cable conduction. Its "48x at 256 qubits" is therefore the assumption
restated as arithmetic, not a result. Phase 3b adds the two terms that can
falsify the architecture.

Implemented files:

| File | Purpose |
|---|---|
| `src/coldlinkq/budget.py` | Link-bandwidth and 4 K active-power budgets, scaling-limit search, sensitivity analysis |
| `tests/test_budget.py` | Budget tests including explicit must-be-able-to-FAIL assertions |
| `tests/test_batch_packet.py` | RUN_BATCH encode/decode, malformed-payload rejection, router expansion |
| `examples/run_phase3b_budgets.py` | Five-scenario sweep and Phase 3 comparison |
| `runs/phase3b_budgets/budget_metrics.json` | Machine-readable budgets, limits, sensitivity, batching sweep |
| `runs/phase3b_budgets/summary.md` | Human-readable summary |

Packet sizes are **measured from this repository's own encoder** (RUN_MACRO = 57
bytes raw, 73 authenticated), not assumed. Every other constant carries a
`provenance` tag: `measured`, `literature`, `vendor`, or `assumption`.

### Result 1: the architecture has a hard scaling limit

Superseded by the post-grounding numbers in "Revised scaling limits" below; the
values here are what the model returned before the constants were grounded, and
are kept only so the size of the correction stays visible.

| Scenario | Max feasible qubits (pre-grounding) | Limited by |
|---|---:|---|
| realistic | 10 | 4 K cooling budget |
| realistic + 32-way RUN_BATCH | 19 | 4 K cooling budget |
| optimistic (doc 09 literature anchors) | 115 | 4 K cooling budget |
| optimistic + 32-way RUN_BATCH | 520 | 4 K cooling budget |
| aggressive upper bound (every assumption stacked favourably, 20 W cryostat, 32-way batching) | 4472 | optical feedthrough count |

The constraint flip described here **did not survive grounding.** With the
aggressive cryostat corrected from an unsupported 20 W to the 3.6 W ProteoxLX
nameplate, the 4 K cooling budget binds in every scenario at every size tested
and the fiber feedthrough count never becomes the limit. What did survive is the
term ranking: in the aggressive scenario the dominant power term is `serdes_mw`,
not waveform synthesis - at scale this architecture is bounded by moving bits,
not by making waveforms. That is not what the design narrative assumes.

### Result 2: sizing the trunk honestly costs the headline number

| Qubits | RT reduction, constant fibers | RT reduction, fibers derived from packet rate | 4 K active power |
|---:|---:|---:|---|
| 16 | 3.0x | 3.6x | PASS (680 of 750 mW) |
| 64 | 12.0x | 12.0x | FAIL (2117 of 750 mW) |
| 256 | 48.0x | 24.0x | FAIL (7870 of 750 mW) |
| 1024 | 192.0x | 36.0x | FAIL (30879 of 750 mW) |

`192x` becomes `36x`. The reduction is still real and still large, but it is
sublinear, and under realistic per-block power assumptions with a standard 1.5 W
4 K stage the router does not fit at any of these qubit counts.

### Result 3: macro caching alone buys ~9x, not orders of magnitude — fixed by RUN_BATCH

Measured, and it contradicted the implied selling point. With one packet per
operation - which was all OPQCP could express - 256 qubits needs **~780 Gb/s**
downlink, only 9.2x better than streaming raw waveform samples. That gap was
closed by adding a multi-operation packet; see Phase 1b below.

## Phase 1b: RUN_BATCH multi-operation packet

Status: complete. Opcode 12, binary payload, wired through the encoder, the
decoder, the simulator's router, and the Phase 3b link budget.

The payload is **binary fixed-size op records, not JSON** (a 4 K cryo-CMOS
router running a JSON parser is not a real design, and JSON field names are pure
overhead repeated per operation), and operations reference a **macro cache slot
(uint16) rather than a macro_id string** (`"X90_Q17_v4"` is ~25 bytes of JSON; a
slot index is 2). `LOAD_MACRO` gained an optional `macro_slot` so slot binding
stays observable. Full wire layout in `docs/plan/01-protocol-spec-opqcp.md`.

**Correction to the previous Phase 3b entry.** The earlier batching numbers came
from dividing a single-operation packet size by the batch size. That is
optimistic by ~2.5x at 16 ops, because a batch frame still pays its 28-byte
header, 4-byte preamble, CRC and HMAC tag once. Real measured figures, from
`protocol.batch_frame_bytes`:

| ops/packet | frame bytes | bytes/op | Downlink @256 | Gain vs streaming | Scaling limit |
|---:|---:|---:|---:|---:|---:|
| 1 | 73 | 76.0 | 778.2 Gb/s | 9.2x | 115 |
| 4 | 84 | 21.0 | 215.0 Gb/s | 32.8x | 327 |
| 8 | 116 | 14.5 | 148.5 Gb/s | 47.2x | 413 |
| 16 | 180 | 11.25 | 115.2 Gb/s | 60.5x | 480 |
| 32 | 308 | 9.625 | 98.6 Gb/s | 70.4x | 520 |
| 64 | 564 | 8.812 | 90.2 Gb/s | 76.6x | 549 |
| 128 | 1076 | 8.406 | 86.1 Gb/s | 80.2x | 558 |

Gain is bounded by the 8-byte op record at **80.2x**, not unbounded. **32 ops is
the knee** - past it the batch buys almost nothing while the latency of filling
it keeps growing.

**RUN_BATCH is not only a link optimization.** `serdes_mw` scales with bits
moved and is a dominant 4 K power term once per-qubit synthesis is cheap, so
batching raises the scaling limit too:

| Scenario | ops=1 | ops=32 |
|---|---:|---:|
| realistic | 17 qubits | **21** |
| optimistic | 260 qubits | **783** |

The optimistic case gains **3.0x** from a packet format change alone - no
hardware assumption touched. The realistic case only reaches 21 because it is
bound by per-qubit waveform synthesis and fixed control overhead, which no
protocol change can move.

(Measured at 4.5x before the constants were grounded; the payoff shrank because
grounding made SerDes cheaper, and batching only pays where SerDes is expensive.)

Error handling is split deliberately: a malformed payload blocks the whole
packet, but one operation referencing an unloaded macro slot is counted and
reported without dropping the other 15. Both paths are tested against the real
simulator, not mocked.

Live-caught during wiring: the binary payload hit `packet.payload_json` in both
`_safety_check` and `_execute_packet`, so every batch was rejected as
`JSONDecodeError` before reaching the batch handler. Both call sites now branch
on `RUN_BATCH` before touching JSON.

### Sensitivity

`power.cooling_budget_w` dominates every other parameter by an order of
magnitude (10x on that one constant moves the limit 16.5x; nothing else moves it
more than 1.9x). Caveat recorded in the artifact: single-parameter perturbation
measured at a fixed-overhead-dominated point understates coupled effects, which
is why the stacked aggressive scenario exists.

Verification command:

```bash
python -m unittest discover tests -v
python examples/run_phase3b_budgets.py
```

Observed result:

```text
Ran 108 tests in 0.263s
OK
```

Claim boundary: analytical budget model. Packet sizes measured from this
repository's encoder; every rate, per-block power figure, and the cooling budget
is a stated assumption. No cryogenic hardware was measured. The two constants
that decide the verdict - `waveform_mw_per_qubit` and `cooling_budget_w` - are
both assumptions and must be replaced with a real part number and a real
cryostat specification before any limit here is quoted externally.

## Phase 6: compiler and orchestrator

Status: complete. Gate list -> dependency layering under real router resources ->
finite macro cache with LRU eviction -> OPQCP packets -> validated against
`WaveformRouterModel` -> executed end to end through the real `EventSimulator`.

Measured (real runs, `runs/phase6_compiler/`):

```
small_demo_4q      ops=10 layers= 4 packets=12 bytes=1908 cache_hit=0.000 executed_as_intended=True
ghz_16q            ops=32 layers=17 packets=35 bytes=6088 cache_hit=0.000 executed_as_intended=True
syndrome_4_rounds  ops=80 layers=22 packets=22 bytes=3709 cache_hit=0.800 executed_as_intended=True
```

Batched vs unbatched, same `ghz_16q` circuit, real `len(packet.encode())` bytes:

| ops/packet | packets | total bytes | execution bytes | exec ratio |
|---:|---:|---:|---:|---:|
| 1 | 65 | 8013 | 2253 | 1.00x |
| 4 | 41 | 6304 | 544 | 4.14x |
| 16 | 35 | 6088 | 328 | 6.87x |
| 32 | 34 | 6052 | 292 | 7.72x |

Note the two ratios differ a lot: **7.72x on execution traffic but only 1.32x on
total bytes**, because one-shot `LOAD_MACRO` traffic dominates a short circuit
and batching does not compress it. The steady-state figure that matters for the
Phase 3b budget is the execution ratio; quoting the total ratio would understate
batching, and quoting only the execution ratio would overstate a short job.

### The compiler found a silent-wrong-execution hole in RUN_BATCH

This is the important result of the phase, and it is a defect in the RUN_BATCH
design added earlier in this same session.

A batch op names a cache **slot**, not a macro. Under cache pressure the
compiler evicts and re-loads slots. If a slot is re-loaded with a *different*
macro between a batch being built and that batch executing, the router's only
check was "is the slot non-empty" — so it fired **the wrong pulse, on the right
qubit, at the right tick, with every router counter reading clean**:

```
guarded    hazards= 0  splits=19  reloads=24  mismatched_ops= 0  executed_as_intended=True
unguarded  hazards=30  splits= 0  reloads=24  mismatched_ops=30  executed_as_intended=False
```

`router_blocked_ops=0` in both rows. The unguarded run is undetectable from the
router's side. That is the exact failure class this project keeps rediscovering:
not an error, a plausible wrong answer.

The compiler ships a guard (`split_batches_on_cache_pressure`, splitting batches
at hazard boundaries — 19 extra splits on that circuit). But a compiler-side
guard only protects a correct compiler; the protocol still could not express the
constraint.

### Fix: per-slot generation counter, zero wire cost

`BatchOp.slot_epoch` occupies the byte that was previously `reserved`, so
detection costs **zero extra bytes** (asserted in a test). The router bumps a
per-slot counter on every `LOAD_MACRO` into that slot and **blocks** an op
carrying a stale epoch instead of executing it. Verified all three ways:

| batch epoch | outcome |
|---|---|
| stale (1, slot now at 2) | 0 executed, 1 `batch_ops_stale_slot`, blocked |
| current (2) | 1 executed, 0 stale |
| `SLOT_EPOCH_UNCHECKED` (0) | 1 executed — old behaviour — but counted in `batch_ops_epoch_unchecked` |

Epoch 0 still executes, because refusing it would break every existing emitter.
But it is counted separately, so **an unchecked stream can no longer look
identical to a verified one in the metrics**. Honest limit: the counter is 8-bit
and wraps at 256, so it misses a stale reference separated by exactly a multiple
of 256 re-loads of that slot. It is a hazard check, not a security mechanism.

**Wiring gap now closed.** The compiler mirrors the router's per-slot counter
(`next_slot_epoch`) and stamps every emitted `BatchOp`. Measured on the identical
unguarded circuit that produced the hazard:

| | before | after |
|---|---:|---:|
| `mismatched_ops` | 30 | **0** |
| `router_blocked_ops` | 0 | **30** |

Thirty silent mis-executions became thirty explicit refusals. `matches_intent`
is still `False` — correct, the program genuinely did not run — but it now fails
loudly instead of returning a plausible wrong answer.

Two defences now exist and both are wanted: the compiler-side split guard stops
the hazard reaching the wire, and the epoch means execution is safe *even when
the compiler is wrong*. Being blocked is not being correct; the epoch converts a
wrong answer into a failed run.

**Negative control** (`test_the_epoch_is_what_closes_the_hole`): the emitted
batches are re-encoded with epochs stripped to `UNCHECKED` and replayed through
the same router — the mismatches reappear. Without this the passing test could
mean the compiler stopped producing the hazard rather than the router starting
to catch it.

## Cache at 4 K or memory at 300 K — settling the one open disagreement

Prior art removed this project's novelty claim (see `docs/plan/09-roadmap-risks-prior-art.md`),
but it surfaced something more useful: a **falsifiable disagreement with
published work**. Liu & Huang (arXiv:2606.10114) build a 4 K photonic/CMOS
controller and deliberately keep waveform memory at **room temperature**,
arguing that is the lower-power choice. ColdLink-Q's macro cache is the opposite
bet. Both cannot be right, and `budget.py` already contains both terms.

`cache_placement_comparison()` runs the two arms. Caching at 4 K pays SRAM
forever and ships an 8-byte slot reference per operation; memory at 300 K pays
no SRAM but ships the full pulse recipe every time — and that link energy is
dissipated at 4 K too, in the receiver and deserialiser.

| Qubits | 4 K cache total | 300 K memory total | winner | SRAM break-even |
|---:|---:|---:|---|---:|
| 16 | 64.8 mW | 120.2 mW | cache at 4 K | 0.916 mW/KB |
| 64 | 107.1 mW | 329.3 mW | cache at 4 K | 0.918 mW/KB |
| 256 | 278.6 mW | 1167.2 mW | cache at 4 K | 0.918 mW/KB |
| 1024 | 964.3 mW | 4518.8 mW | cache at 4 K | 0.918 mW/KB |

**The break-even column is the actual result, not the winner column.**
`sram_mw_per_kb` is the term in this comparison with the weakest provenance, so
stating "we win" while the deciding constant is invented would be the exact
failure this project keeps auditing out of itself. The margin is essentially flat
in N (0.916 → 0.918), so the conclusion does not rest on extrapolation.

**Corrected 2026-08-14 — the margin that gets quoted must be the measured one.**
This section used to say 4 K SRAM would have to be **18x worse than assumed**.
That number is real arithmetic and a useless claim: it is the ratio between the
break-even and a constant this project invented. A later research pass found a
measured bound — Prathapan et al. (ESSCIRC 2022, arXiv:2211.02017), a 32 KB SRAM
in a 14 nm FinFET AWG at 4 K with an 8-16 mW digital block, i.e. **≤ 0.5 mW/KB**
including the state machine, datapath and serializer sharing that budget, at a
sampling-clock duty cycle a macro cache never reaches. Against that bound the
verdict survives by **1.84x**, and that is the number the paper, the README and
the generated summary now carry. `survives_measured_upper_bound` is reported per
row and pinned by `test_verdict_survives_the_measured_sram_upper_bound`.

Still unmeasured: SRAM-only power at 4 K, isolated from the logic on its supply.
Nobody publishes it. A real figure would settle this outright instead of bounding
it, and the room is only 1.84x.

**The comparison can reach the other answer** — pinned by
`test_verdict_flips_if_4k_sram_is_bad_enough`, which sets `sram_mw_per_kb=5.0`
and gets `memory_at_300k`. A model that returns the same verdict for every input
is asserting a side, not settling a disagreement.

**Scope limit, stated up front in the docstring:** this compares two *placement
strategies* under ColdLink-Q's protocol and assumptions. It is not an evaluation
of Liu & Huang's chip, and a result here is a reason to look closer rather than a
refutation.

## Grounding pass: assumptions replaced with cited measurements

A literature and vendor research pass (2026-08-14, full evidence with per-figure
`[FETCHED]`/`[SNIPPET]` labels in `docs/prior-art-and-datasheets.md`) replaced
three constants and found one modelling bug. Two of the replacements were
independently re-verified here by fetching the source directly.

| Parameter | was | now | provenance |
|---|---|---|---|
| `waveform_mw_per_qubit` | 20.0 (assumption) | **23.0** | Underwood et al., arXiv:2302.11538 — measured at 4 K, 14 nm FinFET, full waveform generation **and** sequencing, real transmons, two-qubit cross-resonance gate. Verified by direct fetch |
| `serdes_pj_per_bit` | 5.0 (assumption) | **1.6** | CO-QLink, 56 Gb/s at 4 K, arXiv:2511.22920 |
| `optical_rx/tx_mw_per_lane` | 30.0 / 50.0 | **0.0** | see the double-count bug below |
| `cooling_budget_w` (aggressive) | 20.0 | **3.6** | see below |

**Modelling bug found by the research, not by a test.** `serdes_mw` and
`optical_rx_mw_per_lane` were **double-counting**: the only measured cryogenic
figure available is a whole-transceiver energy per bit that already includes
photodiode, TIA, CDR and deserialiser. Charging a separate per-lane receiver
power on top of it counted the same silicon twice and inflated every 4 K load
this model has ever reported.

**The aggressive upper bound was resting on a cryostat that does not appear to
exist.** `cooling_budget_w = 20.0` was an assumption; no vendor was found
publishing a 4 K plate above ~3.6 W (Oxford ProteoxLX installed pulse-tube
capacity), and an independent review caps conventional systems at "at most a few
W near 4 K". Corrected to 3.6 rather than kept as a flattering headline. The
1.5 W default is now supported: it is what the closest published analogue to
this budget model assumes for a Bluefors XLD.

**Still `assumption`, gap kept visible:** `max_fibers`, `lanes_per_fiber`,
`macro_cache_bytes_per_qubit`, `fixed_control_mw`, `thermal_margin`.

`sram_mw_per_kb` has moved to a third category, `literature_upper_bound`: the
value in use is still assumed, but a measured ceiling exists above it (see the
cache-placement section). That distinction is emitted in
`budget_metrics.json`'s provenance block rather than collapsed into either
"assumption" or "literature", because collapsing it either way would misreport
what is known.

Also not found: Intel Horse Ridge per-qubit power at any usable
measurement boundary, and any standalone mW/lane optical receiver figure — the
field publishes pJ/bit, which is a parameterisation mismatch rather than a search
failure.

### Revised scaling limits

| Scenario | before grounding | after grounding |
|---|---:|---:|
| realistic | 10 | **17** |
| realistic + 32-way batch | 19 | **21** |
| optimistic | 115 | **260** |
| optimistic + 32-way batch | 520 | **783** |
| aggressive upper bound | 4531 → 4472 | **1959** |

The mid-range scenarios improved because the double-count was removed; the upper
bound fell by more than half because its cryostat was unsupported. 16 qubits now
**passes** under realistic assumptions (680 of 750 mW) where it previously
failed — the first verdict flip in this project caused by grounding rather than
by modelling.

## Phase 9: paper draft

`docs/paper-draft.md`. Written after the prior-art pass, so its framing is the
one that survives it: the architecture is granted (US 12,079,690 B2) and the
paper says so in section 3, before any result, rather than burying it in related
work. The contribution claimed is the budget model and its assumption ledger.

`docs/plan/10-paper-and-open-source-package.md` was rewritten to match. Two structural
changes, both forced by reality rather than preference:

- The three original title candidates all led with the architecture, which is
  the patented part. The title now leads with the model.
- The planned "Readout/DSP/calibration model" section was removed. Phase 5 was
  unbuilt at the time; an outline cannot promise a section the repository cannot
  fill. Phase 5 has since been built (below), and the paper's limitation 6 now
  states what that module does and does not model instead of recording an
  absence.

The plan document's proposed repository tree is now annotated against what
exists, with each absence labelled as either a deferred phase or a decision.
`configs/`, `circuits/examples/` and `benchmarks/scenarios/` were never created
because qubit counts are script arguments and circuits are builder functions -
directories of ceremony are not a capability.

## Phase 8: benchmark suite, MVP criteria, claims table

`src/coldlinkq/benchmarks.py`, `examples/run_benchmarks.py`. One command
regenerates every artifact, evaluates the six MVP pass/fail criteria from
`docs/plan/08-validation-benchmarks.md`, generates the claims table in that document's
format, and audits the paper draft.

**The audit is the point.** Every result in the paper is a hand transcription of
a generated file, and a transcription goes stale silently. That had already
happened here: the README claimed a realistic limit of 10 qubits and an
aggressive bound of 4472 for several sessions after grounding moved them to 17
and 1959, and nothing detected it because nothing was comparing the two. The
checker parses the paper's own Markdown tables and compares 142 cells against
freshly computed values - including the module count, the test count, and the
"no third-party dependencies" claim, which is checked against
`sys.stdlib_module_names` rather than a hand-maintained allowlist.

It does **not** restate the expected numbers in Python. That would move the copy,
not remove it. The paper stays the only place a number is written by hand.

Design decisions that matter:

- **Tables are located by header signature, not section number**, so renumbering
  a section cannot silently disable a check.
- **A check that cannot find its table reports `MISSING`, which fails.** Skipping
  an unfindable table would let someone delete a table and see a green suite -
  the same "absence looks like success" failure this project keeps finding.
- **Five negative controls in `test_benchmarks.py` corrupt the paper on purpose**
  (wrong limit, wrong power figure, deleted table, unknown circuit, flipped
  placement verdict) and assert the checker names the right failure. A checker
  that has never been watched failing is not evidence of anything.
- **`evaluate_mvp_criteria` against an empty `runs/` must fail**, asserted, for
  the same reason.

Two things were consolidated while building it: the Phase 2 demo scenario moved
from `examples/run_phase2_demo.py` into `simulator.write_demo_artifacts`, because
a scenario defined inside a script cannot be re-run by anything else without
being copied, and a copied scenario drifts. The example is now a thin entry
point. Every phase has exactly one implementation, called by both the script and
the suite.

Current state: 153 of 153 paper checks agree, 6 of 6 MVP criteria met, 16 claims
generated, 258 tests pass.

Honest limit of this suite: **it proves the paper matches the model, not that
the model matches reality.** A green run means no transcription drift. The
constants are still what they are.

## Phase 5: readout DSP, drift, and the calibration loop

`src/coldlinkq/readout.py`, `tests/test_readout.py`,
`examples/run_phase5_readout.py`. 1626 lines, 47 tests.

**What it is not.** There is no qubit state, no resonator, no dispersive shift,
no amplifier chain and no measurement back-action in this module. It models what
the control electronics actually sees: two labelled Gaussian clouds in an IQ
plane, a nearest-centroid decision rule, and what happens to that rule when the
clouds move. Every cloud-geometry constant is tagged `assumption`; none claims a
literature or vendor source, and `READOUT_PROVENANCE` is asserted by test to
cover every field of every config dataclass.

**The load-bearing check is a closed form, not self-consistency.** A Monte Carlo
simulator can sample from the wrong distribution and then measure the wrong
distribution, agreeing with itself perfectly. `analytic_assignment_fidelity`
computes the same quantity from `math.erfc` with no sampling anywhere in it, and
the test compares them inside the measurement's own binomial standard error. A
negative control feeds the comparison a deliberately wrong geometry and asserts
it is rejected, because a cross-check that has never been watched failing proves
nothing.

**The calibration loop is built to be able to fail, and does, four ways out of
six scenarios.** `nominal` (no drift, nothing applied), `recovered` (gain/phase
drift, clouds moved, recentring works), `failed` from width growth (recentring is
the wrong tool for lost SNR; no bound would help), `failed` from the safety bound
(the correction would work but is larger than the loop is allowed to apply
unsupervised), and `inconclusive` (the calibration shots could not support an
estimate). Recovery is significance-tested against the verification window's own
resolution; the trigger is not, because acting on a suspected degradation is the
safe direction and refusing to act is not.

**A shipped-defaults contradiction found by writing the tests.** The module's own
`example_recoverable_drift()` needed a 1.78 a.u. centroid move against a default
`max_centroid_shift` of 1.50 a.u., so the `recovered` branch was unreachable out
of the box and the example's name was false. The safety constant was **not**
retuned to make the test pass - tuning a safety bound to a desired outcome is
the failure this repository keeps auditing out. The example was moved inside the
bound, and the old rates kept as `example_oversize_drift()`, which preserves a
distinction that was previously collapsed: refused-by-policy and
physically-unrecoverable both report `failed`, but lifting the bound rescues only
the first. A test asserts exactly that asymmetry.

Uplink compression is 4000x payload-only (16000 raw IQ bits/shot to 4 classified
bits/shot) and is reported as an **upper bound**, since framing, CRC and HMAC are
already counted in `budget.py` and counting them twice is a bug that budget's own
grounding pass found once already. Shipping one shot in ten raw for debugging
costs 400x of that: debug mode dominates the uplink budget rather than perturbing
it.

## Phase 7: static run report

`src/coldlinkq/report.py`, `tests/test_report.py`,
`examples/run_phase7_report.py`. Self-contained HTML, inline SVG computed in
Python, zero JavaScript, zero external requests, zero dependencies - asserted by
test, not by intent. Written last by `run_benchmarks.py` so it renders the
benchmark verdict and claims table rather than reporting them absent.

`docs/plan/09-roadmap-risks-prior-art.md` names "dashboard distracts from core science"
as a risk, so this is deliberately a report and not an application: it renders
what the artifacts already contain and computes nothing of its own.

The section that justifies it existing is the last one. Doc 07 specifies eight
views; the page lists which of them are **built**, **partial** or **not built**,
because a report that silently omits the views it did not build is
indistinguishable from one where they were never asked for. Two negative-control
tests run it against an empty run directory and assert the page says so and
renders no verdict pill - an empty report that looks confident is worse than no
report.

Two real defects were found by its own tests. Bars were scaled to the raw
maximum while gridlines were drawn from rounded ticks, so the top tick fell
outside the plot and was dropped: the tallest bar extended past the last
gridline. Charts now scale to the rounded tick ceiling. And a check for a
fabricated verdict searched for the bare CSS class name, which the stylesheet
defines unconditionally - it would have passed on a page covered in green PASS
badges. It now matches the rendered element and carries a positive control.

## Phase 8b: fault injection and config-driven scenarios

`src/coldlinkq/faults.py`, `tests/test_faults.py`,
`examples/run_phase8_faults.py`, `configs/scenario_*.json`. 31 tests.

Doc 08's Scenario D states its purpose in four words: "discover when the
architecture fails." Six axes, five seeds per point, a point passing only if
EVERY seed passes.

| Axis | Last passing | Breaks at |
|---|---:|---:|
| `jitter_ticks` | 40 | 80 |
| `packet_error_rate` | 0 | 0.01 |
| `router_queue_depth` | 168 | 128 |
| `crosstalk_scale` | 3 | 3.5 |
| `drift_scale` | 1 | 1.5 |
| `readout_snr_scale` | 0.8 | 0.6 |

**The reporting rules are the substance.** A sweep is an excellent instrument
for manufacturing a confident threshold out of noise, so: a breaking point is
reported only where the axis is monotone; an axis that never fails reports
`None` rather than its range end; the pass criterion is fixed in code beside
each axis before the sweep runs; and each row carries its own min/max spread so
a threshold produced by one unlucky seed is visible as one.

**Two bugs were caught by those guards, and both looked like results.**
`crosstalk_scale` reported no failure at any multiplier up to 1000x - not
robustness, but a swept schedule driving Q0/Q3/Q6 against a coupling matrix
containing only neighbour pairs, so the parameter was never read.
`router_queue_depth`'s grid then topped out at 64 while the workload needs 168,
so every point failed and the axis measured nothing; the sweep said "the control
point itself fails the criterion", which is how it surfaced. Both are now
covered by a test asserting every axis moves its own metric somewhere in range.

A third came from the tests: at 24 packets a 1% error rate produces zero drops
79% of the time, so that row "passed" because the workload was too short to
represent the fault. `SWEEP_PACKETS` is now 200, sized from the finest rate
swept, and a test pins `len(workload) >= 1 / min(rate)`.

`CryoRouter4K` gained `max_queue_depth` for this (0 = unbounded = previous
behaviour, byte-identical). Overflow is a counted rejection, never a silent drop.

**Honest limits.** Two thresholds are workload properties, not architecture
properties, and the paper says which: queue depth measures how much buffering
this traffic pattern needs (peak in-flight is ~0.84x the packet count), and the
packet-error threshold is the finest rate the stream can express against an
unforgiving "every packet executes" criterion. Section 8.5 of the paper carries
both caveats, and its table is machine-audited against the artifact with two
negative controls.

## Next phase

All nine planned phases are built, including every item doc 08 listed as
missing. Remaining work is packaging and honesty
maintenance, not capability.

Immediate tasks, in value order:

1. ~~**Measure 4 K SRAM power per KB.**~~ **Bounded, not measured.** Prathapan
   et al. (ESSCIRC 2022, arXiv:2211.02017) built a 14 nm bulk FinFET RF AWG with
   a **32 KB SRAM** operational at 4 K, reporting total 40-140 mW / analog
   32-54 mW / **digital 8-16 mW**. Worst case: 16 mW / 32 KB = **0.5 mW/KB**, and
   that is an upper bound three times over - the digital figure also covers the
   state machine, datapath and a 32:4 serializer; it is measured with the SRAM
   clocked at the DAC sampling rate (swept past 14 GHz), which a macro cache read
   once per pulse never approaches; and 16 mW is the top of the range.

   Wired as `budget.SRAM_MEASURED_UPPER_MW_PER_KB`, with
   `cache_placement_comparison` now reporting `survives_measured_upper_bound`
   per row.

   **The result shrank the claim.** Break-even is 0.918 mW/KB, so the placement
   verdict survives real silicon by **1.84x** - not the ~18x it looks like
   against the assumed 0.05 mW/KB, which was only ever a ratio to an invented
   number. Every document quoting 18x was corrected. Still open: SRAM-only power
   at 4 K, separated from the logic sharing its supply. Nobody publishes it, and
   it would settle the question outright instead of bounding it.
2. Replace `cooling_budget_w` with a named cryostat's 4 K stage specification at
   a stated flange temperature - the real range is 0.5-2.0 W on the same
   hardware depending on that temperature, so a budget quoted without it is
   under-specified.
3. Replace `waveform_mw_per_qubit` with a published cryo-CMOS control ASIC figure
   for full waveform synthesis at a stated functional boundary. The 23 mW
   (Underwood, general RF AWG) and 2 mW (Bardin, 16-word gate instruction set)
   figures differ by 10x because they are different chips doing different jobs,
   not because either is wrong.
4. ~~A licence file, before any public push.~~ **Done — Apache-2.0**, `LICENSE`
   + `NOTICE`, copyright 2026 Ibrahem Marwani. Canonical text (verified
   md5 `3b83ef96387f14655fc854ddc3c6bd57` before the appendix line was filled),
   two-line SPDX header on all 23 `.py` files rather than the 13-line appendix
   boilerplate.

   Chosen over MIT for the Section 3 patent grant, defensive termination, and
   Section 4(b) change-marking — the last of which suits a project whose value is
   claim provenance. **The grant points outward from the copyright holder, not at
   Rigetti**: no licence can reach a third party's patent, and `NOTICE` says so in
   plain language rather than letting a reader assume otherwise. Accepted cost:
   the outward grant is irrevocable.

   Made auditable, since an unlicensed new module is exactly the kind of silent
   failure this repository keeps finding: the paper's repo-facts table gained
   `Licence` and `Source files missing an SPDX header` rows, both checked by
   `_check_repo_facts` against a real `LICENSE`/`NOTICE` and a scan of every `.py`.
   Seven tests, including three negative controls — a bare file, a marker buried
   below the first block, and a declared licence with no `LICENSE` file shipped.

Done since the last revision of this list: the multi-operation packet (Phase 1b),
the prior-art pass (Lecocq is now in `docs/plan/09-roadmap-risks-prior-art.md`, along
with the Rigetti patent that supersedes it as the closest hit), the compiler
(Phase 6), the benchmark suite (Phase 8), and the paper draft (Phase 9).
