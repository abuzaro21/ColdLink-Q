# 10 - Paper and Open-Source Package Plan

**Status: Phase 9 draft written.** The paper draft lives at
`coldlink-q/docs/paper-draft.md` and every number in it is a transcription of a
file under `coldlink-q/runs/`, regenerated 2026-08-14.

This document is the *plan* for that paper and the release around it. It has been
rewritten because the project's conclusion changed after the plan was first
written: **the architecture is prior art** (US 12,079,690 B2), so a paper framed
around architectural novelty is not writable. The framing below is the one that
survives the prior-art pass.

## Goal

Release a credible open-source model and an honest architecture paper. Prove
engineering seriousness without claiming hardware validation we do not have, and
without claiming novelty a granted patent already holds.

## Repository structure: proposed vs actual

The structure below was the plan. The right-hand column is what exists.

```text
coldlink-q/
  README.md                  present
  IMPLEMENTATION_STATUS.md   present (not in the original plan; the claim ledger)
  docs/
    protocol.md              present
    paper-draft.md           present  <- Phase 9 deliverable
    prior-art-and-datasheets.md  present (supersedes the planned prior-art.md)
    architecture.md          NOT WRITTEN - README + paper cover it
    assumptions.md           NOT WRITTEN - assumption ledger lives in
                             budget.py provenance tags and is emitted into
                             runs/phase3b_budgets/budget_metrics.json
  schema/
    opqcp-packet.schema.json present
  src/coldlinkq/
    protocol.py              present
    simulator.py             present
    thermal.py               present
    budget.py                present (not in the original plan; the falsifier)
    waveform.py              present
    compiler.py              present
    benchmarks.py            present (Phase 8 suite + paper audit)
    readout.py               NOT WRITTEN - Phase 5, deliberately deferred
  configs/                   NOT WRITTEN - qubit counts are script arguments
  circuits/examples/         NOT WRITTEN - circuits are builders in compiler.py
  benchmarks/scenarios/      NOT WRITTEN - the Phase 8 suite exists
                             (src/coldlinkq/benchmarks.py,
                             examples/run_benchmarks.py) but takes function
                             arguments, not scenario config files
  runs/                      present: phase2_demo, phase3_routing_thermal,
                             phase3b_budgets, phase4_waveform_router,
                             phase6_compiler, benchmarks
  dashboard/                 NOT WRITTEN - Phase 7
  tests/                     present, 139 tests
```

Do not "fix" the missing directories by creating empty ones. Each absence above
is either a deferred phase or a decision that a config file would add ceremony
without adding a capability.

## Paper title

Chosen: **ColdLink-Q: an assumption-explicit budget model for optically-trunked
cryogenic quantum control, and where it stops working.**

The three original candidates all led with the architecture, which is the part
that is patented. The title has to lead with the model, because the model is the
contribution.

## Paper outline (as written)

1. Abstract
2. Problem: wiring, heat, EMI, routing conflicts
3. **What is not novel, stated up front** - the prior-art table, before any result
4. What we built
5. The falsifier: link and 4 K power budgets, with the provenance ledger
6. Results: scaling limit, honest fibre sizing, batching saturation, sensitivity
7. The cache-placement disagreement, reported as a break-even
8. A protocol hazard found by building the compiler
9. Other measured results
10. Limitations
11. Reproduction
12. Conclusion
13. References

Changes from the original outline, and why:

- **Prior art moved from section 12 to section 3.** Burying a granted patent in
  "related work" after eleven sections of results reads as concealment.
- **"Readout/DSP/calibration model" removed.** Phase 5 is unbuilt; the outline
  cannot promise a section the repository cannot fill.
- **"Limitations and hardware validation path" split.** Limitations is a numbered
  list of eight bounded statements, not a paragraph of hedging.
- **A break-even section added.** The cache-placement result is the only
  falsifiable disagreement with published work this project produced, and it is
  worth more than the novelty claim it replaces.

## What the paper claims

Honest claims, all of which the repository can produce on demand:

- We define a packet protocol and measure its real wire sizes.
- We release a budget model that can and does return `feasible = false`.
- We report a scaling limit of 17 qubits realistic, 1959 stacked-favourable.
- We show that sizing the optical trunk from the real packet rate cuts the
  claimed line reduction at 1024 qubits from 192x to 36x.
- We show optical link capacity is inert in the sensitivity analysis.
- We report a falsifiable disagreement about 4 K vs 300 K pulse memory, as a
  break-even rather than a verdict, because the deciding constant is ungrounded.
- We report a silent wrong-pulse protocol hazard we introduced, measured, and
  closed for zero wire cost.

