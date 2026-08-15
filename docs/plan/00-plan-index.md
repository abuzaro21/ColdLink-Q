# Quantum Interface Build Plan

This folder contains a practical, software-first roadmap for building what we can build now: a protocol, simulator, compiler/orchestrator, signal-routing model, dashboard, and validation suite for an Optical Packet Trunk + Cryogenic Waveform Router architecture.

The documents are written in English so they can later become a public technical spec, paper draft, or open-source project documentation.

## Important honesty boundary

This is not a claim that we have built cryogenic hardware. The goal is to create a rigorous engineering package that a lab or startup can evaluate before hardware tapeout:

- deterministic protocol specification,
- reproducible simulator,
- thermal and routing budget model,
- waveform-router architecture,
- readout and calibration pipeline,
- benchmark scenarios,
- paper and open-source release plan.

## Folder contents

| File | Purpose |
|---|---|
| `00-master-plan.md` | Full architecture and build strategy |
| `01-protocol-spec-opqcp.md` | Optical Packet Quantum Control Protocol draft |
| `02-simulator-core.md` | Event-driven simulator design |
| `03-cold-waveform-router.md` | 4 K waveform router model |
| `04-readout-dsp-ai.md` | Readout DSP, classification, and calibration loop |
| `05-compiler-orchestrator.md` | Gate compiler and multi-agent orchestration plan |
| `06-signal-routing-thermal-model.md` | Wire-count, heat-load, and routing-conflict model |
| `07-dashboard-observability.md` | UI/dashboard requirements |
| `08-validation-benchmarks.md` | Tests, benchmark scenarios, and acceptance metrics |
| `09-roadmap-risks-prior-art.md` | Work phases, risks, claims policy, prior art |
| `10-paper-and-open-source-package.md` | Paper outline and OSS packaging strategy |
| `pdf/` | PDF exports of the same documents |

## Recommended build order

1. `01-protocol-spec-opqcp.md`
2. `02-simulator-core.md`
3. `06-signal-routing-thermal-model.md`
4. `03-cold-waveform-router.md`
5. `04-readout-dsp-ai.md`
6. `05-compiler-orchestrator.md`
7. `07-dashboard-observability.md`
8. `08-validation-benchmarks.md`
9. `10-paper-and-open-source-package.md`

## Project name candidates

- OPQCP: Optical Packet Quantum Control Protocol
- CryoWave Router
- QuantaLink Simulator
- ColdLink-Q
- PhotonTrunk-Q
