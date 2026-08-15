# Prior Art and Datasheet Research for ColdLink-Q

Research pass date: **2026-08-14**. Method: `WebSearch` + `WebFetch` only. No hardware was
measured and no simulation was run for this document.

## How to read the evidence labels

Every figure below carries one of these labels. They are not decoration — the difference
between them decides whether a number may enter `budget.py` as `literature`/`vendor` or must
stay `assumption`.

| Label | Meaning |
|---|---|
| **[FETCHED]** | I retrieved the actual page/paper and the number appears in the extracted text. |
| **[FETCHED-VERBATIM]** | As above, and I additionally requested and received a verbatim quote of the sentence containing the number. Highest confidence available here. |
| **[SNIPPET]** | Seen only in a search-result summary. The citation may be right and the number may be right, but I did not open the source. **Do not put a [SNIPPET] number into `budget.py` without opening the source first.** |
| **[ABSTRACT-ONLY]** | Source is paywalled or PDF-extraction failed; I have the abstract/metadata but not the body. |
| **[NOT FOUND]** | Searched, did not find. Recorded so the gap stays visible. |

A general caveat on everything marked [FETCHED] but not [FETCHED-VERBATIM]: the fetch tool
summarises. It has been asked not to invent numbers and its outputs were internally consistent
across repeated queries, but a paraphrased number is weaker evidence than a quoted one.

---

## Summary table

| `budget.py` parameter | current value | current provenance | researched value | new provenance | source |
|---|---|---|---|---|---|
| `cooling_budget_w` | 1.5 | vendor (comment) | **0.5–2.0 W** measured-class range at the 4 K flange across real Bluefors LD/XLD configs; **~2.7–3.6 W** installed PTR capacity on ProteoxLX; **"at most a few W near 4 K"** for XLD1000sl | literature + vendor | Bluefors product news [FETCHED]; Oxford/QD ProteoxLX spec [FETCHED]; Kawabata arXiv:2601.03922 [FETCHED-VERBATIM] |
| `cooling_budget_w` (aggressive scenario = 20.0) | 20.0 | assumption | **not found.** No vendor publishes a ≥20 W 4 K-plate figure. Bluefors KIDE has 9 pulse tubes but publishes **no watt figure at 4 K** | still assumption | Bluefors KIDE page [FETCHED] |
| `waveform_mw_per_qubit` (realistic) | 20.0 | assumption | **23 mW/qubit**, measured, 4 K, 14 nm FinFET, full waveform generation + sequencing, two-qubit CR gate demonstrated | **literature** | Underwood et al., PRX Quantum 5, 010326 (2024), arXiv:2302.11538 [FETCHED, abstract verbatim] |
| `waveform_mw_per_qubit` (optimistic = 0.25) | 0.25 | literature | **confirmed as a selector, not a synthesiser.** The paper's own framing is extracting a tone from a multi-tone signal | literature (caveat is correct and should be kept) | VLSI 2025, DOI 10.23919/VLSITechnologyandCir65189.2025.11075187 [SNIPPET] |
| `readout_dsp_mw_per_lane` (realistic = 15.0) | 15.0 | assumption | **10–40 mW** for "representative on-chip readout blocks" in the Horse Ridge II 4 K characterisation | literature (weak — see §2.4) | Kawabata arXiv:2601.03922 [FETCHED-VERBATIM] |
| `readout_dsp_mw_per_lane` (optimistic = 1.4) | 1.4 | literature (0.17 × 8) | **0.17 mW/qubit is a receiver front-end, not demod+classification DSP.** Boundary mismatch — see §2.4 | literature, but re-label the boundary | ISSCC 2021, DOI 10.1109/ISSCC42613.2021.9365848 [SNIPPET] |
| `optical_rx_mw_per_lane` (30.0) | 30.0 | vendor-class | **not found as a standalone mW figure.** Nearest real anchor: CO-QLink 4 K optical TRX, 56 Gb/s at **1.6 pJ/bit** ⇒ ~90 mW for a whole 56 Gb/s transceiver (TX+RX, derived) | literature-derived, see §3.3 | CO-QLink arXiv:2511.22920 [FETCHED] |
| `optical_tx_mw_per_lane` (50.0) | 50.0 | assumption | **673 fJ/bit at 4 K** for a packaged cryogenic optical transmitter driven directly by a superconducting chip | literature (rate-dependent, not a per-lane mW) | Yin et al., Nature Electron. 9, 78–83 (2026), DOI 10.1038/s41928-025-01505-z [SNIPPET] |
| `serdes_pj_per_bit` (realistic = 5.0) | 5.0 | assumption | **1.6 pJ/bit** measured-class for a 4 K 56 Gb/s optical transceiver; **0.673 pJ/bit** for a 4 K optical TX link | literature | CO-QLink [FETCHED]; Yin et al. [SNIPPET] |
| `serdes_pj_per_bit` (optimistic = 1.0) | 1.0 | assumption | **plausible-to-conservative** against the two figures above | literature | as above |
| `lane_rate_gbps` (25.0) | 25.0 | vendor-class | **56 Gb/s demonstrated at 4 K** on a single optical link | literature | CO-QLink arXiv:2511.22920 [FETCHED] |
| `lanes_per_fiber` (8) | 8 | vendor-class | **not found** for a cryogenic WDM link. WDM into a cryostat is claimed in a granted patent but no channel count was retrieved | still assumption | US12079690B2 [FETCHED-VERBATIM] |
| `max_fibers` (16) | 16 | assumption | **not found.** No vendor feedthrough count for optical fibres retrieved | still assumption | — |
| `sram_mw_per_kb` (0.05) | 0.05 | assumption | **≤ 0.5 mW/KB** upper bound: 32 KB SRAM in a 14 nm FinFET AWG at 4 K, digital block 8-16 mW. No SRAM-only figure exists | **literature upper bound** (value still assumption) | Prathapan et al., ESSCIRC 2022, arXiv:2211.02017 [FETCHED, Table II + §II verbatim] |
| `fixed_control_mw` (200 / 50) | 200 / 50 | assumption | **not found** as a separable figure in any source | still assumption | — |
| `macro_cache_bytes_per_qubit` (4096) | 4096 | assumption | **not found.** Nearest real datapoints: 20 KB waveform SRAM total in one instruction-driven controller; 16 stored envelope types in Bardin's 28 nm chip | still assumption, but see §5.3 | [SNIPPET] |
| `syndrome_cycle_ns` (1000) | 1000 | literature | **not re-verified this pass** | unchanged | — |
| `thermal_margin` (0.50) | 0.50 | assumption | **not found** | still assumption | — |

---

## 1. 4 K stage cooling capacity of real dilution refrigerators

### 1.1 What the sources actually say

**Bluefors** — from the "New Products: Enhanced Cooling, High-Density Flex Wiring, and LD450sl"
product-news page [FETCHED], all four figures are quoted as available cooling power **at the
4 K flange**, each at a stated flange temperature:

| System | Pulse-tube configuration | Cooling power at 4 K flange | Flange temperature |
|---|---|---|---|
| LD450 | PT310-RM | ~500 mW | 3 K |
| LD450 | PT425-RM | ~1500 mW | 5 K |
| XLD1000sl | PT425-RM + PT310-RM | ~700 mW | 3 K |
| XLD1000sl | 2 × PT425-RM | ~2000 mW | 4.5 K |