Claims explicitly forbidden:

- Any novelty claim for the architecture, the optical trunk, the packet framing,
  or the in-cryostat controller. US 12,079,690 B2 holds all four.
- "No open tool exists for this." QIsim (ISCA 2023) exists. Any tooling claim
  requires a stated delta against it.
- Any fidelity, decoherence, or noise-immunity claim. There is no quantum state
  anywhere in the repository.
- Any thermal claim from `thermal_proxy_score` alone. It omits the router's own
  dissipation, which is the dominant term.
- AI filtering quantum noise. Nothing in this project does that.

## Open-source value, restated

The architecture is not the offer. The offer is:

- an assumption ledger with provenance tags, machine-readable in the run JSON,
- a model that returns infeasible and names the binding constraint,
- a break-even calculation for the one constant nobody has published,
- a protocol whose failure modes are measured rather than asserted,
- reproducible runs with no dependencies beyond the standard library.

## First public release checklist

| Item | Status |
|---|---|
| Reproducible install/run instructions | done - README, one command, no dependencies |
| No secret keys or private data | done - nothing in the repo reads a credential |
| Deterministic example benchmark | done - `examples/run_benchmarks.py`, and determinism is one of the six MVP criteria it checks |
| Clear limitations section | done - paper §9, plus a claim boundary in every `summary.md` |
| Citation list | done - paper §11, evidence in `prior-art-and-datasheets.md` |
| Claims table | done - generated into `runs/benchmarks/claims_table.md`, numbers read back out of the artifacts |
| Licence file | done - **Apache-2.0**, `coldlink-q/LICENSE` + `NOTICE`, copyright 2026 Ibrahem Marwani. Two-line SPDX header on every `.py`; the paper's licence row and a scan for unheadered files are both audited by the Phase 8 suite |
| Generated PDF report | not done - Markdown only |
| Issue templates for assumptions and model corrections | not done |

## Demo script

Five minutes, reflecting what actually runs:

1. `run_phase6_compiler.py` - compile a 16-qubit GHZ circuit to OPQCP packets.
2. Show the packet trace and the measured wire sizes.
3. Run it on the event simulator; show executed-as-intended = True.
4. Re-run under cache pressure with the epoch guard off; show 30 refusals that
   used to be 30 silent wrong pulses.
5. `run_phase3b_budgets.py` - show the model reporting `feasible = false` at
   64 qubits and the scaling limit at 17.
6. Show the sensitivity table: ten times the optical lane rate changes nothing.
7. Show the cache-placement break-even and say plainly which constant is missing.

Note what this demo does **not** do: it does not show a 10x line reduction as a
headline. That number is real on the line-count axis and meaningless without the
power verdict beside it.

## Acceptance

The package is ready to share when a third party can clone it, run one command,
and regenerate every table in `docs/paper-draft.md`.

**Met.** `python examples/run_benchmarks.py` regenerates every artifact and
audits all 142 checked cells of the paper against it, exiting non-zero on any
disagreement. Verified 2026-08-14: 142 of 142 agree, 6 of 6 MVP criteria met.

**No blocking items remain.** The licence was the last one and is now in place:
Apache-2.0, `coldlink-q/LICENSE` and `NOTICE`, copyright 2026 Ibrahem Marwani.

## Licence choice, and one thing it does not do

Apache-2.0 over MIT, for the patent grant in Section 3 and the defensive
termination clause, plus Section 4(b)'s change-marking requirement, which suits a
project whose value is claim provenance: a fork that alters a constant has to say
it modified files.

**It does not protect anyone from Rigetti.** Section 3 grants patent rights held
by *contributors* to this work. No open-source licence can reach a third party's
patent, and US 12,079,690 B2 is unaffected by the terms this repository ships
under. What Apache-2.0 gives is an explicit grant *outward from the copyright
holder* — which matters here precisely because the subject matter is patentable
and the holder might one day hold a patent reading on it. That grant is
irrevocable, which is a real cost accepted knowingly. `NOTICE` states this
scoping in plain language so no reader has to infer it.

Repository scoping: the licence covers `coldlink-q/` only. The surrounding
repository root carries no licence, and `graphify-8/` is vendored MIT. MIT is
one-way compatible into an Apache-2.0 project, so nothing conflicts.

Headers are two-line SPDX (`# SPDX-License-Identifier: Apache-2.0`) rather than
the Apache appendix boilerplate. The appendix form is recommended, not required;
SPDX is what licence scanners read, and 13 lines of legalese above a module
docstring buries the part a reader needs.
