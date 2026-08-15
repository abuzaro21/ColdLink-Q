# ColdLink-Q: an assumption-explicit budget model for optically-trunked cryogenic quantum control, and where it stops working

**Draft v1. Not submitted. No hardware was measured.**

Every quantitative claim below is produced by a script in this repository and
carries a pointer to the artifact that emitted it. Numbers were regenerated on
2026-08-14 by `examples/run_benchmarks.py`, with the whole test suite passing
(counts in section 3).

**This draft is machine-audited against the code.** `run_benchmarks.py`
regenerates every artifact and then parses the tables below, comparing every
numeric cell in them against a freshly computed value. It exits non-zero on any
disagreement, and
`tests/test_benchmarks.py` deliberately corrupts this file five ways to prove the
audit can fail. A number in this paper that no longer matches the model is a
build failure, not something a reader has to catch.

---

## Abstract

Scaling superconducting quantum processors past a few hundred qubits is limited
in part by the classical control interface: coaxial line count, room-temperature
penetrations, heat load, and EMI. A recurring proposal is to replace the coax
bundle with a digital optical trunk terminating in a controller at the 4 K stage.

We set out to design that architecture and instead found it granted: US
12,079,690 B2 (Rigetti, priority 2019, granted 2024) claims the optical
transmission line, network-packet framing, WDM onto a single fibre, and the
in-cryostat controller. We therefore make no architectural novelty claim.

What we contribute is the part the patent does not: an open, assumption-explicit
budget model that can return *infeasible*, and does. Under literature-anchored
per-block power and a conventional 1.5 W 4 K stage, the architecture's 4 K power
budget is exhausted at **17 qubits**. Stacking every favourable assumption
simultaneously — optimistic per-block power, 32-way command batching, and the
largest 4 K cooling capacity any vendor publicly specifies (3.6 W) — raises this
to **1959 qubits**. Cooling binds in every scenario at every size we tested; the
optical feedthrough count never becomes the limit. At scale the dominant power
term is SerDes data movement, not waveform synthesis, which inverts the usual
design intuition.

We also report a falsifiable disagreement with published work. Liu & Huang
(arXiv:2606.10114) keep waveform memory at room temperature, arguing it is the
lower-power choice; ColdLink-Q caches at 4 K. Under our model, caching at 4 K
wins at every size tested (278.6 mW vs 1167.2 mW at 256 qubits). The deciding
constant is 4 K SRAM power per KB, which nobody publishes on its own, so we
report a break-even against a measured upper bound rather than a verdict: a
32 KB SRAM in a 14 nm FinFET AWG at 4 K bounds it at **≤ 0.5 mW/KB**, and the
break-even is 0.918 mW/KB. The verdict survives real silicon by about **1.8x** —
a far smaller margin than it appears against our own assumption.

---

## 1. Problem

The classical-to-quantum interface imposes four coupled costs that grow with
qubit count:

1. **Line count.** Per-qubit drive, flux, and readout lines multiply room-temperature
   feedthroughs.
2. **Heat.** Every line conducts heat down the temperature gradient into stages
   with watt- and microwatt-class budgets.
3. **EMI and crosstalk.** Dense analogue bundles couple.
4. **Routing congestion.** Shared control and readout lines create scheduling
   conflicts that a compiler must resolve.

An optical digital trunk plus a 4 K controller addresses (1)-(3) directly and
moves (4) into software. That is the architecture examined here.

## 2. What is not novel, stated up front

A prior-art pass on 2026-08-14 (full evidence with per-figure `[FETCHED]` /
`[SNIPPET]` labels in `prior-art-and-datasheets.md`) found:

| Prior work | What it already covers |
|---|---|
| **US 12,079,690 B2**, Rigetti, priority 2019-01-25, granted 2024-09-03 | Verbatim from the claims: an optical transmission line connecting an external control module to one inside the vacuum chamber; transmitting *network packets*; WDM de-multiplexing of digital control signals on a single optical line; an in-cryostat controller producing digital control signals and processing readout. This is the whole of our "core architecture" |
| Lecocq et al., *Nature* **591**, 575-579 (2021) | Control and readout of a superconducting qubit over a photonic link, demonstrated in hardware |
| QIsim (ISCA 2023, open source, MIT) | An open QCI simulation framework: 4 K device model, gate-error model, timing simulator, workload-level error simulator. Covers CMOS and SFQ, nodes 45/22/14/7 nm — **and a photonic link**. It is the more capable tool and it occupies this niche. Delta stated in §2.1 |
| Intel Horse Ridge I/II and successors | Cryo-CMOS control ASICs are established practice, not a gap |

**Consequence for this paper.** We claim no novelty in the architecture, the
optical link, the packet framing, or the idea of a 4 K controller. The
contribution is a model, its assumption ledger, and two falsifications it
produced.