Source: <https://bluefors.com/news/new-products-enhanced-cooling-high-density-flex-wiring-and-ld400sl/>

**Note the strong temperature dependence, which is the single most important thing in this
section.** The same XLD1000sl chassis reports 700 mW if you insist on a 3 K flange and 2000 mW
if you let it sit at 4.5 K. A budget model that says "1.5 W at 4 K" without naming the flange
temperature is under-specified. `budget.py` currently does not name one.

The separate Bluefors "Increased Cooling Power Specifications" page [FETCHED] gives **only mK
figures** (LD350 >350 µW at 100 mK / >12 µW at 20 mK; LD450 and XLD450sl >450 µW at 100 mK /
>14 µW at 20 mK) and **no 4 K figure at all**.
Source: <https://bluefors.com/news/increased-cooling-power-specifications-for-bluefors-dilution-refrigerators/>

**Bluefors KIDE** [FETCHED] — the large-scale platform. It publishes >90 µW at 20 mK and
>3000 µW at 100 mK (each "divided across 3 sections"), and states it has **9 pulse tube
cryocoolers with functional separation** (operational cooling / customer payload cooling /
shield cooling). **It publishes no watt figure at the 4 K stage.** The page's own wording is
"high cooling capacity above 4 K", which is not a number.
Source: <https://bluefors.com/products/kide-cryogenic-platform/>

**Oxford Instruments / Quantum Design ProteoxLX** [FETCHED] — spec page gives:
- Base temperature < 7 mK; > 25 µW at 20 mK; > 850 µW at 100 mK
- **"PTR Options: 2 × 1.35 W, 1.50 W or 1.80 W"** — i.e. installed second-stage pulse-tube
  capacity between **2.7 W and 3.6 W total**
- Qualitative: "twin Pulse Tube Refrigerators (PTR) allows for several watts of dissipation at
  the 4 K plate"

Source: <https://qd-oxford.com/products/proteoxLX.html>

A search snippet from Oxford's own marketing claimed "more than 4 W of power can be applied to
the system without impacting the operation of the dilution refrigerator" [SNIPPET] — **I could
not verify this**; the blog URL 301-redirects to the QD Oxford homepage and the number does not
appear on the spec page I did fetch. **Do not use the 4 W figure.**

**Cryomech pulse tubes** (the underlying components) [SNIPPET, not fetched]: PT415 = 1.5 W at
4.2 K; PT420 = 2 W at 4.2 K; PT425 = 2.5 W at 4.2 K (and 55 W at 45 K on the first stage).
These are consistent with the ProteoxLX "2 × 1.35/1.50/1.80 W" line and with the Bluefors
numbers once flange-temperature derating is accounted for, which is mild corroboration.

**Independent literature cross-check** [FETCHED-VERBATIM] — Kawabata's 2026 review states:

> "In conventional dilution refrigerators such as Bluefors XLD1000sl, optimized for present-day
> superconducting quantum computer experiments, the available cooling power is typically on the
> order of a few tens of µW at 10–20 mK, around the mW level near 100 mK, and at most a few W
> near 4 K."

Source: Shiro Kawabata, *Integration and Resource Estimation of Cryoelectronics for
Superconducting Fault-Tolerant Quantum Computers*, arXiv:2601.03922v2 (2026).
<https://arxiv.org/abs/2601.03922>

And Joshi & Moazeni, in the closest published analogue to this project's own budget model,
assume exactly [FETCHED-VERBATIM]:

> "the stringent cooling power constraint in cryogenic fridges (1.5 W at the 4 K stage)"

referring to "An example dilution fridge (Bluefors XLD DR)". Source: arXiv:2210.15756 /
*J. Lightwave Technol.* **42**(1), 166–175 (2024).

### 1.2 Verdict against `budget.py`

`cooling_budget_w = 1.5` is **defensible and now literature-anchored** — a published peer-reviewed
paper doing the same class of analysis picked the same number for the same fridge family. It is
in the middle of the real vendor range (0.5–2.0 W depending on config and flange temperature).
It should be re-labelled from bare `vendor` to `literature (Joshi & Moazeni 2024) + vendor
(Bluefors XLD1000sl configurations)`, with the flange temperature stated.

`cooling_budget_w = 20.0` in `aggressive_scenario()` is **not supported by anything I found**.
The largest single defensible number is ~3.6 W of installed PTR capacity (ProteoxLX, 2 × 1.80 W),
and even that is nameplate cryocooler capacity, not budget available to a payload. KIDE has 9
pulse tubes but explicitly partitions them by function and publishes no 4 K watt figure, so it
cannot be used to justify 20 W either. **Direction of error: the aggressive scenario is
optimistic by roughly 5–10×** on this single parameter, and since `find_scaling_limit` is
approximately linear in `cooling_budget_w` in the fixed-overhead-dominated regime, the aggressive
upper bound's qubit count is inflated by a similar factor. This is the most consequential finding
in this document.

---

## 2. Cryo-CMOS qubit control ASIC power per qubit

This section is deliberately organised by **measurement boundary**, because conflating the three
categories is the specific error the model is trying to avoid, and the literature does conflate
them freely.

### 2.1 (a) Full arbitrary-waveform synthesis — the number that matters for `waveform_mw_per_qubit`

**Underwood et al. — 23 mW per qubit. This is the best available anchor and it is a real
measurement on real transmons.** [FETCHED, abstract quoted verbatim]

> "A CMOS-based application specific integrated circuit (ASIC) fabricated in 14nm FinFET
> technology was used to generate and sequence qubit control waveforms and demonstrate a
> two-qubit cross resonance gate between fixed frequency transmons. The controller was thermally
> anchored to the T = 4K stage of a dilution refrigerator and the measured power was 23 mW per
> qubit under active control."

- **Boundary**: full waveform generation *and* sequencing, on-chip RF AWG with current-mode
  single-sideband I/Q upconversion. Output 4.5–5.5 GHz, max −18 dBm.
- **Qubit type**: fixed-frequency transmons — the same class ColdLink-Q targets.
- **Temperature**: 4 K. Correct stage.
- **Caveat**: "under active control". A qubit not currently being driven presumably costs less;
  the paper does not (in the abstract) give an idle figure. For a surface-code duty cycle where
  every qubit is driven every round, "active" is the right number.

Citation: D. L. Underwood et al., "Using Cryogenic CMOS Control Electronics to Enable a Two-Qubit
Cross-Resonance Gate," *PRX Quantum* **5**, 010326 (2024). arXiv:2302.11538.
<https://arxiv.org/abs/2302.11538> · <https://link.aps.org/doi/10.1103/PRXQuantum.5.010326>

**Bardin et al. — < 2 mW per qubit.** [FETCHED-VERBATIM via Kawabata; primary [SNIPPET]]

> "Bardin et al. reported a 28-nm bulk-CMOS cryogenic quantum controller for transmons that
> dissipates less than 2 mW per physical qubit at cryogenic temperature."

Primary: J. C. Bardin et al., "Design and Characterization of a 28-nm Bulk-CMOS Cryogenic Quantum
Controller Dissipating Less Than 2 mW at 3 K," *IEEE JSSC* **54**(11), 3043–3060 (2019),
DOI 10.1109/JSSC.2019.2937234 (Google/UCSB).

