# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 8 Scenario D: find out where this model stops working.

Doc 08 states Scenario D's purpose in four words: "discover when the
architecture fails." Six axes are swept from a healthy control point until a
stated criterion is violated.

Read the output with three things in mind:

1. Every point runs at five seeds and passes only if ALL five pass. The spread
   is printed so a threshold produced by one unlucky draw is visible as one.
2. A breaking point is reported only if the axis is monotone. A threshold read
   off a curve that improves somewhere is an artefact of the grid.
3. "none in range" is not "safe". It means the criterion held everywhere tested.

And the boundary that matters: this sweeps the MODEL. A breaking point here is
where this repository's assumptions stop meeting a criterion this repository
chose. It is not a hardware tolerance.

Run:
    python examples/run_phase8_faults.py
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import write_fault_artifacts  # noqa: E402


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    run_dir = root / "runs" / "phase8_faults"
    result = write_fault_artifacts(run_dir, config_dir=root / "configs")

    print(f"Scenario definitions read from: {result['scenario_source']}")
    print(f"Seeds per point: {result['seeds']}")
    print()

    print("Breaking points - the value at which any seed first violates the criterion:")
    print(f"  {'axis':<20} {'breaking point':>15}  {'monotone':<9} criterion")
    for axis in result["axes"]:
        point = "none in range" if axis["breaking_point"] is None else f"{axis['breaking_point']:g}"
        print(
            f"  {axis['axis']:<20} {point:>15}  "
            f"{('yes' if axis['monotonic'] else 'NO'):<9} {axis['criterion']}"
        )

    print()
    for axis in result["axes"]:
        print(f"{axis['axis']}  ({axis['metric']})")
        print(f"  {axis['reason']}")
        print(f"    {'value':>10} {'mean':>10} {'min':>10} {'max':>10} {'pass':>6}")
        for row in axis["rows"]:
            fmt = lambda v: "         -" if v is None else f"{v:>10.4f}"  # noqa: E731
            flag = "" if row["passed"] else "   <- fails"
            print(
                f"    {row['value']:>10g} {fmt(row['metric_mean'])} {fmt(row['metric_min'])} "
                f"{fmt(row['metric_max'])} {row['pass_fraction']:>6.2f}{flag}"
            )
        print()

    print("Scenarios A-D:")
    for scenario in result["scenarios"]:
        first = scenario["points"][0]
        link = first["link"]
        print(
            f"  {scenario['name']:<16} packets={scenario['packets']:>3} "
            f"executed={link['packets_executed']:>3}/{link['packets_sent']:<3} "
            f"rejected={link['packets_rejected']:>3} "
            f"overflows={link['queue_overflows']:>3} "
            f"peak_queue={link['peak_queue_depth']:>3} "
            f"readout_fidelity={first['readout']['assignment_fidelity']}"
        )
        print(f"                   {scenario['purpose']}")

    print()
    print(result["claim_boundary"])
    print()
    print(f"Artifacts written to {run_dir}")


if __name__ == "__main__":
    main()
