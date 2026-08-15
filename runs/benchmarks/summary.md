# Phase 8 Benchmark Suite

One entry point regenerates every phase artifact, then checks the paper draft's tables cell by cell against freshly computed values. A number written in prose is a copy, and this is what stops the copy going stale.

**PASS** - 175 of 175 paper checks agree with the model, and 6 of 6 MVP criteria are met.

## MVP pass/fail criteria

From `docs/plan/08-validation-benchmarks.md`, answered from the artifacts.

| Criterion | Result | Evidence |
|---|---|---|
| simulator run is deterministic | PASS | two runs at seed 7 produce byte-identical traces |
| all assumptions are printed | PASS | budget_metrics.json carries assumption_provenance |
| invalid packets are rejected | PASS | a single flipped payload byte raises CrcError |
| invalid schedules are rejected | PASS | the invalid schedule reports valid=false while the valid one reports true |
| baseline vs proposed comparison is produced | PASS | runs/phase3_routing_thermal/routing_thermal_metrics.json |
| at least one failure case is demonstrated honestly | PASS | budget scenario `aggressive_upper_bound` reports feasible=false; the unguarded cache-pressure run reports matches_intent=false (30 hazards) |

## Coverage by group

| Group | Checks | Failed |
|---|---:|---:|
| `batching` | 30 | 0 |
| `cache` | 28 | 0 |
| `compiler` | 21 | 0 |
| `constants` | 9 | 0 |
| `docs` | 9 | 0 |
| `faults` | 13 | 0 |
| `packet_size` | 7 | 0 |
| `realistic_load` | 15 | 0 |
| `repo` | 5 | 0 |
| `rt_reduction` | 12 | 0 |
| `scaling_limit` | 5 | 0 |
| `scaling_limit_cause` | 5 | 0 |
| `sensitivity` | 16 | 0 |

## Regenerated artifacts

- `runs/phase2_demo/`
- `runs/phase3_routing_thermal/`
- `runs/phase3b_budgets/`
- `runs/phase4_waveform_router/`
- `runs/phase5_readout/`
- `runs/phase6_compiler/`
- `runs/phase8_faults/`
- `runs/benchmarks/claims_table.md` (16 claims)

## Claim boundary

This suite proves the paper matches the model. It does not prove the model matches reality - the model's constants are listed with their provenance in `runs/phase3b_budgets/budget_metrics.json`, and several are still assumptions. A green suite means no transcription drift, nothing more.