**These two numbers differ by >10× and are NOT directly comparable.** From search-snippet
description of the Bardin chip, it "implement[s] a 16-word (4-bit) XY gate instruction set" —
i.e. it selects among **16 pre-stored envelopes** rather than synthesising an arbitrary waveform.
Underwood's chip is a general RF AWG with a programmable processor core. The 10× gap is
plausibly the price of arbitrariness, not a process-node improvement. **The honest reading is:
2 mW buys a fixed gate-set player; 23 mW buys a synthesiser.**

This distinction matters enormously for ColdLink-Q, because a macro-cache architecture is
arguably closer to the Bardin 2 mW class than the Underwood 23 mW class — see §5.3.

**What Kawabata assumes for a forward-looking estimate** [FETCHED-VERBATIM]:

> "For cryo-CMOS (assumed at 4 K), we use an optimistic Pphys(T)=5 mW/physical-qubit, consistent
> with mW-class cryogenic CMOS quantum-control circuits demonstrated near a few K."

Note he calls 5 mW **optimistic**, not realistic.

### 2.2 (b) Frequency-multiplexed selection / routing — much cheaper, and a different thing

**VLSI 2025 signal selector — 0.25 mW/qubit** [SNIPPET only]. The IEEE Xplore title itself carries
the number: "0.25 mW/qubit, 5.7-7.5 GHz Cryogenic CMOS Microwave Signal Selector Using Dual-Stage
Injection-Locked Oscillator for Frequency-Multiplexed Qubit Control",
DOI 10.23919/VLSITechnologyandCir65189.2025.11075187. The description confirms the boundary
precisely: it "consist[s] of two injection-locked oscillators that extract the specified frequency
tone for qubit control from multi-tone microwave signals", claiming "1/30 power consumption of
conventional systems" (which back-implies a ~7.5 mW/qubit conventional baseline).

**`budget.py`'s existing caveat on this number is correct and should not be softened.** A selector
routes an existing tone; it does not produce a calibrated pulse envelope. The optimistic scenario
is optimistic *by construction* and the docstring already says so.

**imec RF multiplexers — picowatt class, but at 10–15 mK, not 4 K.**
- Acharya et al., "Multiplexed superconducting qubit control at millikelvin temperatures with a
  low-power cryo-CMOS multiplexer," *Nature Electronics* **6**, 900–909 (2023), 28 nm bulk CMOS,
  operating below 15 mK, single-qubit gate fidelities >99.9%. arXiv:2209.13060 [FETCHED —
  abstract has no power number].
- Fallik et al., "CryoCMOS RF multiplexer for superconducting qubit control, readout and flux
  biasing at millikelvin temperatures with picowatt power consumption," arXiv:2603.16608 (2026):
  **200 pW static** at **10 mK**, <2 dB insertion loss, >30 dB isolation DC–8 GHz [FETCHED].

**Not comparable to anything else in this section**: different temperature stage (mK, not 4 K),
different function (passive-ish RF routing, no synthesis, no DAC), and a *static* power number
rather than an active-control number. Useful as an existence proof that routing is nearly free;
useless as a `waveform_mw_per_qubit` substitute.

### 2.3 The Liu & Huang architectural model — the closest per-channel numbers to ColdLink-Q's own

[FETCHED from arXiv HTML] Liu & Huang (arXiv:2606.10114, June 2026) model per-channel 4 K
dissipation for a photonic/CMOS hybrid:

| Case | Per-channel 4 K dissipation |
|---|---|
| Their proposed architecture, nominal | ~48 µW/channel |
| Their proposed architecture, conservative | ~0.66 mW/channel |
| RF-AWG reference, nominal | ~0.53 mW/channel |
| RF-AWG reference, conservative | ~2.10 mW/channel |

**Flag: these are analytical model outputs, not measurements, and their "RF-AWG reference"
(0.53–2.10 mW/channel) is 10–40× below Underwood's measured 23 mW/qubit for a real RF AWG at
4 K.** I did not resolve that discrepancy. The most likely explanation is a narrower block
boundary (excluding clocking, digital core, output stage, and static overheads) but I did not
verify that, so **do not use the Liu & Huang numbers in `budget.py`.** They are listed here
because they show what a competing paper is willing to claim, which matters for §5.

### 2.4 (c) Readout receivers — and a boundary error currently in `budget.py`

**ISSCC 2021 — 0.17 mW/qubit** [SNIPPET]. "13.3 A 6-to-8GHz 0.17mW/Qubit Cryo-CMOS Receiver for
Multiple Spin Qubit Readout in 40nm CMOS Technology," Prabowo, Zheng, Mehrpoo, Patra,
Harvey-Collard, Dijkema, Sammak, Scappucci, Charbon, Sebastiano, Vandersypen, Babaie. *ISSCC 2021
Digest* vol. 64, pp. 212–214, DOI 10.1109/ISSCC42613.2021.9365848. Reported operating at 4 K with
2 GHz bandwidth, 58 dB gain, ~0.6 dB noise figure.

Two non-comparabilities that `budget.py` currently absorbs silently:
1. **Qubit type**: this is a **spin-qubit** RF-reflectometry receiver, not a transmon dispersive
   readout chain. Doc 09 already flags this; it is worth keeping flagged.
2. **Measurement boundary**: 0.17 mW/qubit is an **analog receiver front end** (LNA + downconvert
   + gain). `readout_dsp_mw_per_lane` in `budget.py` is described as "demodulation and
   classification" — i.e. **digital** signal processing that this number does not include. The
   optimistic value `1.4 = 0.17 × 8` therefore prices the digital demod/classify stage at zero.

**Horse Ridge II readout blocks — 10–40 mW** [FETCHED-VERBATIM via Kawabata]:

> "In the 4 K characterization of the second-generation Horse Ridge SoC, representative on-chip
> readout blocks dissipate power on the order of 10–40 mW."

This is per-block, not per-qubit, and "representative" is doing work in that sentence. It is
nonetheless the right order of magnitude for `readout_dsp_mw_per_lane = 15.0`, which makes that
assumption look reasonable rather than lucky.

### 2.5 Intel Horse Ridge I/II — per-qubit power NOT FOUND

I could not find a citable per-qubit power figure for either generation.

- Horse Ridge I: van Dijk, Patra, Subramanian, Xue, Samkharadze, Corna, Jeon, Sheikh, Juarez-Hernandez,
  Esparza, Rampurawala, Carlton, Ravikumar, Nieva, Kim, Lee, Sammak, Scappucci, Veldhorst,
  Vandersypen, Babaie, Sebastiano, Charbon, Pellerano — "A Scalable Cryo-CMOS Controller for the
  Wideband Frequency-Multiplexed Control of Spin Qubits and Transmons," *IEEE JSSC* **55**(11),
  2930–2946 (2020). ISSCC 2020 version: "19.1 A Scalable Cryo-CMOS 2-to-20GHz Digitally Intensive
  Controller for 4×32 Frequency Multiplexed Spin Qubits/Transmons in 22nm FinFET Technology".
  22 nm FFL, 4×4 mm² die.
- A search snippet gave "10–140 mW … corresponding to clock rates of f = 100 MHz–1.6 GHz" for the
  Horse Ridge controller, and an Intel patent snippet gave "~10 mW in an active state". **Both are
  [SNIPPET] with unclear boundaries (whole chip? one channel? which of 4×32 qubits are active?) and
  I am not reporting either as a usable figure.** Dividing a total-chip number by 128 to
  manufacture a per-qubit figure is exactly the error this document exists to prevent.

**Status: NOT FOUND.** Getting this requires the JSSC paper body (paywalled).

