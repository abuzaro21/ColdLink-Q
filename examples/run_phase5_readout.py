# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 5 demo: readout discrimination, drift, and the calibration loop.

This is a statistical model of IQ discrimination, NOT a simulation of quantum
measurement. There is no qubit state, no resonator and no measurement back-
action anywhere in it. Every fidelity printed below is a property of two assumed
Gaussian clouds; none of it is a predicted hardware readout fidelity.

The blocks that matter are the last two. The Monte Carlo fidelity is printed
beside a closed-form value computed from `math.erfc` with no sampling in it, so
a wrong sampling distribution shows up as a disagreement rather than as a
confident number. And the calibration loop is run over six scenarios chosen so
that four of them do NOT succeed - a loop that only ever reports recovery is
measuring nothing.

Run:
    python examples/run_phase5_readout.py
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import write_readout_artifacts  # noqa: E402


def main() -> None:
    run_dir = Path(__file__).resolve().parents[1] / "runs" / "phase5_readout"
    result = write_readout_artifacts(run_dir)

    baseline = result["baseline"]["report"]
    print("Baseline discrimination (assumed cloud geometry, arbitrary units):")
    print(
        f"  shots={baseline['shots']}  assignment_fidelity={baseline['assignment_fidelity']:.4f}  "
        f"accuracy={baseline['accuracy']:.4f}  clipped={baseline['clipped_fraction']:.4f}"
    )
    print(
        f"  confusion  prepared|0> -> {baseline['confusion'][0]}   "
        f"prepared|1> -> {baseline['confusion'][1]}"
    )

    print()
    print("SNR sweep - Monte Carlo against an independent closed form:")
    print(f"  {'sep':>6} {'sigma':>7} {'snr':>7} {'analytic':>10} {'measured':>10} {'delta':>9}")
    for row in result["snr_sweep"]:
        delta = row["measured_assignment_fidelity"] - row["analytic_assignment_fidelity"]
        print(
            f"  {row['cloud_separation']:>6.2f} {row['sigma']:>7.4f} {row['snr']:>7.3f} "
            f"{row['analytic_assignment_fidelity']:>10.4f} "
            f"{row['measured_assignment_fidelity']:>10.4f} {delta:>+9.4f}"
        )
    print("  -> the closed form does no sampling; agreement is evidence the sampler is right.")

    print()
    print("Frequency-multiplexed crowding on one feedline:")
    print(f"  {'qubits':>7} {'spacing_Hz':>13} {'crowding':>10} {'mean_shared':>12} {'worst_shared':>13} {'crowd_only':>11}")
    for row in result["multiplex_sweep"]:
        print(
            f"  {row['qubits']:>7} {row['tone_spacing_hz']:>13.3e} {row['max_crowding_score']:>10.4f} "
            f"{row['mean_fidelity_shared_power']:>12.4f} {row['worst_fidelity_shared_power']:>13.4f} "
            f"{row['mean_fidelity_crowding_only']:>11.4f}"
        )
    print("  -> shared power costs 1/sqrt(N) in separation; crowding is the smaller term until")
    print("     the tones approach a resonator linewidth of each other.")

    print()
    print("Calibration loop (four of these six do not succeed, by construction):")
    for name, outcome in result["calibration"].items():
        print(f"  {name:<42} {outcome['status']:<13} {outcome['reason']}")
    print(
        "  -> 'failed' at the default bound and 'failed' from width growth are DIFFERENT\n"
        "     failures: the first is a policy limit an operator can lift, the second is a\n"
        "     physics limit no bound can rescue. Lifting the bound separates them."
    )

    print()
    normal = result["compression"]["normal_mode"]
    debug = result["compression"]["debug_mode_10pct_raw"]
    print("Uplink compression, payload bits only (framing/CRC/HMAC live in budget.py):")
    print(
        f"  classified only    raw={normal['raw_bits_per_shot']} bits/shot -> "
        f"{normal['compressed_bits_per_shot']} bits/shot  = {normal['compression_ratio']:.1f}x"
    )
    print(
        f"  10% raw for debug  effective {debug['mixed_bits_per_shot']:.1f} bits/shot  "
        f"= {debug['mixed_compression_ratio']:.2f}x"
    )
    print("  -> shipping one shot in ten raw costs 400x of the 4000x saving. Debug mode is")
    print("     not a small perturbation on the uplink budget; it dominates it.")

    negative = result["negative_control_overlapping_clouds"]["report"]
    print()
    print("Negative control - clouds that genuinely overlap:")
    print(
        f"  assignment_fidelity={negative['assignment_fidelity']:.4f} "
        f"(a model that reported this as good would be broken)"
    )

    print()
    print(f"Artifacts written to {run_dir}")


if __name__ == "__main__":
    main()
