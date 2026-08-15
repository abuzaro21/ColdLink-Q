# 09 - Roadmap, Risks, and Prior Art

## Build roadmap

### Sprint 1: Protocol and packet encoder

Duration: 1 week.

Output:

- OPQCP packet spec,
- encoder/decoder,
- packet tests,
- example command packets.

### Sprint 2: Event simulator kernel

Duration: 1 week.

Output:

- deterministic event queue,
- optical link model,
- trace export,
- first simple packet run.

### Sprint 3: Routing and thermal model

Duration: 1 week.

Output:

- baseline/proposed line inventory,
- heat proxy model,
- 16/64/256 qubit comparison.

### Sprint 4: 4 K waveform router model

Duration: 2 weeks.

Output:

- macro cache,
- scheduler,
- resource allocator,
- crosstalk conflict checker.

### Sprint 5: Readout and calibration model

Duration: 2 weeks.

Output:

- IQ simulator,
- classifier,
- drift model,
- calibration update loop.

### Sprint 6: Compiler/orchestrator

Duration: 2 weeks.

Output:

- gate-list input,
- schedule generation,
- OPQCP packet emission,
- verifier/repair loop.

### Sprint 7: Dashboard

Duration: 2 weeks.

Output:

- static run viewer,
- architecture visualization,
- benchmark charts.

### Sprint 8: Public package and paper draft

Duration: 1-2 weeks.

Output:

- reproducible benchmark release,
- architecture paper draft,
- README and examples.

## Major risks

| Risk | Severity | Mitigation |
|---|---|---|
| Overclaiming hardware feasibility | Critical | Label everything as simulation unless measured |
| 4 K power too high in real ASIC | High | Simulator must expose power budget assumptions |
| 4 K noise leaks to mK qubits | High | Model passive noise firewall and require hardware validation later |
| Frequency crowding | High | Add guard bands and conflict reporting |
| AI hype | Medium | Restrict AI to calibration/readout assistance |
| Protocol too complex | Medium | Start with minimal deterministic packet set |
| Dashboard distracts from core science | Medium | Build dashboard after simulator outputs are stable |
| Novelty not established | Medium | Treat as integration architecture until stronger prior-art review |
| Model that cannot fail | Critical | **Realized, then fixed.** The Phase 3 proxy pinned the proposed design at a constant fiber count and omitted the router's own dissipation, so it could only ever report a win. Phase 3b adds both terms and does report failure. Any future model must be checked for the same defect before its output is quoted |

## Prior art anchors from current research pass

These are not exhaustive. They are anchors for the first literature section.

1. Cryogenic CMOS for Qubit Control and Readout, CICC 2022, DOI: `10.1109/CICC53496.2022.9772841`.
   - Supports the need to move control/readout closer to qubits as systems scale beyond small qubit counts.
   - Notes conventional 50 ohm interfaces and thermalization stages.

2. 0.25 mW/qubit, 5.7-7.5 GHz Cryogenic CMOS Microwave Signal Selector Using Dual-Stage Injection-Locked Oscillator for Frequency-Multiplexed Qubit Control, VLSI Technology and Circuits 2025, DOI: `10.23919/VLSITechnologyandCir65189.2025.11075187`.
   - Supports cryogenic frequency-multiplexed control ideas and power-per-qubit constraints.

3. 13.3 A 6-to-8GHz 0.17mW/Qubit Cryo-CMOS Receiver for Multiple Spin Qubit Readout in 40nm CMOS Technology, ISSCC 2021, DOI: `10.1109/ISSCC42613.2021.9365848`.
   - Spin-qubit focused, but relevant for low-power GHz cryo-CMOS receiver feasibility.

4. Quasiparticle Poisoning of Superconducting Qubits from Resonant Absorption of Pair-breaking Photons, arXiv:2203.06577.
   - Supports caution around photon absorption and quasiparticle poisoning in superconducting qubits.

5. Lecocq et al., "Control and readout of a superconducting qubit using a photonic link", Nature 591, 575-579 (2021).
   - **Closest prior art to the core claim, and it was missing from this list.**
     An optical fiber link carrying qubit control and readout into a dilution
     refrigerator has already been demonstrated. This does not sink the project,
     but it does mean the optical-link-into-a-cryostat idea itself is not the
     contribution. Whatever is novel here has to be the packet protocol, the
     4 K routing/scheduling layer, or the open benchmark tooling - and each of
     those needs its own prior-art check.
   - Verify the citation details before publishing; recorded here from a
     recall-based pass, not a database query.

Still not done: a systematic database search or any patent landscape review.
Cryo-CMOS control ASICs (Intel Horse Ridge I/II and successors) and standard
frequency-multiplexed readout are both established practice and should be cited
as such, not treated as gaps.

## Current novelty status

**Downgraded from "unproven" to "the core architecture is prior art."** A research
pass on 2026-08-14 found a direct hit, and it was verified by fetching the patent
itself, not from a search snippet:

**US 12,079,690 B2 — "Integrating a cryostat that hosts qubits with electronics
for controlling the qubits", Rigetti and Co LLC, priority 2019-01-25, granted
2024-09-03.** Verbatim from the claims:

- *"at least one optical transmission line connecting the first electronic control module external to the vacuum chamber with the second electronic control module internal to the vacuum chamber"*
- *"configured to transmit, through a network, network packets to and from the controller"*
- *"wavelength division multiplexing circuitry configured to de-multiplex digital control signals received through the single optical transmission line, and multiplex digital readout signals"*
- *"a controller within the vacuum chamber, the controller configured to produce digital control signals for, and process digital readout signals of, the quantum computer processor"*

That is the optical trunk, the packet framing, the in-cryostat controller, the
readout uplink, and the WDM single-fibre argument — i.e. the whole of this
project's "core architecture" section, granted, five years before this work.

**The open-tooling fallback is also contested.** QIsim (ISCA 2023, open source)
already ships a 4 K device model that predicts per-access energy for 4 K CMOS
control interfaces. Claiming "no open tool exists for this" now requires a stated
delta against QIsim, not an assertion.

**One genuine open disagreement remains, and it is worth more than a novelty
claim.** Liu & Huang (arXiv:2606.10114, June 2026) build a 4 K photonic/CMOS
controller and deliberately keep waveform memory at **room temperature**, arguing
that is the lower-power choice. ColdLink-Q's macro-cache-at-4 K is the opposite
bet. That is a falsifiable, quantitative disagreement, and `budget.py` is built
to settle it — `macro_cache_mw` versus the link cost of not caching. Pursuing
that is a better use of this project than any novelty argument.

The honest positioning is therefore:

> This project independently re-derived an architecture that is already patented,
> and its contribution is not the architecture but the open, assumption-explicit
> budget model that shows where the architecture stops working — including a
> testable disagreement with published work about whether pulse memory belongs
> at 4 K or at 300 K.

Full evidence, with per-figure `[FETCHED]`/`[SNIPPET]` labels, in
`coldlink-q/docs/prior-art-and-datasheets.md`.

## What would make it stronger

- more complete prior-art search,
- patent landscape review,
- verified thermal calculations using manufacturer cable data,
- collaboration with a lab that can test one small interface path,
- hardware-in-the-loop using room-temperature RF instruments before cryogenic tapeout.