### 2.6 For contrast — superconducting logic, not CMOS

[FETCHED-VERBATIM from Kawabata]:

> "For superconducting digital logic, representative estimates span Pphys(T)∼1.6 µW/physical-qubit
> for SFQ pulse operation and Pphys(T)∼51.7 µW/physical-qubit for SFQ microwave-related operation,
> while AQFP local digital functions can in principle reach Pphys(T)∼81.8 pW/physical-qubit."

Out of scope for a CMOS-based `budget.py`, but it bounds where the field thinks the floor is.

---

## 3. Optical links into cryostats

### 3.1 Lecocq et al. — citation VERIFIED, with one correction

The citation in doc 09 was recorded from memory. **It is correct.**

> Lecocq, F., Quinlan, F., Cicak, K., Aumentado, J., Diddams, S. A. & Teufel, J. D.
> "Control and readout of a superconducting qubit using a photonic link."
> *Nature* **591**, 575–579 (2021). DOI: **10.1038/s41586-021-03268-x**. PMID 33762768.

Volume, page range and year all check out. Affiliations NIST / University of Colorado Boulder.
Verified two independent ways: search result metadata, and the reference list of Kawabata
arXiv:2601.03922 as reference [64] [FETCHED-VERBATIM]:

> "F. Lecocq et al., 'Control and readout of a superconducting qubit using a photonic link,'
> Nature, vol. 591, pp. 575–579, 2021."

**Correction worth recording**: `10.1038/s41586-021-03469-4` is a *different* Nature 2021 paper
("CMOS-based cryogenic control of silicon quantum circuits", Xue et al.). The two are easy to
confuse when searching. **I did not fetch the Lecocq paper body** — nature.com redirects to an
auth endpoint. So the citation is verified; the paper's internal numbers are not.

Important architectural detail I could confirm second-hand [FETCHED, from Liu & Huang's related
work]: Lecocq's photodetector operates **at millikelvin temperature**, not at 4 K. ColdLink-Q's
receiver sits at 4 K, which is a genuine difference in thermal boundary — but note it is a
difference in *where the optics land*, not in whether optics-into-a-fridge is novel. It is not.

### 3.2 Follow-on work — a substantial and fast-moving body

All from Kawabata's reference list [FETCHED-VERBATIM] unless noted:

- M. Shen et al., "Photonic link from single-flux-quantum circuits to room temperature,"
  *Nature Photonics* **18**, 371–378 (2024).
- G. Arnold et al., "All-optical superconducting qubit readout," *Nature Physics* **21**,
  393–400 (2025). (Rigetti/QphoX/Qblox collaboration per press releases [SNIPPET].)
- X. Pan et al., "All-optical control and multiplexed readout of multiple superconducting
  qubits," arXiv:2512.21199 (2025).
- B. Yin et al., "A fully packaged cryogenic optical transmitter directly interfaced with a
  superconducting chip," *Nature Electronics* **9**, 78–83 (2026),
  DOI 10.1038/s41928-025-01505-z.
- C. Ma et al., "Scalable Optical Links for Controlling Bosonic Quantum Processors,"
  arXiv:2512.10706 (2025) [FETCHED] — array of cryogenic fiber-integrated uni-travelling-carrier
  photodiodes; Fock states to ten photons; remote control over 15 km; fidelities >95%.
- S. Joshi & S. Moazeni, "Scaling up Superconducting Quantum Computers with Cryogenic
  RF-Photonics," *J. Lightwave Technol.* **42**(1), 166–175 (2024), arXiv:2210.15756 [FETCHED].
- Z. Chang et al., "CO-QLink: Cryogenic Optical Link for Scalable Quantum Computing Systems and
  High-Performance Cryogenic Computing Systems," arXiv:2511.22920 (2025) [FETCHED].
- M. Succar & M. I. Ibrahim, "Ingress Cryogenic Receivers Toward Scalable Quantum Information
  Processing: Theory and System Analysis," arXiv:2509.25768 (2025) [FETCHED — abstract only, no
  numbers in it].

### 3.3 Published power figures for 4 K optical receivers/transmitters

This is where the model's two most unverified numbers live, and the answer is: **nobody publishes
"mW per lane". They publish energy per bit.** That is a structural mismatch with `budget.py`'s
parameterisation, not a search failure.

**CO-QLink** [FETCHED, abstract quoted]:

> "a 4K heat-insulated high-speed (56Gbps) low-power (1.6pJ/b) transceiver (TRX) that achieves a
> complete link between 4K systems and room temperature (RT) equipment is presented"

- Boundary: **whole transceiver** — the paper describes the RX side as an InGaAs photodiode plus
  an RX ASIC containing TIA + CDR + deserialiser [SNIPPET for the block list].
- Derived, not published: 56 Gb/s × 1.6 pJ/bit ≈ **90 mW** for the full 56 Gb/s TRX. **This is my
  arithmetic, not the paper's claim.** It is the right order for `optical_rx_mw_per_lane = 30` +
  `optical_tx_mw_per_lane = 50` (= 80 mW combined) — but at **56 Gb/s**, i.e. more than twice the
  model's 25 Gb/s lane rate. Per-lane-at-25-Gb/s the CO-QLink energy implies ~40 mW combined,
  roughly **half** what `budget.py` assumes.
- Also [SNIPPET, from the search summary of this paper]: photodiode responsivity 0.35 A/W and
  capacitance 80 fF at 4 K. Ge photodiodes at 4 K: 0.1–0.15 A/W at O-band, <0.1 A/W at C-band.
  I could not fetch the CO-QLink HTML (404) or PDF (binary), so the block-level power breakdown
  I asked for is **not obtained**.

**Yin et al.** [SNIPPET]: "The energy efficiency of the link, at a temperature of 4 K and a laser
power split ratio of 10/90, is 673 fJ per bit." Boundary: an electronic–photonic transmitter in a
commercial CMOS foundry process, driven directly at 4 K by a superconducting IC at millivolt-level
swing, BER < 1×10⁻⁶. **Critically, this excludes the room-temperature laser** — the laser power
lives at 300 K and the split ratio is part of the spec, which is exactly the accounting trick that
makes cryogenic optical transmit look cheap. That is legitimate (the laser genuinely is warm) but
it must be stated.

**Verdict on `optical_rx_mw_per_lane` / `optical_tx_mw_per_lane`:** the current 30/50 mW figures
are **conservative-to-pessimistic** against the state of the art, by roughly 2×. Direction of
error: the model is **pessimistic** here. That is the right direction for a falsification model,
and I would not change them without the CO-QLink block breakdown.

---

## 4. SerDes energy per bit at cryogenic temperature

### 4.1 What exists

| Figure | What it measures | Temperature | Source | Label |
|---|---|---|---|---|
| **1.6 pJ/bit** | Full optical transceiver, 56 Gb/s, 4 K↔RT link | 4 K | CO-QLink, arXiv:2511.22920 | [FETCHED] |
| **673 fJ/bit** | Optical TX link, superconducting-driven, laser at RT | 4 K | Yin et al., Nature Electron. 9, 78–83 (2026) | [SNIPPET] |
| 0.015 pJ/bit | A 64-bit 4 K→RT data bus at 25 mW — quoted as a *target/comparison*, provenance unclear | 4 K | search summary of Yin et al. context | [SNIPPET] — **do not use** |

### 4.2 What does NOT exist in what I found

