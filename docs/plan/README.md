# The original build plan

These eleven documents are the specification this repository was built against,
copied in unedited. They are dated **before** most of the results and they are
kept that way on purpose.

**Read them as a record of what was intended, not as a description of what
exists.** Several of their assumptions did not survive contact with the model,
and the interesting part is which ones:

- Doc 09 positions "transparent benchmark reporting and open tooling" as the
  contribution. The prior-art pass then found QIsim, which already occupies that
  niche and is more capable. See §2.1 of `../paper-draft.md`.
- Doc 00's architecture is claimed almost in full by US 12,079,690 B2 (Rigetti,
  granted 2024). The plan was written without knowing that.
- Doc 06's thermal proxy could not return a bad result. `budget.py` replaced it
  for that reason, and the room-temperature line reduction fell from 192x to 36x
  when the fibre count was derived instead of assumed.
- Doc 07 specifies eight dashboard views. Four exist. The report page names the
  ones that do not rather than omitting them.

`../../IMPLEMENTATION_STATUS.md` tracks what was actually built against each of
these, including the phases that were deferred and why.

| Doc | Subject |
|---|---|
| `00-plan-index.md` | Original index |
| `00-master-plan.md` | Architecture and phase breakdown |
| `01-protocol-spec-opqcp.md` | OPQCP wire format |
| `02-simulator-core.md` | Discrete-event kernel |
| `03-cold-waveform-router.md` | 4 K router resources |
| `04-readout-dsp-ai.md` | Readout DSP and calibration |
| `05-compiler-orchestrator.md` | Gate list to packets |
| `06-signal-routing-thermal-model.md` | Line count and thermal budget |
| `07-dashboard-observability.md` | The eight dashboard views |
| `08-validation-benchmarks.md` | MVP criteria and scenarios |
| `09-roadmap-risks-prior-art.md` | Roadmap and named risks |
| `10-paper-and-open-source-package.md` | Paper and packaging plan |