### 2.1 Delta against QIsim

The row above is the one that most threatens this paper, so it gets its own
section. QIsim (Min, Kim, Choi, Byun, Tanaka, Inoue, Kim; ISCA 2023,
DOI 10.1145/3579371.3589036, MIT-licensed at `github.com/SNU-HPCS/QIsim`) is an
open-source simulation framework for exactly this problem. Its abstract states
the goal as evaluating "various QCI design choices" against "complex scalability
trade-offs regarding operating temperatures, device and wire technologies, and
microarchitecture designs".

**Evidence basis for this comparison, stated first.** We read QIsim's repository
README and the published abstract. **We did not read the paper body and we did
not run the tool.** Every statement below about what QIsim contains is sourced
from its README; every statement about what it does *not* contain is therefore a
statement about what the README does not describe, which is weaker and is
written as such. A reader who has run QIsim is better placed than we are, and a
correction here is welcome as an issue.

**QIsim is the more capable tool, and on most axes it is not close.** Per its
README it carries four submodels — a 4 K device model, a gate-error model, a
timing simulator, and a workload-level error simulator for NISQ and FTQC
workloads. It models 1Q, 2Q and readout error, consumes T1/T2 coherence
parameters, spans technology nodes 45/22/14/7 nm, and covers both CMOS and SFQ
control interfaces. Nothing in this repository does any of that, and nothing
here should be read as suggesting otherwise.

**It also already covers the optical link.** The README lists supported
interfaces as "300K QCIs with the coaxial cable, (2) microstrip, and (3)
photonic link, (4) 4K CMOS-based QCI, and (5) 4K SFQ-based QCI". The photonic
link is in scope for QIsim. This is a larger overlap than our own prior-art pass
recorded, and it removes any remaining version of a "no open tool models the
optical trunk" claim.

Against that, the honest differences:

| Dimension | QIsim (ISCA 2023) | ColdLink-Q |
|---|---|---|
| Object modelled | The control interface as a device: microarchitecture, gate error, workload execution | The control interface as a wire: packet format, framing overhead, and what the resulting bit rate costs at 4 K |
| Wire format | Not described in the README | Measured from a working encoder — 28 B header, 16 B tag, 8 B batch op record, emitted not estimated |
| Compiler path | Not described in the README | Gate list to layered schedule to macro cache to packets, executed on the simulator and checked against intent |
| Can it return infeasible | Not stated in the README | Yes, and does — this is the paper's primary result |
| Assumption ledger | Not described in the README | Every constant tagged `measured` / `literature` / `vendor` / `assumption`, machine-audited |
| Cost to run | Python 3.8 plus protobuf, boost, cython, numpy, pandas, ray, qiskit, qutip, Quanlse, SupermarQ, Yosys, JoSIM — and **Design Compiler Ultra**, a commercial EDA licence | `python examples/run_benchmarks.py`. Standard library only |
| Licence | MIT | Apache-2.0 |

Two of those deserve comment rather than a table cell.

**The dependency delta is the substantive one.** A synthesis-backed device model
is more accurate than an analytical budget and should be preferred where it can
be run. It cannot always be run: Design Compiler Ultra is a commercial licence
that a student, an independent researcher, or a reviewer checking a number in
this paper will typically not have. The contribution claimed here is not "a
better model than QIsim" — it is a model whose every result can be reproduced
and disputed by anyone with a Python interpreter, in seconds. Those are
different goods, and the second one is the only one this project can offer.

**QIsim's own README names a limitation that is this project's whole subject:**
"Note that our 4K CMOS model does not yet provide the easy interface to change
the QCI microarchitecture." ColdLink-Q is built around changing one constant and
re-running — `sensitivity_analysis` exists to report which constants decide a
verdict, and the break-even in §6 is that idea applied to a single unpublished
number. We do not know whether that limitation still holds in a later version.

**What the delta is not.** It is not novelty. QIsim occupies this niche, it got
here first, it is peer-reviewed, and it is more thorough. If a reader takes one
thing from this section it should be that a serious cryogenic control study
should start with QIsim and use this repository for the protocol and
wire-overhead layer QIsim's README does not describe — or to check a single
assumption cheaply before committing to a full device-level run.

## 3. What we built

| Property | Value |
|---|---:|
| Source modules | 10 |
| Tests | 258 |
| Third-party dependencies | 0 |
| Source files missing an SPDX header | 0 |
| Licence | Apache-2.0 |

Those figures are audited too, for the same reason as everything else: "no
dependencies" is a claim, and a claim that nothing checks is a hope. The licence
row is checked against an actual `LICENSE` file carrying the Apache 2.0 text and
a `NOTICE`; the SPDX row is checked by scanning every `.py` in the project, since
a module added without a header is silently unlicensed and nothing else would
notice.

