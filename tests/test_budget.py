# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (  # noqa: E402
    LinkBudgetConfig,
    PowerBudgetConfig,
    aggressive_scenario,
    compare_architectures,
    evaluate_architecture,
    evaluate_link_budget,
    evaluate_power_budget,
    find_scaling_limit,
    measured_packet_bytes,
    optimistic_power_config,
    sensitivity_analysis,
    streaming_baseline_bps,
    write_budget_artifacts,
)


class PacketSizeTests(unittest.TestCase):
    def test_packet_sizes_come_from_the_real_encoder(self):
        raw = measured_packet_bytes(authenticated=False)
        authed = measured_packet_bytes(authenticated=True)
        self.assertEqual(raw["run_macro_bytes"], 57)
        self.assertEqual(
            authed["run_macro_bytes"] - raw["run_macro_bytes"],
            16,
            "HMAC tag must cost exactly AUTH_TAG_LEN bytes on the wire",
        )


class LinkBudgetTests(unittest.TestCase):
    def test_fiber_count_grows_with_qubit_count(self):
        small = evaluate_link_budget(16)["fibers_required"]
        large = evaluate_link_budget(4096)["fibers_required"]
        self.assertGreater(
            large,
            small,
            "a trunk sized from the packet rate cannot be constant in N - that was the Phase 3 defect",
        )

    def test_link_budget_can_fail_on_feedthrough_count(self):
        config = LinkBudgetConfig(max_fibers=1)
        result = evaluate_link_budget(100_000, config)
        self.assertFalse(result["feasible"])
        self.assertEqual(result["limiting_factor"], "optical_feedthrough_count")

    def test_batching_reduces_required_lanes(self):
        unbatched = evaluate_link_budget(1024, LinkBudgetConfig(ops_per_packet=1))
        batched = evaluate_link_budget(1024, LinkBudgetConfig(ops_per_packet=16))
        self.assertLess(batched["total_lanes"], unbatched["total_lanes"])

    def test_macro_caching_alone_is_worth_less_than_one_order_of_magnitude(self):
        """Measured, and it contradicts the architecture's implied selling point.

        With one packet per operation - which is what the Phase 1 encoder does,
        and the only thing ``01-protocol-spec-opqcp.md`` specifies - macro caching
        buys about 9x over raw waveform streaming, not the orders of magnitude the
        design narrative assumes. 256 qubits still needs ~780 Gb/s downlink.
        Batching is what actually unlocks the win; see the next test.
        """

        packets = evaluate_link_budget(256)["total_bps"]
        streaming = streaming_baseline_bps(256)["streaming_bps"]
        gain = streaming / packets
        self.assertGreater(gain, 5.0)
        self.assertLess(
            gain,
            20.0,
            "if this rises above 20x without ops_per_packet changing, an assumption drifted",
        )

    def test_batching_is_what_buys_the_order_of_magnitude(self):
        """RUN_BATCH at 16 ops gives 60.5x, not the 137.9x an earlier model claimed.

        That earlier number came from dividing a single-operation packet size by
        the batch size, which ignores the header, CRC and HMAC tag a batch frame
        still pays once. Measured against ``batch_frame_bytes`` the real gain is
        60.5x at 16 ops, against an 80.2x asymptote set by the 8-byte op record.
        """

        streaming = streaming_baseline_bps(256)["streaming_bps"]
        batched = evaluate_link_budget(256, LinkBudgetConfig(ops_per_packet=16))["total_bps"]
        gain = streaming / batched
        self.assertGreater(gain, 50.0)
        self.assertLess(gain, 70.0)


class PowerBudgetTests(unittest.TestCase):
    def test_realistic_scenario_fails_at_256_qubits(self):
        link = evaluate_link_budget(256)
        power = evaluate_power_budget(256, link)
        self.assertFalse(
            power["feasible"],
            "the model must be able to return a negative result; if this passes, check cooling_budget_w",
        )
        self.assertEqual(power["limiting_factor"], "4K_cooling_budget")

    def test_power_terms_sum_to_total(self):
        link = evaluate_link_budget(64)
        power = evaluate_power_budget(64, link)
        self.assertAlmostEqual(sum(power["terms_mw"].values()), power["total_mw"], places=3)

    def test_router_active_power_is_reported_and_nonzero(self):
        link = evaluate_link_budget(16)
        power = evaluate_power_budget(16, link)
        self.assertGreater(
            power["total_mw"],
            0.0,
            "active 4 K dissipation is the term thermal.py omits; it must never be zero here",
        )
        self.assertIn(power["dominant_term"], power["terms_mw"])