**A measured electrical (non-optical) cryogenic SerDes pJ/bit figure was NOT FOUND.** Searches
returned only room-temperature wireline SerDes results (3.15 pJ/bit for a 64 Gb/s 4-wire 28 nm
transceiver; 0.42 pJ/b for a 50 Gb/s 28 nm NRZ TX; 0.7 pJ/bit for a 66 Gb/s 65 nm design) — all
[SNIPPET], all at **300 K**, and **none of them are valid substitutes**, because cryo-CMOS device
behaviour (threshold shift, mobility, leakage) changes the answer and because the whole point of
the parameter is the cold-stage figure.

The EU Arctic-KDT programme describes developing ">10 Gbit/sec cryogenic transceivers … using
charge-steering principles" [SNIPPET] — i.e. this is an open research target, not a solved number.

### 4.3 Verdict against `budget.py`

`serdes_pj_per_bit = 5.0` (realistic) is **pessimistic by ~3×** against the only real cryogenic
figure available (1.6 pJ/bit, and that is a whole optical transceiver including the O/E
conversion, not just the digital SerDes). `serdes_pj_per_bit = 1.0` (optimistic) is **almost
exactly what the field has demonstrated**, so it is not an aggressive assumption — it is roughly
today's optical state of the art.

**However**: there is a modelling overlap that should be fixed before either number is changed.
`budget.py` charges `serdes_mw = total_bps × serdes_pj_per_bit` **on top of**
`optical_rx_mw_per_lane` and `optical_tx_mw_per_lane`. The CO-QLink 1.6 pJ/bit figure covers the
photodiode, TIA, CDR **and** deserialiser — i.e. it already includes what `budget.py` bills
separately as the optical RX term. **Adopting 1.6 pJ/bit without removing the optical terms would
double-count.** The sensitivity table already flags `serdes_pj_per_bit` as decision-changing, so
this overlap is not cosmetic.

---

## 5. Prior-art landscape for the combination

### 5.1 Bottom line

**"Optical digital packet trunk + cold-stage electronics" is not novel — it is granted, claimed
patent territory, and it is an active and crowded research area.** The specific triple
"optical **packet** trunk + **4 K waveform router** + **macro caching at the cold stage**" was not
found stated as a single combination, but each of the three legs individually has strong prior
art, and two of the three legs are combined in at least two recent works. The project's current
position — "novelty unproven, position as integration architecture plus open tooling" — is
**more optimistic than the evidence supports on the tooling half**, and about right on the
architecture half.

### 5.2 Patents — the strongest hit, and it is a direct one

**US 12,079,690 B2 — "Integrating a cryostat that hosts qubits with electronics for controlling
the qubits."** Assignee **Rigetti & Co**. Inventors Jones, Lion, Rust, Turkowski, Taie-Nobarie,
Deshpande, Selvanayagam, Russell. Priority **2019-01-25**, filed 2021-07-23, granted
**2024-09-03**. [FETCHED, and the following are VERBATIM quotes I explicitly requested]:

> "Components of the job handler server 490 are configured to obtain code/instructions for a
> quantum calculation to be performed by the quantum processor 410 disposed in the vacuum
> chamber, load the code/instructions into network packets, multiplex network packets, and
> transmit the multiplexed network packets to the controller 480, which is inside the vacuum
> chamber 420."

> "Components of the job handler server 490 are further configured to receive, from the
> controller 480, which is inside the vacuum chamber 420, multiplexed network packets carrying
> results of quantum calculations performed by the quantum processor 410 disposed in the vacuum
> chamber, de-multiplex the network packets and extract the results from payloads of the network
> packets, and provide the results for storage, display, etc."

> "the transmission line is configured to transmit, through a network, network packets to and
> from the controller during operation of the quantum computing system."

> "the wavelength division multiplexing circuitry 172 is coupled with the first electronic
> control module 180 outside the vacuum chamber 120 using the single optical transmission line
> 185 through the optical port 122."

**Read that carefully.** This granted patent covers: instructions packetised at 300 K → multiplexed
→ sent over an optical transmission line through a hermetic optical port → to a controller inside
the vacuum chamber → results returned as packet payloads over the same link → WDM used to reduce
the link to a *single* fibre. That is ColdLink-Q's downlink, uplink, packet framing, and
fibre-count argument, all four.

Source: <https://patents.google.com/patent/US12079690B2/en>

What the fetch reports as **absent** from that patent [FETCHED, but a negative from a summariser —
treat as weaker than the positive quotes above]: no waveform/pulse-sequence memory inside the
cryostat, and no 4 K scheduler or waveform router (its control electronics are described as
outside the cryogenic partition). **If the project wants a novelty position, this negative is
where it has to live — and it needs a proper claim-chart reading of the full patent family, not
a summariser's "no".**

**SeeQC / Columbia patent family — "System and method for cryogenic optoelectronic data link."**
US 10,097,281 B1; US 10,644,809 B1; US 11,115,131; US 11,621,786; US 12,009,869. Inventors Vernik,
Mukhanov, Kadin, Phare, Lipson, Bergman. Priority **2015-11-18**. [FETCHED for US10644809B1]:

> "A cryogenic optoelectronic data link, comprising a sending module operating at a cryogenic
> temperature less than 100 K. An ultrasensitive electro-optic modulator, sensitive to input
> voltages of less than 10 mV, may include at least one optically active layer of graphene …
> The optoelectronic data link enables optical output of weak electrical signals from
> superconducting or other cryogenic electronic devices in either digital or analog form."

Scope is the **uplink physical layer** (cold optical transmit), not packets, not qubit control,
not caching. Relevant as a freedom-to-operate consideration on the uplink, not as an architecture
collision. Source: <https://patents.google.com/patent/US10644809B1/en>