| Module | Role |
|---|---|
| `protocol.py` | OPQCP binary packet encode/decode, CRC32C, truncated HMAC-SHA256, replay window, late-packet validation, `RUN_BATCH` multi-operation packet |
| `simulator.py` | Deterministic discrete-event kernel: warm controller, optical link, 4 K router, per-packet safety check and execution |
| `thermal.py` | Line inventory and passive-conduction proxy, baseline vs proposed |
| `budget.py` | Link bandwidth budget and 4 K active-power budget — the two models that can return `feasible = false` |
| `waveform.py` | 4 K router resource model: generator capacity, guard bands, detuning-dependent crosstalk, finite macro cache |
| `compiler.py` | Gate list to layered schedule to macro cache to OPQCP packets, executed on the real simulator and checked against intent |
| `readout.py` | Statistical model of IQ discrimination, drift, and a bounded calibration loop. No qubit state and no resonator: two labelled Gaussian clouds, a decision rule, and what happens to it when they move |
| `faults.py` | Fault-injection sweep across six axes and the config-driven scenarios A-D. Reports a breaking point only where the axis is monotone, and `None` - not the range end - where nothing broke |
| `benchmarks.py` | One-command regeneration of every artifact, plus the cell-by-cell audit of this paper against the model |
| `report.py` | Static self-contained HTML run report rendered from the artifacts, including a section naming the views that were **not** built |

### 3.1 OPQCP wire format (measured, not assumed)

All packet sizes below are emitted by this repository's own encoder
(`measured_packet_bytes()`), not estimated:

| Field | Bytes |
|---|---:|
| Header | 28 |
| HMAC-SHA256 tag (truncated) | 16 |
| `RUN_MACRO`, unauthenticated | 57 |
| `RUN_MACRO`, authenticated | 73 |
| `MEASURE`, authenticated | 88 |
| `RUN_BATCH` operation record | 8 |
| Maximum operations per batch | 8191 |

A `RUN_BATCH` operation record is 8 bytes: kind, channel group, macro slot,
tick offset, and a **slot epoch** (see §7). The epoch reuses a previously
reserved byte, so hazard detection costs zero additional wire bytes.

## 4. The falsifier: link and power budgets

The Phase 3 routing/thermal proxy could not fail. It pinned the proposed
architecture at a constant two fibres regardless of qubit count and counted only
passive cable conduction, omitting the 4 K router's own dissipation entirely.
Its reduction factor was therefore an assumption restated as arithmetic.

`budget.py` replaces both defects:

- **Fibre count is derived** from the measured packet rate needed to sustain a
  1 µs surface-code syndrome-extraction cycle, not assumed.
- **4 K active dissipation is counted**: waveform synthesis, readout DSP,
  SerDes energy proportional to bits moved, macro-cache SRAM, and a fixed
  control overhead. The sum is compared against the 4 K stage budget after a
  thermal margin.

Every constant carries a provenance tag — `measured`, `literature`, `vendor`, or
`assumption` — and the tags are emitted in the artifact JSON.

### 4.1 Grounded constants