class ScalingLimitTests(unittest.TestCase):
    def test_limit_is_a_real_boundary(self):
        limit = find_scaling_limit()
        low = limit["max_feasible_qubits"]
        high = limit["first_infeasible_qubits"]
        self.assertEqual(high, low + 1)
        self.assertTrue(evaluate_architecture(low).feasible)
        self.assertFalse(evaluate_architecture(high).feasible)

    def test_scenarios_are_ordered_realistic_optimistic_aggressive(self):
        realistic = find_scaling_limit()["max_feasible_qubits"]
        optimistic = find_scaling_limit(None, optimistic_power_config())["max_feasible_qubits"]
        link, power = aggressive_scenario()
        aggressive = find_scaling_limit(link, power)["max_feasible_qubits"]
        self.assertLess(realistic, optimistic)
        self.assertLess(optimistic, aggressive)

    def test_even_the_upper_bound_is_finite(self):
        link, power = aggressive_scenario()
        limit = find_scaling_limit(link, power)
        self.assertIsNotNone(limit["max_feasible_qubits"])
        self.assertLess(
            limit["max_feasible_qubits"],
            1_000_000,
            "if stacking every favourable assumption gives no limit at all, a constraint is missing",
        )

    def test_sensitivity_identifies_cooling_budget_as_top_mover(self):
        rows = sensitivity_analysis()
        self.assertEqual(rows[0]["parameter"], "power.cooling_budget_w")
        self.assertGreater(rows[0]["limit_gain"], 1.0)


class ThermalIntegrationTests(unittest.TestCase):
    def test_derived_fibers_shrink_the_claimed_reduction_at_scale(self):
        naive = compare_architectures(1024)
        budgeted = compare_architectures(1024, derive_fibers=True)
        self.assertEqual(naive["fiber_count_source"], "constant_assumption")
        self.assertEqual(budgeted["fiber_count_source"], "derived_from_packet_rate")
        self.assertLess(
            budgeted["line_reduction_factor_rt"],
            naive["line_reduction_factor_rt"],
            "sizing the trunk from the real packet rate must cost the headline number",
        )

    def test_budgeted_comparison_carries_the_active_power_verdict(self):
        budgeted = compare_architectures(256, derive_fibers=True)
        self.assertIn("active_4k_verdict", budgeted)
        self.assertFalse(budgeted["active_4k_verdict"]["feasible"])


class ArtifactTests(unittest.TestCase):
    def test_budget_artifacts_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "budgets"
            result = write_budget_artifacts(run_dir, [16, 64])
            metrics = json.loads((run_dir / "budget_metrics.json").read_text())
            self.assertEqual(
                set(metrics["scenarios"]),
                {
                    "realistic",
                    "realistic_batched",
                    "optimistic",
                    "optimistic_batched",
                    "aggressive_upper_bound",
                },
            )
            self.assertIn("sensitivity", metrics)
            self.assertIn("batching_sweep", metrics)
            summary = (run_dir / "summary.md").read_text()
            self.assertIn("Claim boundary", summary)
            self.assertIn("Scaling limit", summary)
            self.assertEqual(len(result["scenarios"]["realistic"]["sweep"]), 2)


if __name__ == "__main__":
    unittest.main()