Other patents surfaced but **not examined**: US 11,929,711 ("Qubit control electronics"),
US 20220398483A1 ("Quantum system configured for conditional transport with just-in-time waveform
selection" — the title alone suggests it should be read), US 10,958,253 B1 ("Software-defined
pulse orchestration platform"), WO 2021211657A1. **A real patent landscape review has still not
been done.** What is above is a spot check that found a direct hit on the first serious look,
which is itself informative about what a thorough search would find.

### 5.3 Papers — each leg, and the two-leg combinations

**Leg 1 — optical link into a cryostat carrying control/readout.** Established since Lecocq 2021,
now a fast-moving subfield (§3.2). Not novel.

**Leg 2 — a 4 K waveform router / local pulse selection.** Established. Bardin's 2019 Google/UCSB
chip already implements a 16-word XY gate instruction set at 3 K [SNIPPET], i.e. local selection
among stored envelopes. Underwood 2024 puts a full programmable sequencer + RF AWG at 4 K.
Not novel.

**Leg 3 — macro/waveform caching at the cold stage to reduce trunk bandwidth.** This is the leg
with the most interesting status, and the finding cuts both ways:

- Bardin 2019 stores 16 envelope types on-chip at 3 K [SNIPPET] — so cold-stage waveform storage
  is 7 years old.
- COMPAQT (Maurya & Tannu, MICRO 2022, arXiv:2212.03897) [SNIPPET] compresses waveforms at compile
  time, stores them in on-chip memory, and decompresses at runtime before the DACs — reporting
  ~5× waveform-memory bandwidth increase and ~5× more concurrently controlled qubits on an RFSoC.
  Same *idea* (trade cold/local memory against trunk bandwidth), different stage.
- An instruction-driven controller microarchitecture (arXiv:2205.06851) uses 32 KB instruction /
  20 KB waveform / 32 KB data SRAM with a 32-instruction ISA including waveform-generation
  instructions [SNIPPET]. This is very close to what ColdLink-Q calls macro caching, expressed as
  a conventional ISA.
- **And the most direct collision**: Liu & Huang, arXiv:2606.10114 (June 2026), "A Cryogenic
  Hybrid Photonic/CMOS Controller Architecture for Scalable Superconducting Qubit Control"
  [FETCHED]. Abstract verbatim:

  > "This work develops a 4 K hybrid photonic/CMOS control architecture in which optical fibers
  > distribute shared shaped pulse templates, while local cryogenic CMOS (Cryo-CMOS) circuits
  > provide transmission control, amplitude programming, sample-and-hold envelope shaping, LO-tone
  > and phase selection, and microwave upconversion, enabling both single-qubit and two-qubit gate
  > generation within the same control path."

  That is legs 1 and 2 combined, published two months before this research pass.

**The one real distinction I found, and it is a genuine one.** Liu & Huang explicitly place
waveform memory at **room temperature**, not at 4 K, and describe that as an advantage: the design
"reduces per-channel active dissipation by moving high-speed sampled RF/IF waveform synthesis and
**waveform-memory access out of each cryogenic channel**" [FETCHED]. Their template encoding is
26 bits (10-bit amplitude, 10-bit timing, 4-bit template ID, 2-bit phase) versus 768 bits sampled,
a ~30× reduction — achieved by *streaming a compact descriptor*, not by caching the macro cold.

**ColdLink-Q's macro cache at 4 K is therefore the opposite design choice from the nearest
competing paper, and the competing paper argues its choice is the low-power one.** That is not a
novelty claim in ColdLink-Q's favour — it is a falsifiable disagreement, and `budget.py` is
exactly the right instrument to settle it. The honest framing is: *does paying `macro_cache_mw` +
`sram_mw_per_kb` at 4 K buy back more than it costs in `serdes_mw` on the trunk?*

**Asked and answered, 2026-08-14.** `cache_placement_comparison` says yes at every size tested
(278.6 mW vs 1167.2 mW at 256 qubits, 32-way batching, optimistic power). The break-even is
0.918 mW/KB against the ≤ 0.5 mW/KB upper bound now established for 4 K SRAM (§1 table, Prathapan
et al.), so the verdict survives measured silicon by **1.84x**. That is the defensible margin;
the 18x this project previously quoted was a ratio to its own invented constant and has been
retracted everywhere it appeared. The comparison is verified able to return the opposite verdict
(`sram_mw_per_kb = 2.0` ⇒ `memory_at_300k`), so it is settling the question rather than asserting
a side. Scope unchanged: this compares placement strategies under ColdLink-Q's protocol, not
Liu & Huang's chip.

### 5.4 The "open benchmark tooling" fallback is weaker than assumed

Doc 09's position is that if the architecture is not novel, the contribution is "transparent
benchmark reporting" and open tooling. **This is directly contested by an existing open-source
tool.**

**QIsim** — "QIsim: Architecting 10+K Qubit QC Interfaces Toward Quantum Supremacy," ISCA 2023,
DOI 10.1145/3579371.3589036, open source at <https://github.com/SNU-HPCS/QIsim> [SNIPPET, GitHub
repo existence confirmed by search result]. Per the search summary it has four submodels including
a **"4K device model [that] predicts the frequency and per-access energy consumption of 4K CMOS
and SFQ-based quantum control interfaces"**, a validated scalability-analysis tool, and reports
60,000+ qubit-scale designs.

That is an open-source, peer-reviewed, 4 K control-interface resource-estimation framework — the
same category ColdLink-Q's tooling occupies. **"Open tooling" can no longer be asserted as an
uncontested contribution. It needs a stated delta against QIsim.**

**UPDATE 2026-08-15 — repository README and published abstract now FETCHED. Paper body still not
read, tool still not run.** The delta is written up as §2.1 of `paper-draft.md`. Facts obtained,
all from the README unless marked otherwise:

