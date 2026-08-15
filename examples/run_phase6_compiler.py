# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 6 demo: compile circuits to OPQCP packets and execute them for real.

Three circuits are compiled, then every packet is pushed through the actual
Phase 2 simulator (warm controller -> optical link -> 4 K router) and the router's
own trace is checked operation by operation against what the compiler intended.
"Packets executed" is not evidence that the right pulses ran, so the check
compares macro ids, not counts.

The last block is deliberately a failure demonstration: with the cache guard
turned off, the router executes the WRONG macros and reports complete success
while doing it.

Run:
    python examples/run_phase6_compiler.py
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import write_compiler_artifacts  # noqa: E402


def main() -> None:
    run_dir = Path(__file__).resolve().parents[1] / "runs" / "phase6_compiler"
    result = write_compiler_artifacts(run_dir)

    print("Circuit compile + end-to-end simulator run:")
    for circuit in result["circuits"]:
        metrics = circuit["compile"]["metrics"]
        sim = circuit["simulate"]
        verification = sim["verification"]
        print(
            f"  {circuit['name']:<20} ops={metrics['operation_count']:>3} "
            f"layers={metrics['layer_count']:>3} packets={metrics['total_packets']:>3} "
            f"bytes={metrics['total_wire_bytes']:>6} "
            f"cache_hit={metrics['macro_cache']['hit_rate']:.3f} "
            f"valid={str(metrics['schedule_valid']):<5} "
            f"executed_as_intended={sim['matches_intent']} "
            f"({verification['matched']}/{verification['expected']} ops matched)"
        )

    print()
    print("Batched vs unbatched emission of the SAME circuit (ghz_16q):")
    for row in result["batching_sweep"]:
        print(
            f"  ops/packet={row['ops_per_packet']:>3}  packets={row['total_packets']:>3}  "
            f"total_bytes={row['total_wire_bytes']:>6}  exec_bytes={row['execution_wire_bytes']:>6}  "
            f"total_ratio={row['compression_vs_unbatched_total']:>7.4f}x  "
            f"exec_ratio={row['compression_vs_unbatched_execution']:>7.4f}x"
        )

    study = result["cache_pressure_study"]
    print()
    print(
        f"Cache-pressure study on {study['circuit']} "
        f"(macro_cache_size={study['macro_cache_size']}, ops_per_packet={study['ops_per_packet']}):"
    )
    for label in ("guarded", "unguarded"):
        block = study[label]
        print(
            f"  {label:<10} hazards={block['cache_hazards']:>3}  splits={block['batches_split_for_cache']:>3}  "
            f"reloads={block['reloads']:>3}  exec_packets={block['execution_packets']:>3}  "
            f"mismatched_ops={len(block['verification']['mismatches']):>3}  "
            f"router_blocked_ops={block['verification']['router_blocked_ops']:>3}  "
            f"executed_as_intended={block['matches_intent']}"
        )
    print(
        "  -> a RUN_BATCH op names a cache SLOT, not a macro. The unguarded run evicts slots its\n"
        "     own open batch still references. This originally executed the WRONG pulses with\n"
        "     every router counter clean (30 mismatched ops, 0 blocked); BatchOp.slot_epoch now\n"
        "     turns those into explicit refusals, so the same run fails loudly instead."
    )

    print()
    print(f"Artifacts written to {run_dir}")


if __name__ == "__main__":
    main()