class CachePlacementTests(unittest.TestCase):
    """The falsifiable disagreement: pulse memory at 4 K or at 300 K?"""

    def test_cache_at_4k_wins_under_current_assumptions(self):
        from coldlinkq import cache_placement_comparison

        rows = cache_placement_comparison()
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(
                row["winner"],
                "cache_at_4k",
                f"placement verdict flipped at {row['qubits']} qubits - that is a finding, "
                "not a test to relax",
            )

    def test_the_300k_arm_really_does_move_cost_to_the_link(self):
        """Guard against the arms being accidentally identical."""

        from coldlinkq import cache_placement_comparison

        row = cache_placement_comparison([256])[0]
        self.assertEqual(row["memory_at_300k"]["sram_mw"], 0.0)
        self.assertGreater(
            row["memory_at_300k"]["serdes_mw"],
            row["cached_4k"]["serdes_mw"] * 5,
            "shipping recipes instead of slot references must cost materially more link energy",
        )
        self.assertGreater(row["memory_at_300k"]["fibers"], row["cached_4k"]["fibers"])

    def test_breakeven_is_reported_and_far_above_the_assumed_value(self):
        """The deciding constant is assumed, so the margin IS the result."""

        from coldlinkq import PowerBudgetConfig, cache_placement_comparison

        assumed = PowerBudgetConfig().sram_mw_per_kb
        for row in cache_placement_comparison():
            breakeven = row["sram_breakeven_mw_per_kb"]
            self.assertIsNotNone(breakeven)
            self.assertGreater(
                breakeven / assumed,
                10.0,
                "if the margin drops below 10x, the verdict is inside the error bar of an "
                "unmeasured constant and must not be stated as a conclusion",
            )

    def test_verdict_survives_the_measured_sram_upper_bound(self):
        """The margin that actually counts, against real silicon rather than an assumption.

        Prathapan et al. (ESSCIRC 2022) measured a 32 KB SRAM in a 14 nm FinFET
        AWG at 4 K with an 8-16 mW digital block, i.e. <= 0.5 mW/KB including the
        state machine, datapath and serializer sharing that budget. If the
        break-even ever falls below that bound, the placement verdict is no
        longer supported by measurement and must stop being stated as one.
        """

        from coldlinkq import (
            SRAM_MEASURED_UPPER_MW_PER_KB,
            LinkBudgetConfig,
            cache_placement_comparison,
            optimistic_power_config,
        )

        rows = cache_placement_comparison(
            (16, 64, 256, 1024),
            LinkBudgetConfig(ops_per_packet=32),
            optimistic_power_config(),
        )
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["sram_measured_upper_mw_per_kb"], SRAM_MEASURED_UPPER_MW_PER_KB)
            self.assertTrue(
                row["survives_measured_upper_bound"],
                f"at {row['qubits']} qubits the break-even "
                f"({row['sram_breakeven_mw_per_kb']}) fell to or below the measured "
                f"upper bound ({SRAM_MEASURED_UPPER_MW_PER_KB}) - that is a finding, "
                "not a test to relax",
            )

    def test_the_measured_margin_is_reported_honestly_not_as_the_assumption_margin(self):
        """Guard against quoting ~18x when the defensible number is under 2x.

        18x is the ratio to an invented constant. The ratio to measured silicon
        is what a reader should be given, and it is an order of magnitude smaller.
        """

        from coldlinkq import (
            SRAM_MEASURED_UPPER_MW_PER_KB,
            LinkBudgetConfig,
            cache_placement_comparison,
            optimistic_power_config,
        )

        row = cache_placement_comparison(
            [256], LinkBudgetConfig(ops_per_packet=32), optimistic_power_config()
        )[0]
        measured_margin = row["sram_breakeven_mw_per_kb"] / SRAM_MEASURED_UPPER_MW_PER_KB
        self.assertGreater(measured_margin, 1.0)
        self.assertLess(
            measured_margin,
            5.0,
            "this margin is deliberately modest; if it grows past 5x check whether "
            "the bound or the model drifted rather than celebrating",
        )

    def test_a_worse_than_measured_sram_still_flips_the_verdict(self):
        """The bound is not a floor under the answer - the model can still say no."""

        from coldlinkq import (
            LinkBudgetConfig,
            cache_placement_comparison,
            optimistic_power_config,
            replace_power,
        )

        rows = cache_placement_comparison(
            [256],
            LinkBudgetConfig(ops_per_packet=32),
            replace_power(optimistic_power_config(), sram_mw_per_kb=2.0),
        )
        self.assertEqual(rows[0]["winner"], "memory_at_300k")

    def test_verdict_flips_if_4k_sram_is_bad_enough(self):
        """The comparison must be able to reach the OTHER answer.

        A model that returns 'cache at 4 K' for every possible input is not
        settling the disagreement, it is asserting one side of it.
        """

        from coldlinkq import (
            LinkBudgetConfig,
            cache_placement_comparison,
            optimistic_power_config,
            replace_power,
        )

        terrible_sram = replace_power(optimistic_power_config(), sram_mw_per_kb=5.0)
        rows = cache_placement_comparison(
            [256], LinkBudgetConfig(ops_per_packet=32), terrible_sram
        )
        self.assertEqual(rows[0]["winner"], "memory_at_300k")