- Four submodels: 4 K device model, gate-error model, timing simulator, workload-level error
  simulator (NISQ and FTQC) [FETCHED-VERBATIM: "(1) _4K device model_, (2) _gate-error model_,
  (3) _timing simulator_, and (4) _workload-level error simulator_"].
- **It supports a photonic link.** [FETCHED-VERBATIM: QIsim "supports (1) 300K QCIs with the
  coaxial cable, (2) microstrip, and (3) photonic link, (4) 4K CMOS-based QCI, and (5) 4K
  SFQ-based QCI".] This is a **larger overlap than the paragraph above assumed** — the optical
  link is in QIsim's scope, so no version of "no open tool models the optical trunk" survives.
- Models 1Q / 2Q / readout error, takes T1/T2, spans technology nodes 45/22/14/7 nm, covers CMOS
  and SFQ. ColdLink-Q models none of this. QIsim is the more capable tool.
- Dependencies: Python 3.8, protobuf, boost, cython, numpy, pandas, ray, absl-py, ipython, qiskit,
  qutip, Quanlse, SupermarQ, Yosys, JoSIM, and **Design Compiler Ultra (commercial)**. This is the
  substantive delta: ColdLink-Q is standard-library-only, so any reader can reproduce or dispute
  its numbers without an EDA licence.
- Licence MIT. Authors Min, Kim, Choi, Byun, Tanaka, Inoue, Kim; ISCA 2023.
- Stated limitation [FETCHED-VERBATIM]: "Note that our 4K CMOS model does not yet provide the easy
  interface to change the QCI microarchitecture." Whether this still holds in a later version is
  unknown to us.

**Standing caveat on §2.1:** every claim there about what QIsim does *not* contain is a claim about
what its README does not describe. Absence from a README is not absence from a tool. Anyone who has
run QIsim is better placed to correct this than we are.

Also in the same space: Kawabata arXiv:2601.03922 (Jan 2026) is a resource-estimation review with
an RSA-2048-scale benchmark and stage-wise power constraints, i.e. the analytical layer ColdLink-Q's
budget model sits in.

### 5.5 Adjacent work worth knowing about

- **CryoZip** (Tao, Knapen, Mack, Ravi, Zhang, Saligane, Sylvester; arXiv:2606.30805, June 2026)
  [FETCHED]: 4 K QEC syndrome compression in 22 nm FDSOI characterised at 4 K, "up to 48x
  compression … 4 to 26x energy savings … over 14,238x bandwidth reduction" when paired with a
  cryogenic predecoder. **This attacks ColdLink-Q's uplink sizing directly.** `budget.py` assumes
  `readout_bits_per_qubit = 2` raw; a real system may compress by another 1–2 orders of magnitude
  at 4 K. Direction: the uplink half of the link budget is **pessimistic**.
- Succar & Ibrahim, arXiv:2509.25768 [FETCHED, abstract]: "multiplexed photonic receivers at 4 K
  can aggressively scale the control of thousands of qubits" — an all-passive direct-detection
  alternative to cryo-CMOS. Same conclusion band as Joshi & Moazeni.
- Joshi & Moazeni, JLT 42(1) 166–175 (2024) [FETCHED-VERBATIM]: their bottom line is
  "presented approach can achieve a scale up to a thousand of qubits". **Note**: a search summary
  of the same paper reported ">3,000 qubits"; the verbatim quote I obtained says "a thousand". I
  am reporting the verbatim one and flagging the discrepancy rather than picking.

---

## Not found / still assumption

Every parameter below remains unsourced after this pass. Listed so the gap stays visible.

| Parameter / question | Status |
|---|---|
| `max_fibers = 16` | **NOT FOUND.** No vendor optical-feedthrough count for any named cryostat retrieved. |
| `lanes_per_fiber = 8` | **NOT FOUND** for cryogenic WDM. WDM into a cryostat is patented (US12079690B2) and used by Joshi & Moazeni, but no channel count was obtained. |
| `sram_mw_per_kb = 0.05` | ~~**NOT FOUND**~~ **BOUNDED 2026-08-14, not measured.** No SRAM-only 4 K figure exists, but a whole-block one does: Prathapan et al., ESSCIRC 2022 (arXiv:2211.02017) [FETCHED, PDF text extracted], a 14 nm bulk FinFET RF AWG containing a **32 KB SRAM** operational at 4 K, reporting *"Total power: 40-140 mW, Analog: 32-54 mW, Digital: 8-16 mW"* (Table II) and *"32KB SRAM"* + *"implemented in a 14nm bulk CMOS FinFET technology"* (§II). 16 mW / 32 KB = **≤ 0.5 mW/KB**. Upper bound three ways: the digital figure also covers the controller state machine, datapath logic and a 32:4 serializer; it is measured with the SRAM clocked at the DAC sampling rate (swept past 14 GHz) rather than at macro-read rate; and 16 mW is the top of the range (8 mW ⇒ 0.25 mW/KB). Wired as `budget.SRAM_MEASURED_UPPER_MW_PER_KB`. **Consequence: the cache-placement margin fell from a meaningless 18x-vs-assumption to 1.84x-vs-measurement.** |
| `macro_cache_bytes_per_qubit = 4096` | **NOT FOUND** as a per-qubit figure. Nearest: 20 KB total waveform SRAM (arXiv:2205.06851, [SNIPPET], stage unclear); 16 stored envelopes (Bardin 2019, [SNIPPET]). |
| `fixed_control_mw = 200 / 50` | **NOT FOUND.** No source separates scheduler/monitor/clock/calibration overhead from total chip power. |
| `thermal_margin = 0.50` | **NOT FOUND.** No published convention for what fraction of 4 K cooling a control payload may claim. |
| `line_code_efficiency = 0.80`, `utilization_target = 0.70` | **Not researched this pass** (generic link-engineering values, low risk). |
| `gate_packets_per_qubit_per_cycle = 4`, `measure_packets_per_qubit_per_cycle = 1`, `readout_bits_per_qubit = 2`, `readout_ops_per_packet = 64` | **Not researched this pass.** Workload assumptions, not device figures. CryoZip suggests `readout_bits_per_qubit` is pessimistic. |
| Intel Horse Ridge I/II per-qubit power | **NOT FOUND** at a usable measurement boundary. JSSC 55(11) 2930–2946 is paywalled. |
| Electrical (non-optical) cryogenic SerDes pJ/bit | **NOT FOUND.** Only room-temperature wireline figures exist in what I retrieved. |
| Standalone mW figure for a 4 K optical receiver lane | **NOT FOUND.** The field publishes pJ/bit, not mW/lane. |
| CO-QLink per-block power breakdown (TIA / CDR / deserialiser) | **NOT OBTAINED** — HTML 404, PDF unparseable. |
| Lecocq 2021 paper body (photodiode dissipated power, optical power delivered, heat load) | **NOT OBTAINED** — nature.com auth redirect. Citation verified; internals not. |
| Oxford "more than 4 W at 4 K" claim | **UNVERIFIED [SNIPPET].** Blog URL dead-redirects; number absent from the spec page. Do not use. |
| A proper patent claim chart against US12079690B2 | **NOT DONE.** This pass found the patent; it did not read the full claim set. |
| Delta between ColdLink-Q's tooling and QIsim | **DONE 2026-08-15**, from the README and abstract — written up as `paper-draft.md` §2.1. Paper body still unread and the tool still unrun, so every "QIsim does not do X" is really "its README does not describe X". |
| QIsim paper body / an actual run of QIsim | **NOT DONE.** Design Compiler Ultra is a commercial licence we do not have; ACM returns 403. A side-by-side numeric comparison is therefore not possible here and is not claimed. |

---

## Recommended changes to `budget.py`

Described in prose. **No edits were made to any Python file.**

1. **`waveform_mw_per_qubit`: change 20.0 → 23.0 and re-provenance from `assumption` to
   `literature`.** This is the highest-value change in the list. Underwood et al., PRX Quantum 5,
   010326 (2024) measured 23 mW/qubit at 4 K on a 14 nm FinFET full-waveform controller driving
   real fixed-frequency transmons — the exact stage, exact qubit type, and exact function the
   parameter models. The current 20.0 was a guess and it was a good one; replacing it with the
   measurement costs almost nothing numerically and converts the model's single most
   decision-changing constant from unsourced to cited. The docstring should record "under active
   control" and note that an idle figure was not published.

2. **Add a second documented waveform tier at ~2 mW/qubit, between the current realistic and
   optimistic bounds.** Bardin et al. (JSSC 54(11), 2019) achieved <2 mW/qubit at 3 K with a
   16-word gate-instruction chip — i.e. selection among pre-stored envelopes, not arbitrary
   synthesis. **This is architecturally the closest published analogue to what ColdLink-Q's macro
   cache is supposed to enable**, and it sits 10× below the Underwood number for a reason the
   project cares about. Having it as a named scenario (rather than interpolating between 23 and
   0.25) would let the model express "macro caching works" as a testable configuration instead of
   a narrative claim.

3. **`cooling_budget_w`: keep 1.5, but re-provenance and add the flange temperature.** Change the
   tag from bare `vendor` to `literature + vendor` and cite Joshi & Moazeni (JLT 42(1), 2024),
   who assume exactly 1.5 W at 4 K for a Bluefors XLD, plus the Bluefors configuration table in
   §1.1. Add to the docstring that the real range is 0.5–2.0 W and that **it is a strong function
   of flange temperature on the same hardware** (XLD1000sl: 700 mW at 3 K vs 2000 mW at 4.5 K).
   A budget quoted without a flange temperature is under-specified.

4. **`aggressive_scenario()`: drop `cooling_budget_w` from 20.0 to at most 4.0, or mark it
   explicitly unsupported.** Nothing found supports 20 W at a 4 K plate. The best-documented
   high-capacity single system is ProteoxLX at 2 × 1.80 W installed PTR capacity (~3.6 W nameplate),
   and Kawabata's independent review caps conventional systems at "at most a few W near 4 K".
   Bluefors KIDE has nine pulse tubes but partitions them by function and publishes no 4 K watt
   figure, so it cannot be cited for 20 W either. **This is a correction of the model in the
   pessimistic direction, and it matters**: the aggressive upper bound exists to answer "is there
   ANY self-consistent assumption set that reaches a useful qubit count", and it is currently
   answering that question with a 5–10× inflated cooling number. Either lower it, or keep 20 W and
   relabel it in the docstring as an explicitly unsupported hypothetical about future cryogenics
   rather than something a vendor sells.

5. **Fix the double-count between `serdes_pj_per_bit` and the two optical per-lane terms before
   changing either.** The only real cryogenic energy-per-bit figure available (CO-QLink,
   1.6 pJ/bit at 4 K, 56 Gb/s) covers the photodiode, TIA, CDR and deserialiser as one number.
   `budget.py` currently bills `serdes_mw` from `total_bps × serdes_pj_per_bit` **and** bills
   `optical_rx_mw_per_lane` separately, so adopting the measured figure naively would charge the
   receiver twice. Recommended: define `serdes_pj_per_bit` explicitly as *digital serialisation
   only, excluding O/E conversion*, keep it an `assumption` (no source isolates it), and add a
   separate documented `link_pj_per_bit_total = 1.6` (`literature`, CO-QLink) as a cross-check the
   model can assert against — if `serdes_mw + optical_rx_mw + optical_tx_mw` exceeds
   `total_bps × 1.6 pJ/bit` by a wide margin, the per-block assumptions are inconsistent with the
   only measured whole-link number.

6. **Re-label the optimistic `readout_dsp_mw_per_lane = 1.4` with its real boundary.** The ISSCC
   2021 figure it derives from (0.17 mW/qubit) is an **analog receiver front end** for **spin
   qubits**, not transmon demodulation-and-classification DSP. The current docstring implies the
   latter. Either widen the parameter's stated meaning to "receiver front end only, DSP excluded",
   or raise the optimistic value and say what was added. The realistic value of 15.0 mW/lane is
   independently supported by Kawabata's "10–40 mW" for Horse Ridge II readout blocks and should
   be re-provenanced from `assumption` to `literature`.

7. **`serdes_pj_per_bit`: leave 5.0/1.0 numerically, update the docstrings to say the direction
   is pessimistic.** 1.6 pJ/bit is demonstrated at 4 K today (whole optical TRX) and 0.673 pJ/bit
   for a 4 K optical TX link. So the "realistic" 5.0 is ~3× conservative and the "optimistic" 1.0
   is roughly today's state of the art rather than a stretch. For a model built to falsify, being
   pessimistic here is fine — but the docstrings currently present both as unsourced guesses when
   they can now be positioned against real measurements.

8. **`optical_rx_mw_per_lane` / `optical_tx_mw_per_lane`: leave 30/50, re-provenance the tx one
   from `assumption` to `assumption (bounded above by literature)`.** The CO-QLink energy figure
   implies roughly 40 mW combined for a 25 Gb/s lane pair versus the model's 80 mW, so the model
   is about 2× pessimistic. Add to the transmit docstring that the strongest published figure
   (Yin et al., 673 fJ/bit at 4 K) **excludes the room-temperature laser** at a 10/90 split — a
   real and legitimate accounting boundary that the model should state rather than absorb.

9. **`readout_bits_per_qubit`: add a note that this is pessimistic.** CryoZip (arXiv:2606.30805)
   reports up to 48× syndrome compression in 22 nm FDSOI characterised at 4 K, and >14,000×
   bandwidth reduction when combined with a cryogenic predecoder. The uplink half of the link
   budget therefore has a large unmodelled optimisation available. Do not change the number
   without a source that fits the model's boundary — but record that the direction of error is
   known.

10. **Add a prior-art collision note to the module docstring, and to doc 09.** Specifically that
    (a) US 12,079,690 B2 (Rigetti, priority 2019, granted 2024) claims instruction-carrying network
    packets multiplexed over an optical transmission line through a hermetic port to a controller
    inside the cryostat, with WDM to reduce to a single fibre — which is the trunk, the framing and
    the fibre-count argument; (b) Liu & Huang (arXiv:2606.10114, 2026) publish a 4 K
    photonic/CMOS controller that combines the optical link with local 4 K pulse selection, and
    deliberately place waveform memory at **room temperature**, arguing that is the lower-power
    choice; and (c) QIsim (ISCA 2023, open source) already occupies the open 4 K control-interface
    resource-estimation niche. The current "novelty unproven / position as integration architecture
    plus open tooling" line should be tightened to name these three and state the delta against
    each — and the honest remaining delta looks like it is the **macro-cache-at-4 K design choice
    itself**, which `budget.py` is well positioned to test against Liu & Huang's opposite choice.

---

## Sources

- <https://bluefors.com/news/new-products-enhanced-cooling-high-density-flex-wiring-and-ld400sl/>
- <https://bluefors.com/news/increased-cooling-power-specifications-for-bluefors-dilution-refrigerators/>
- <https://bluefors.com/products/kide-cryogenic-platform/>
- <https://qd-oxford.com/products/proteoxLX.html>
- <https://arxiv.org/abs/2601.03922> — Kawabata, *Integration and Resource Estimation of Cryoelectronics for Superconducting FTQC* (2026)
- <https://arxiv.org/abs/2302.11538> · <https://link.aps.org/doi/10.1103/PRXQuantum.5.010326> — Underwood et al., PRX Quantum 5, 010326 (2024)
- <https://ieeexplore.ieee.org/document/8865458/> — Bardin et al., IEEE JSSC 54(11), 3043–3060 (2019)
- <https://ieeexplore.ieee.org/abstract/document/9209175> — van Dijk et al., IEEE JSSC 55(11), 2930–2946 (2020)
- <https://ieeexplore.ieee.org/document/11075187/> — VLSI 2025 cryogenic microwave signal selector, 0.25 mW/qubit
- <https://colab.ws/articles/10.1109/ISSCC42613.2021.9365848> — Prabowo et al., ISSCC 2021, 0.17 mW/qubit receiver
- <https://www.nature.com/articles/s41586-021-03268-x> — Lecocq et al., Nature 591, 575–579 (2021)
- <https://www.nature.com/articles/s41928-025-01505-z> — Yin et al., Nature Electronics 9, 78–83 (2026)
- <https://www.nature.com/articles/s41928-023-01033-8> — Acharya et al., Nature Electronics 6, 900–909 (2023)
- <https://arxiv.org/abs/2511.22920> — CO-QLink (2025)
- <https://arxiv.org/abs/2509.25768> — Succar & Ibrahim, Ingress Cryogenic Receivers (2025)
- <https://ar5iv.labs.arxiv.org/html/2210.15756> · <https://opg.optica.org/jlt/abstract.cfm?uri=jlt-42-1-166> — Joshi & Moazeni, JLT 42(1), 166–175 (2024)
- <https://arxiv.org/abs/2606.10114> — Liu & Huang, Cryogenic Hybrid Photonic/CMOS Controller (2026)
- <https://arxiv.org/abs/2603.16608> — Fallik et al., CryoCMOS RF multiplexer, 200 pW at 10 mK (2026)
- <https://arxiv.org/abs/2209.13060> — Acharya et al. preprint (2022)
- <https://arxiv.org/abs/2512.10706> — Ma et al., Scalable Optical Links for Bosonic Processors (2025)
- <https://arxiv.org/abs/2606.30805> — Tao et al., CryoZip (2026)
- <https://arxiv.org/abs/2212.03897> — Maurya & Tannu, COMPAQT, MICRO 2022
- <https://arxiv.org/abs/2410.15895> — Cryogenic Control and Readout ICs review (body not extractable)
- <https://patents.google.com/patent/US12079690B2/en> — Rigetti, granted 2024-09-03
- <https://patents.google.com/patent/US10644809B1/en> — SeeQC / Columbia, granted 2020-05-05
- <https://github.com/SNU-HPCS/QIsim> · <https://dl.acm.org/doi/10.1145/3579371.3589036> — QIsim, ISCA 2023
