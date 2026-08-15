# 08 - Validation and Benchmark Suite

**Status: fully built.** `src/coldlinkq/benchmarks.py` + `examples/run_benchmarks.py`
implement the one-command runner, the six pass/fail criteria below, and the
claims table below. Everything this document asked for now exists:

| Planned here | State |
|---|---|
| Protocol reliability, scheduler correctness, wire-count scaling, thermal proxy, crosstalk stress, baseline comparison | covered by the phase artifacts the suite regenerates |
| Readout DSP, calibration loop | **built** - `readout.py`, Phase 5 |
| Fault injection sweep (jitter, packet error rate, queue depth, drift, SNR) | **built** - `faults.py`, six axes, five seeds per point. Router queue depth needed a new model; the router had no bounded queue |
| Config-file-driven scenarios A-D | **built** - `configs/scenario_*.json`, and a test asserts they are what actually runs rather than decoration beside a hardcoded list |
| `plots_or_dashboard_data.json` | **superseded** - `report.py` renders the artifacts directly to static HTML. A JSON intermediate for a renderer that reads the artifacts anyway would be a file nothing consumes |

This header is a status annotation added after the fact. The rest of the
document is the original specification, unedited.

The suite adds one thing this document did not ask for, which turned out to
matter more than several things it did: it audits `docs/paper-draft.md` against
the artifacts cell by cell. Every number in the paper is a hand transcription,
and this project has already shipped stale transcriptions (a 10-qubit limit that
was 17, a 4472-qubit bound that was 1959) that nothing detected.

## Purpose

Turn the architecture from an idea into a reproducible engineering claim.

The benchmark suite is the most important credibility layer.

## Benchmark families

| Benchmark | Tests |
|---|---|
| Protocol reliability | CRC, replay, late packets, jitter, BER injection |
| Scheduler correctness | resource conflicts, missed deadlines, invalid overlaps |
| Wire-count scaling | 16, 64, 256, 1024 qubit tile projections |
| Thermal proxy | heat-risk comparison under stated line assumptions |
| Crosstalk stress | simultaneous gates under coupling matrix |
| Readout DSP | IQ classification under SNR/drift/frequency crowding |
| Calibration loop | recovery from artificial amplitude/phase drift |
| Fault injection | optical packet loss, clock slip, router queue overflow |
| Baseline comparison | conventional warm-AWG model vs proposed architecture |

## Standard scenarios

### Scenario A: 16-qubit MVP

Purpose: prove the simulator works end to end.

Expected output:

- compiled circuit,
- packet trace,
- router execution log,
- readout results,
- line-count comparison,
- summary report.

### Scenario B: 64-qubit tile

Purpose: show at least 10x reduction in room-temperature penetrations under conservative assumptions.

### Scenario C: 256-qubit scaling stress

Purpose: find router resource bottlenecks, not pretend everything scales perfectly.

### Scenario D: fault-injection sweep

Purpose: discover when the architecture fails.

Parameters:

- optical jitter,
- packet error rate,
- router queue depth,
- crosstalk coupling,
- drift speed,
- readout SNR.

## Output artifacts

Each benchmark run must produce:

```text
metrics.json
trace.jsonl
summary.md
claims_table.md
plots_or_dashboard_data.json
```

## Claims table format

| Claim | Evidence source | Status |
|---|---|---|
| 10x fewer room-temperature lines in 64-qubit scenario | simulator line-count model | measured in simulation |
| No missed deadlines in Scenario A | simulator trace | measured in simulation |
| Direct optical control is risky | prior art / physics argument | externally supported, not experimentally measured here |
| Physical qubit fidelity preserved | not measured | unclaimed |

## Pass/fail criteria for MVP

The MVP passes only if:

- simulator run is deterministic,
- all assumptions are printed,
- invalid packets are rejected,
- invalid schedules are rejected,
- baseline vs proposed comparison is produced,
- at least one failure case is demonstrated honestly.

All six criteria are evaluated by `evaluate_mvp_criteria()` from the artifacts,
not by a developer ticking boxes, and reported in `runs/benchmarks/summary.md`.
Determinism and packet rejection are re-executed live because no artifact
records them. Measured 2026-08-14: **6 of 6 met.**

## Acceptance

Phase 8 is complete when the benchmark suite can generate a report that a third party can reproduce from config files alone.

**Partially met.** One command reproduces the whole report
(`examples/run_benchmarks.py`) and it exits non-zero on any disagreement. It is
not driven "from config files alone" - scenario parameters are function
arguments. That gap is real and is the honest reason this phase is marked
partial rather than done.