| Constant | Value | Provenance |
|---|---|---|
| Packet sizes | as §3.1 | **measured** (this repo's encoder) |
| `waveform_mw_per_qubit`, realistic | 23.0 mW | **literature** — Underwood et al., PRX Quantum **5**, 010326 (2024), arXiv:2302.11538: 4 K, 14 nm FinFET, full waveform generation and sequencing, two-qubit cross-resonance gate demonstrated |
| `waveform_mw_per_qubit`, optimistic | 0.25 mW | **literature, with a boundary caveat** — VLSI 2025 signal *selector*, not a synthesiser |
| `serdes_pj_per_bit`, realistic | 1.6 pJ/bit | **literature** — CO-QLink, arXiv:2511.22920, 56 Gb/s optical transceiver at 4 K |
| `serdes_pj_per_bit`, optimistic | 0.673 pJ/bit | **literature** — Yin et al., *Nature Electron.* **9**, 78-83 (2026) |
| `lane_rate_gbps` | 25.0 | **vendor-class**; 56 Gb/s demonstrated at 4 K (CO-QLink) |
| `cooling_budget_w`, conventional | 1.5 W | **vendor/literature** — 0.5-2.0 W measured-class range at the 4 K flange across real Bluefors LD/XLD configurations |
| `cooling_budget_w`, aggressive | 3.6 W | **vendor** — ProteoxLX, 2 x 1.80 W installed PTR capacity |
| `sram_mw_per_kb` | 0.05 assumed, **≤ 0.5 measured upper bound** | **literature bound** — Prathapan et al., ESSCIRC 2022, arXiv:2211.02017: a 32 KB SRAM in a 14 nm FinFET AWG operating at 4 K, digital-block power 8-16 mW. See §6 |

Two corrections came out of grounding, both against our own earlier numbers:

- **A double-count was removed.** `serdes_mw` was billed from
  `total_bps x serdes_pj_per_bit` *and* separately from per-lane optical
  receiver and transmitter terms. The only real cryogenic energy-per-bit figure
  available covers photodiode, TIA, CDR and deserialiser as one number, so the
  per-lane terms are now zero. This made the mid-range scenarios *better*.
- **The aggressive cryostat was unsupported.** It had been 20 W. No vendor
  publishes a >=20 W figure at a 4 K plate; Bluefors KIDE has nine pulse tubes
  but partitions them by function and publishes no 4 K watt figure. Corrected to
  the 3.6 W ProteoxLX nameplate, which cut the upper bound by more than half.
  This made the headline *worse*.

That a grounding pass moved one bound up and the other down is the only evidence
we can offer that it was not motivated reasoning.

### 4.2 Constants we could not ground

`macro_cache_bytes_per_qubit` (4096), `fixed_control_mw` (200 realistic / 50
optimistic), `thermal_margin` (0.5), `max_fibers` (16), `lanes_per_fiber` (8),
and every waveform-router guard band, crosstalk linewidth and cache capacity in
`waveform.py`.

`sram_mw_per_kb` **was on this list and has come off it, partially.** The value
in use (0.05 mW/KB) is still an assumption; what is now measured is an upper
bound on it. That distinction is load-bearing and §6 is written around it.

Also not found, despite searching: Intel Horse Ridge per-qubit power at any
usable measurement boundary, and any standalone mW-per-lane optical receiver
figure — the field publishes pJ/bit, which is a parameterisation mismatch rather
than a search failure.

## 5. Results

### 5.1 The architecture has a hard scaling limit

Source: `runs/phase3b_budgets/summary.md`.

| Scenario | Max feasible qubits | Limited by |
|---|---:|---|
| realistic | **17** | 4 K cooling budget |
| realistic + 32-way `RUN_BATCH` | **21** | 4 K cooling budget |
| optimistic | **260** | 4 K cooling budget |
| optimistic + 32-way `RUN_BATCH` | **783** | 4 K cooling budget |
| aggressive upper bound (every assumption favourable, 3.6 W cryostat, 32-way batching) | **1959** | 4 K cooling budget |

Each limit is a verified boundary: the model returns feasible at N and
infeasible at N+1, asserted in `test_budget.py`.

The realistic scenario allows 750 mW at 4 K (1.5 W after a 0.5 thermal margin).
Measured load against that allowance:

| Qubits | Fibres | 4 K load | Verdict |
|---:|---:|---:|---|
| 16 | 1 | 680.2 mW | pass |
| 64 | 2 | 2117.4 mW | fail |
| 256 | 8 | 7869.7 mW | fail |
| 1024 | 28 | 30878.8 mW | fail |
| 4096 | 112 | 122915.3 mW | fail |

### 5.2 Sizing the trunk honestly costs the headline number

Source: `runs/phase3b_budgets/summary.md`, `thermal.compare_architectures(n, derive_fibers=True)`.

| Qubits | RT line reduction, constant fibres | RT line reduction, fibres derived from packet rate | 4 K active power |
|---:|---:|---:|---|
| 16 | 3.0x | 3.6x | pass (680 of 750 mW) |
| 64 | 12.0x | 12.0x | fail (2117 of 750 mW) |
| 256 | 48.0x | 24.0x | fail (7870 of 750 mW) |
| 1024 | 192.0x | 36.0x | fail (30879 of 750 mW) |

The master plan's acceptance target was a >=10x reduction in room-temperature
penetrations. That target is met on the line-count axis at 64 qubits and above
even after honest fibre sizing — but at every one of those sizes the 4 K power
budget fails. **The wire-count win is real and the thermal win is not**, and a
model that reports only the first is the defect described in §4.

### 5.3 Batching, and where it saturates

`RUN_BATCH` packs up to 8191 operations into one authenticated frame. Because
SerDes power scales with bits moved, this is a power lever as well as a
bandwidth lever. Measured at 256 qubits under optimistic power:

| ops/packet | frame bytes | bytes/op | downlink | vs raw streaming | fibres | scaling limit |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 73 | 76.00 | 778.24 Gb/s | 9.2x | 8 | 260 |
| 4 | 84 | 21.00 | 215.04 Gb/s | 32.8x | 3 | 583 |
| 16 | 180 | 11.25 | 115.20 Gb/s | 60.5x | 2 | 745 |
| 32 | 308 | 9.625 | 98.56 Gb/s | 70.4x | 2 | 783 |
| 128 | 1076 | 8.406 | 86.08 Gb/s | 80.2x | 1 | 813 |

Two findings here contradict the design narrative we started with.

**Macro caching alone is worth about 9x, not orders of magnitude.** With one
packet per operation — which is what the original protocol specified — 256
qubits still needs 778 Gb/s of downlink. The order-of-magnitude win comes from
*batching*, not from caching.

**The gain saturates at 80.2x**, bounded by the 8-byte operation record. Past
about 32 operations per packet the batch buys little while the latency of
filling it keeps growing.

Raw-sample streaming from 300 K, for contrast: 0.448 Tb/s at 16 qubits,
7.168 Tb/s at 256, 114.688 Tb/s at 4096.

### 5.4 Which assumption decides the answer

One parameter perturbed at a time from the realistic baseline (limit 17):

| Parameter | Factor | Perturbed limit | Gain |
|---|---:|---:|---:|
| `cooling_budget_w` | x10 | 243 | 14.29x |
| `waveform_mw_per_qubit` | x0.1 | 58 | 3.41x |
| `fixed_control_mw` | x0.1 | 24 | 1.41x |
| `serdes_pj_per_bit` | x0.1 | 21 | 1.24x |
| `ops_per_packet` | x16 | 21 | 1.24x |
| `sram_mw_per_kb` | x0.1 | 18 | 1.06x |
| `lane_rate_gbps` | x10 | 17 | 1.00x |
| `max_fibers` | x10 | 17 | 1.00x |

Optical link capacity is **inert**. Ten times the lane rate and ten times the
fibre count change nothing, because cooling binds first. The two constants that
decide the verdict are the cryostat and the per-qubit synthesis power.

This table understates coupled effects — single-parameter perturbation at a
fixed-overhead-dominated operating point cannot see them. That is why the
aggressive scenario, which moves everything at once, exists.

## 6. The cache-placement disagreement

Liu & Huang (arXiv:2606.10114, June 2026) build a 4 K photonic/CMOS controller
and deliberately keep waveform memory at **room temperature**, arguing that is
the lower-power choice. ColdLink-Q caches macros at 4 K. Both cannot be right.

Under this model's assumptions, with 32-way batching and optimistic power:

| Qubits | 4 K cache: SRAM / SerDes / total | 300 K memory: SerDes / total | Winner | SRAM break-even |
|---:|---|---|---|---:|
| 16 | 3.2 / 4.8 / **64.8 mW** | 63.4 / 120.2 mW | cache at 4 K | 0.9156 mW/KB |
| 64 | 12.8 / 17.1 / **107.1 mW** | 252.1 / 329.3 mW | cache at 4 K | 0.9178 mW/KB |
| 256 | 51.2 / 68.6 / **278.6 mW** | 1008.4 / 1167.2 mW | cache at 4 K | 0.9178 mW/KB |
| 1024 | 204.8 / 274.3 / **964.3 mW** | 4033.6 / 4518.8 mW | cache at 4 K | 0.9178 mW/KB |

**The break-even column is the result, not the winner column**, and it now has a
measured figure to sit against.

`sram_mw_per_kb` is assumed at 0.05 mW/KB. Against that assumption the
break-even looks like an 18x margin, which is a meaningless number: it is the
ratio between a break-even and an invented constant. The defensible comparison is
against silicon.

Prathapan et al. (ESSCIRC 2022, arXiv:2211.02017) built a 14 nm bulk FinFET RF
arbitrary waveform generator containing a **32 KB SRAM**, operational at 4 K,
and report its power split as total 40-140 mW, analog 32-54 mW, **digital
8-16 mW**. Taking the worst case, 16 mW across 32 KB gives **0.5 mW/KB** — and
that is an upper bound three times over:

1. the 8-16 mW "digital" figure covers the controller state machine, the datapath
   logic and a 32:4 serializer *as well as* the SRAM, so SRAM alone is strictly
   less;
2. it is measured with the SRAM clocked at the DAC sampling rate, which the paper
   sweeps past 14 GHz — a macro cache is read once per pulse, not once per sample;
3. 16 mW is the top of the reported range, 8 mW the bottom.

**The break-even (0.918 mW/KB) sits above that bound at every size tested.** So
the placement verdict does not depend on the assumed value being right, only on
it being below a number real 14 nm silicon already beats. The honest margin is
**about 1.8x against measured hardware**, not 18x. That is a much smaller claim
than the assumption-relative one, and it is the one that survives.

It is still a bound and not a measurement of the thing itself: nobody has
published SRAM-only power at 4 K separated from the logic around it, and a real
figure would settle §6 outright rather than bounding it.

The comparison is verified able to reach the *other* answer: setting
`sram_mw_per_kb = 5.0` flips the verdict to `memory_at_300k`, asserted as a
test. A model that returns the same answer for every input is asserting a
position, not settling a disagreement.

**Scope.** This compares two placement *strategies* under ColdLink-Q's protocol
and assumptions. It does not evaluate Liu & Huang's actual chip.

## 7. A protocol hazard found by building the compiler

A `RUN_BATCH` operation names a macro cache **slot**, not a macro. The 4 K router
checked only that the slot was non-empty. A compiler under cache pressure can
therefore evict a slot that its own still-open batch references, and the router
will happily execute whatever now occupies that slot.

Measured end to end on a two-round syndrome circuit compiled with a 2-entry cache
(`runs/phase6_compiler/summary.md`):

| | cache hazards | batches split | executed packets | router blocked | executed as intended |
|---|---:|---:|---:|---:|---|
| guarded | 0 | 19 | 20 | 0 | **True** |
| unguarded | 30 | 0 | 5 | 30 | **False** |

In the original form of this bug the unguarded run executed **30 wrong pulses
with every router counter reporting success** — `packets_executed` clean,
`batch_ops_blocked` zero. A silent wrong-pulse execution is the worst possible
failure mode for a control protocol, because nothing downstream can distinguish
it from a correct run.

The fix is an 8-bit **slot epoch** carried in each operation record, incremented
on every slot rewrite. The router refuses an operation whose epoch does not match
the slot's. The epoch occupies a byte that was already reserved, so detection
costs nothing on the wire. Post-fix, the same unguarded run produces 30 explicit
refusals instead of 30 silent misfires.

The compiler's own defence is different and complementary: it splits a batch
rather than evicting a slot the batch still references (19 splits above, zero
hazards).

## 8. Other measured results

**Simulator (`runs/phase2_demo/`).** 5 packets sent, 5 accepted, 5 executed,
0 missed deadlines, 0 CRC / auth / replay errors. Latency p50 = p95 = p99 = 51
ticks. Deterministic: the same seed produces the same trace.

**Waveform router (`runs/phase4_waveform_router/`).** Three schedules checked
against a resource model with generator capacity, same-line guard bands,
detuning-dependent crosstalk, and a finite macro cache. The valid schedule is
clean; the invalid schedule produces 7 hard and 2 soft conflicts with named
causes. A third schedule that the *legacy* model reports as completely clean is
correctly flagged by the current model with one soft cross-line proximity
conflict and one advisory cache overflow. The before/after column is measured
in-process by re-running with the new checks disabled, not remembered.

**Compiler (`runs/phase6_compiler/`).**

| Circuit | Gates | Layers | Makespan (ticks) | Packets | Wire bytes | Cache hit rate | Executed as intended |
|---|---:|---:|---:|---:|---:|---:|---|
| `small_demo_4q` | 10 | 4 | 2456 | 12 | 1908 | 0.00 | True |
| `ghz_16q` | 32 | 17 | 12280 | 35 | 6088 | 0.00 | True |
| `syndrome_4_rounds` | 80 | 22 | 7592 | 22 | 3709 | 0.80 | True |

Batching the same `ghz_16q` circuit at 32 operations per packet shrinks the
packets `RUN_BATCH` actually replaces by **7.72x**, but total wire bytes by only
**1.32x** — because `LOAD_MACRO` traffic dominates and batching does not shrink
it. Reporting only the 7.72x would be the same class of error as §5.2.

## 8.5 Fault injection: where this model stops working

Doc 08's Scenario D asks the pipeline to "discover when the architecture fails".
Six axes are swept from a healthy control point, five seeds per point, and a
point counts as passing only if **every** seed passes.

| Axis | Criterion | Last passing | Breaks at |
|---|---|---:|---:|
| `jitter_ticks` | every sent packet is executed | 40 | 80 |
| `packet_error_rate` | every sent packet is executed | 0 | 0.01 |
| `router_queue_depth` | no packet rejected for queue overflow | 168 | 128 |
| `crosstalk_scale` | the Phase 4 schedule remains valid | 3 | 3.5 |
| `drift_scale` | calibration reports nominal or recovered | 1 | 1.5 |
| `readout_snr_scale` | assignment fidelity at or above 0.95 | 0.8 | 0.6 |

All six axes are monotone, so each threshold is a real crossing rather than an
artefact of where the grid landed. Three reporting rules make the table mean
what it appears to mean: a breaking point is reported **only** for a monotone
axis; an axis that never fails reports `None`, never its range end; and the pass
criterion is fixed beside each axis in code before the sweep runs, so it cannot
be chosen after seeing the curve.

**Two of these numbers are properties of the workload, not of the
architecture.** `router_queue_depth` measures how much ingress buffering this
traffic pattern needs - the workload sends packets 10 ticks apart with
execute_ticks 60 apart, so peak in-flight is about 0.84x the packet count, and a
different send-to-execute ratio moves the threshold directly. And
`packet_error_rate` breaks at the smallest rate the stream can express: with 200
packets, 1% means two lost packets, and the criterion is that *every* packet
executes. That criterion is deliberately unforgiving; a system with
retransmission would not be judged this way.

**Two bugs in the sweep were caught by its own guards, and both looked like
results.** `crosstalk_scale` first reported no failure at any multiplier up to
1000x. That reads as a robustness finding and was not one: the swept schedule
drove Q0/Q3/Q6 while the coupling matrix contains only neighbour pairs, so the
parameter was never consulted. Separately, the queue-depth grid originally
topped out at 64, below the 168 this workload requires, so every point failed
and the axis measured nothing - the sweep reported "the control point itself
fails the criterion", which is how the mis-sizing surfaced. An axis that cannot
fail because nothing reads it, and an axis where nothing can pass, are both
indistinguishable from real results in a table of thresholds. They are now
covered by a test asserting every axis moves its own metric somewhere in range.

**This sweeps the model.** A breaking point here is where this repository's
assumptions stop meeting a criterion this repository chose, at the grid
resolution tested, over five seeds. It is not a hardware tolerance, and an axis
that held was not shown to be safe - only unbroken within the range tested.

## 9. Limitations

These bound every number above.

1. **No hardware was measured.** This is an analytical budget model driven by an
   event simulator. Packet sizes are measured from our own encoder; nothing else
   is measured.
2. **The simulator does not simulate quantum mechanics.** It verifies packet
   handling, scheduling, and resource conflicts. There is no qubit state, no
   fidelity, and no decoherence anywhere in this repository.
3. **Two constants decide the headline** (§5.4) and both are stated assumptions
   about a cryostat and an ASIC. Replace them with a named part number before
   quoting any limit here.
4. **The cache-placement verdict rests on a bounded, not measured, constant**
   (§6). Its margin against real silicon is ~1.8x, not the ~18x it looks like
   against our own assumption. We report the break-even for that reason.
5. **The crosstalk model is a screening heuristic.** It ignores package modes,
   line impedance, and all calibration data. Guard bands, the detuning
   linewidth, and cache capacity are assumptions.
6. **The readout model contains no quantum measurement.** `readout.py` models
   two labelled Gaussian clouds in an IQ plane, a nearest-centroid decision rule,
   and a calibration loop. There is no qubit state, no resonator, no dispersive
   shift, no amplifier chain and no measurement back-action anywhere in it, so
   no fidelity it reports is a predicted hardware readout fidelity — each is a
   property of an assumed cloud geometry in arbitrary units. Every geometry
   constant in that module is tagged `assumption`; none is tagged `literature`.
   Its value is that the discriminator, the drift detector and the bounded
   calibration loop are engineering artefacts that can be designed and falsified
   without any quantum physics, and that its 4000x uplink compression figure
   feeds the budget as a payload-only **upper bound**. It also does not change
   the verdict in §5.1, which remains set by the 4 K cooling budget.
7. **Single-parameter sensitivity understates coupling** (§5.4).
8. **The 4 K noise firewall is unmodelled.** Whether a 4 K digital controller's
   switching noise reaches the 10 mK plane is a hardware question this
   repository does not address.

## 10. Reproduction

One command regenerates every artifact and audits this paper against it:

```bash
python examples/run_benchmarks.py
```

It exits 0 only if every checked cell agrees and all six MVP criteria from
`plan/08-validation-benchmarks.md` are met, and writes `runs/benchmarks/summary.md`
plus a generated `claims_table.md` naming anything that does not.

```bash
python -m unittest discover tests
```

Individual phases remain runnable on their own (`run_phase2_demo.py`,
`run_phase3_routing_thermal.py`, `run_phase3b_budgets.py`,
`run_phase4_waveform_router.py`, `run_phase6_compiler.py`); each calls the same
library function the suite calls, so there is one implementation per phase.

Python 3, no third-party dependencies. Each script writes machine-readable JSON
and a human-readable `summary.md` under `runs/`. Every table in this paper is a
transcription of one of those files — and the audit above is what keeps the
transcription honest.

Released under the Apache License 2.0, copyright 2026 Ibrahem Marwani
(`LICENSE`, `NOTICE`). Section 3's patent grant covers patents held by
contributors to this work; it does not reach the third-party patents in §2, and
`NOTICE` states that scoping explicitly rather than leaving a reader to infer it.

## 11. Conclusion

The architecture we set out to design is patented, and we say so. What survives
is the model.

Three things it found that the architecture's own design narrative gets wrong:

1. **Cooling binds, not bandwidth.** Optical link capacity is inert in the
   sensitivity analysis — ten times the lane rate changes nothing.
2. **Data movement dominates, not waveform synthesis**, once per-qubit synthesis
   power is optimistic. The architecture is bounded by moving bits.
3. **Macro caching alone is worth ~9x, not orders of magnitude.** Batching is
   what delivers the order of magnitude, and it saturates at 80.2x.

And one hazard the model found by being built rather than argued about: a slot
reference the router could not validate, executing wrong pulses with clean
counters, closed for zero wire cost.

The most valuable single measurement anyone could contribute to this work is
still 4 K SRAM power per KB, isolated from the logic sharing its supply. We can
bound it from published silicon; nobody has published it directly, and it decides
§6 outright with only 1.8x of room.

## References

1. US 12,079,690 B2, "Integrating a cryostat that hosts qubits with electronics
   for controlling the qubits", Rigetti and Co LLC, priority 2019-01-25,
   granted 2024-09-03.
2. F. Lecocq et al., "Control and readout of a superconducting qubit using a
   photonic link", *Nature* **591**, 575-579 (2021).
3. "Cryogenic CMOS for Qubit Control and Readout", CICC 2022,
   DOI 10.1109/CICC53496.2022.9772841. (Authors not recorded in our source; do
   not attribute without checking.)
4. D. L. Underwood et al., "Using Cryogenic CMOS Control Electronics to Enable a
   Two-Qubit Cross-Resonance Gate", *PRX Quantum* **5**, 010326 (2024),
   arXiv:2302.11538 — 4 K 14 nm FinFET controller, 23 mW/qubit, full waveform
   synthesis.
5. CO-QLink, arXiv:2511.22920 — 56 Gb/s cryogenic optical transceiver at 4 K,
   1.6 pJ/bit.
6. B. Yin et al., "A fully packaged cryogenic optical transmitter directly
   interfaced with a superconducting chip", *Nature Electronics* **9**, 78-83
   (2026), DOI 10.1038/s41928-025-01505-z — 673 fJ/bit at 4 K.
7. "0.25 mW/qubit ... Cryogenic CMOS Microwave Signal Selector ...", VLSI 2025,
   DOI 10.23919/VLSITechnologyandCir65189.2025.11075187.
8. "A 6-to-8 GHz 0.17 mW/Qubit Cryo-CMOS Receiver ...", ISSCC 2021,
   DOI 10.1109/ISSCC42613.2021.9365848.
9. D. Min, J. Kim, J. Choi, I. Byun, M. Tanaka, K. Inoue, J. Kim, "QIsim:
   Architecting 10+K Qubit QC Interfaces Toward Quantum Supremacy", ISCA
   2023, DOI 10.1145/3579371.3589036. Open source (MIT) at
   `github.com/SNU-HPCS/QIsim`. Abstract and repository README read; paper
   body not read and the tool not run — see §2.1.
10. Liu & Huang, arXiv:2606.10114 (June 2026) — 4 K photonic/CMOS controller
    with room-temperature waveform memory.
11. S. Kawabata, "Integration and Resource Estimation of Cryoelectronics for
    Superconducting Fault-Tolerant Quantum Computers", arXiv:2601.03922v2
    (2026) — "at most a few W near 4 K" for conventional systems.
    Also: J. C. Bardin et al., "Design and Characterization of a 28-nm
    Bulk-CMOS Cryogenic Quantum Controller Dissipating Less Than 2 mW at 3 K",
    *IEEE JSSC* **54**(11), 3043-3060 (2019), DOI 10.1109/JSSC.2019.2937234 —
    the low end of the per-qubit control power range, at a narrower functional
    boundary than reference 4.
12. Quasiparticle Poisoning of Superconducting Qubits from Resonant Absorption
    of Pair-breaking Photons, arXiv:2203.06577.
13. M. Prathapan, P. Mueller, C. Menolfi, M. Braendli, M. Kossel,
    P. A. Francese, D. Heim, M. V. Oropallo, A. Ruffino, C. Zota, T. Morf,
    "A cryogenic SRAM based arbitrary waveform generator in 14 nm for spin qubit
    control", ESSCIRC 2022, pp. 57-60, arXiv:2211.02017 — 32 KB SRAM at 4 K,
    digital block 8-16 mW; the upper bound behind §6.

Citation details for references 2-12 are recorded with per-figure
`[FETCHED]` / `[SNIPPET]` / `[ABSTRACT-ONLY]` labels in
`prior-art-and-datasheets.md`. Reference 1 was verified by fetching the patent
text directly; the claim language quoted in §2 is verbatim.
