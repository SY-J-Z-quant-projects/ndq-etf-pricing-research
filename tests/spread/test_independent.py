"""Independent numerical checks; synthetic fixtures are not market evidence.

The Fraction oracle computes outward tick rounding independently of Decimal
division/rounding and exercises values beyond normal binary-float precision.
"""
import copy
import json
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path
import random
import unittest

from src.spread import (
    COMPONENTS, calculate_costs, cost_decomposition, fixed_fee_gap_bound,
    fixed_fee_scenarios, make_quotes,
)

D = Decimal
ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC = {
    "id": "independent_synthetic",
    "K_E_aud": "1000000", "fixed_creation_fee_aud": "100",
    "variable_creation_rate": ".0002", "margin_one_side_rate": ".0003",
    "basis_full_rate": ".0004", "F_E_points": "100",
    "futures_full_spread_points": ".5", "X_E_usd_per_aud": "1",
    "fx_full_spread_usd_per_aud": ".0002", "tick_aud": ".01",
}
FUTURE = {"bid": "99.75", "ask": "100.25", "mid": "100", "quote_valid": True}
FX = {"bid": ".9999", "ask": "1.0001", "mid": "1", "quote_valid": True}


def packet(**updates):
    rates = dict.fromkeys(COMPONENTS, D(0))
    rates.update(updates)
    with localcontext() as ctx:
        ctx.prec = 200
        total = sum(rates.values(), D(0))
    return {**rates, "total_one_side_rate": total, "valid": True, "invalid_reason": ""}


def scenario_pair():
    rows = fixed_fee_scenarios("100", SYNTHETIC, FUTURE, FX)
    return tuple(next(r for r in rows if r["quote_model_id"] == "Q0"
                      and r["fixed_fee_scenario"] == scenario)
                 for scenario in ("n1", "no_fixed_fee"))


class IndependentTickTests(unittest.TestCase):
    def assert_fraction_oracle(self, value, rate, tick):
        result = make_quotes(value, rate, tick)
        self.assertTrue(result["quote_valid"], result)
        v, h, t = (Fraction(D(x)) for x in (value, rate, tick))
        b, a = v * (1 - h), v * (1 + h)
        b_units, a_units = b / t, a / t
        expected_bid = (b_units.numerator // b_units.denominator) * t
        expected_ask = -(-a_units.numerator // a_units.denominator) * t
        self.assertEqual(Fraction(result["bid_raw_aud"]), b)
        self.assertEqual(Fraction(result["ask_raw_aud"]), a)
        self.assertEqual(Fraction(result["bid_tick_aud"]), expected_bid)
        self.assertEqual(Fraction(result["ask_tick_aud"]), expected_ask)
        self.assertLessEqual(abs(Fraction(result["center_tick_aud"]) - v), t / 2)
        extra = expected_ask - expected_bid - 2 * v * h
        self.assertGreaterEqual(extra, 0)
        self.assertLess(extra, 2 * t)

    def test_exact_grid_and_real_arbitrarily_near_boundary(self):
        for h in (".0001", ".00010000000000000001", ".00009999999999999999",
                  ".00010000000000000000000000000000000000000000000000000000000000000000001",
                  ".00009999999999999999999999999999999999999999999999999999999999999999999"):
            with self.subTest(rate=h):
                self.assert_fraction_oracle("100", h, ".01")
        self.assertEqual(make_quotes(100, ".0001", ".01")["bid_tick_aud"], D("99.99"))
        outside = make_quotes(100, ".00010000000000000001", ".01")
        self.assertEqual((outside["bid_tick_aud"], outside["ask_tick_aud"]),
                         (D("99.98"), D("100.02")))

    def test_zero_cost_off_grid_retains_tick_width(self):
        q = make_quotes("100.005", 0, ".01")
        self.assertEqual((q["bid_tick_aud"], q["ask_tick_aud"]), (D("100.00"), D("100.01")))
        self.assertEqual(q["center_tick_aud"], D("100.005"))
        self.assertEqual(q["spread_raw_aud"], 0)
        self.assertEqual(q["rounding_extra_width_aud"], D(".01"))

    def test_seeded_fraction_oracle_noncent_ticks_and_low_global_precision(self):
        rng = random.Random(440026)
        cases = [(f"{rng.randrange(1000, 1000000) / 1000:.3f}",
                  f"{rng.randrange(0, 20000) / 1000000:.6f}",
                  rng.choice((".01", ".05", ".125"))) for _ in range(750)]
        with localcontext() as ctx:
            ctx.prec = 6
            for v, h, t in cases:
                self.assert_fraction_oracle(v, h, t)

    def test_invalid_scalar_inputs_are_marked_unavailable(self):
        for value in (None, True, 0, -1, "NaN", "Infinity", "not-a-number"):
            with self.subTest(value=value):
                q = make_quotes(value, ".0001", ".01")
                self.assertFalse(q["quote_valid"])
                self.assertTrue(q["invalid_reason"])
        for rate in (None, True, -1, 1, "NaN", "Infinity"):
            self.assertFalse(make_quotes(100, rate, ".01")["quote_valid"])
        for tick in (None, True, 0, -1, "NaN", "Infinity"):
            self.assertFalse(make_quotes(100, ".0001", tick)["quote_valid"])
        self.assertFalse(make_quotes(".001", 0, ".01")["quote_valid"])


class IndependentCostTests(unittest.TestCase):
    def test_hand_calculated_costs_and_reference_q1_equality(self):
        original = copy.deepcopy((SYNTHETIC, FUTURE, FX))
        c = calculate_costs(SYNTHETIC, futures_quote=FUTURE, fx_quote=FX)
        self.assertEqual(c["Q0"], c["Q1"])
        expected = (".0001", ".0002", ".0025", ".0001", ".0003", ".0002")
        for key, value in zip(COMPONENTS, expected):
            self.assertEqual(c["Q0"][key], D(value))
        self.assertEqual(c["Q0"]["total_one_side_rate"], D(".0034"))
        self.assertEqual((SYNTHETIC, FUTURE, FX), original)

    def test_locked_hedges_valid_and_bad_hedges_do_not_disable_q0(self):
        locked = {"bid": "1", "ask": "1", "mid": "1", "quote_valid": True}
        c = calculate_costs(SYNTHETIC, futures_quote=locked, fx_quote=locked)
        self.assertTrue(c["Q1"]["valid"])
        self.assertEqual(c["Q1"]["total_one_side_rate"], D(".0008"))
        bad = [None, {}, {**FUTURE, "quote_valid": False}, {**FUTURE, "bid": None},
               {**FUTURE, "bid": "NaN"}, {**FUTURE, "ask": "Infinity"},
               {**FUTURE, "bid": 0}, {**FUTURE, "bid": "101"},
               {**FUTURE, "mid": "99"}]
        for hedge in bad:
            with self.subTest(hedge=hedge):
                c = calculate_costs(SYNTHETIC, futures_quote=hedge, fx_quote=FX)
                self.assertTrue(c["Q0"]["valid"])
                self.assertFalse(c["Q1"]["valid"])
                self.assertIsNone(c["Q1"]["total_one_side_rate"])
                self.assertTrue(c["Q1"]["invalid_reason"])

    def test_decomposition_counterfactuals_are_not_additive(self):
        costs = packet(fixed_creation_rate=D(".00003"), variable_creation_rate=D(".00003"))
        rows = cost_decomposition("100", costs, ".01")
        self.assertEqual(sum(r["rounded_width_reduction_if_removed_aud"] for r in rows), 0)
        all_cost = make_quotes("100", ".00006", ".01")
        no_cost = make_quotes("100", 0, ".01")
        self.assertEqual(all_cost["spread_tick_aud"] - no_cost["spread_tick_aud"], D(".02"))
        self.assertEqual(sum(r["share_of_total_cost"] for r in rows), 1)
        zero_rows = cost_decomposition("100", packet(), ".01")
        self.assertTrue(all(r["share_of_total_cost"] is None for r in zero_rows))

    def test_decomposition_rejects_even_tiny_inconsistent_total_controlled(self):
        costs = packet(fixed_creation_rate=D(".0001"))
        with localcontext() as ctx:
            ctx.prec = 100
            costs["total_one_side_rate"] -= D("1e-60")
        with self.assertRaises(ValueError):
            cost_decomposition("100", costs, ".01")

    def test_config_e0_raw_declines_while_all_rounded_scenarios_tie(self):
        config = json.loads((ROOT / "config/research_parameters.json").read_text(), parse_float=D)
        value = config["validation"]["e0_expected"]["V_aud"]
        rows = [r for r in fixed_fee_scenarios(value, config["cost_reference"])
                if r["quote_model_id"] == "Q0"]
        self.assertTrue(all(r["quote_valid"] for r in rows))
        self.assertGreater(rows[0]["spread_raw_aud"], rows[1]["spread_raw_aud"])
        self.assertGreater(rows[1]["spread_raw_aud"], rows[2]["spread_raw_aud"])
        self.assertEqual({(r["bid_tick_aud"], r["ask_tick_aud"]) for r in rows},
                         {(D("64.84"), D("64.91"))})
        bound = fixed_fee_gap_bound(rows[0], rows[2], "64.875", ".01")
        self.assertGreater(bound["raw_reduction_aud"], 0)
        self.assertEqual(bound["tick_reduction_aud"], 0)
        self.assertEqual(bound["tick_positive_gap_coverage_fraction"], 0)

    def test_invalid_scenario_configuration_is_controlled(self):
        for config in (None, [], {}, {**SYNTHETIC, "K_E_aud": 0}):
            with self.subTest(config=config):
                rows = fixed_fee_scenarios("100", config)
                self.assertEqual(len(rows), 6)
                self.assertTrue(all(not r["quote_valid"] and r["invalid_reason"] for r in rows))


class IndependentGapTests(unittest.TestCase):
    def test_market_bps_share_common_market_denominator(self):
        base, no_fee = scenario_pair()
        result = fixed_fee_gap_bound(base, no_fee, "50", ".5")
        self.assertEqual(base["spread_raw_bps_value"], D("68"))
        self.assertEqual(result["raw_base_width_bps_market"], D("136"))
        self.assertEqual(result["raw_no_fee_width_bps_market"], D("132"))
        self.assertEqual(result["raw_reduction_bps_market"], D("4"))
        self.assertEqual(result["raw_original_gap_aud"], D(".18"))
        self.assertEqual(result["raw_residual_gap_aud"], D(".16"))
        self.assertAlmostEqual(result["raw_positive_gap_coverage_fraction"], D(1) / D(9), places=27)

    def test_nonpositive_gap_is_not_applicable_and_coverage_is_capped(self):
        base, no_fee = scenario_pair()
        for market_spread in (".68", ".70"):
            result = fixed_fee_gap_bound(base, no_fee, "50", market_spread)
            self.assertIsNone(result["tick_positive_gap_coverage_fraction"])
            self.assertIn("not_applicable", result["tick_coverage_status"])
        result = fixed_fee_gap_bound(base, no_fee, "50", ".67")
        self.assertEqual(result["tick_positive_gap_coverage_fraction"], 1)
        self.assertEqual(result["tick_residual_gap_aud"], D("-.01"))

    def test_fixed_fee_bound_rejects_changed_controls(self):
        base, no_fee = scenario_pair()
        changes = {"value_aud": D("101"), "tick_aud": D(".05"),
                   "quote_model_id": "Q1", "cost_reference_id": "another",
                   "margin_rate": D(".0002"), "fixed_creation_rate": D(".000001"),
                   "fixed_fee_scenario": "n5"}
        for key, value in changes.items():
            with self.subTest(field=key), self.assertRaises(ValueError):
                fixed_fee_gap_bound(base, {**no_fee, key: value}, "50", ".5")
        for mid, width in ((0, ".5"), ("NaN", ".5"), (50, -1), (50, 100)):
            with self.subTest(mid=mid, width=width), self.assertRaises(ValueError):
                fixed_fee_gap_bound(base, no_fee, mid, width)

    def test_fixed_fee_bound_rejects_mismatched_width_packet(self):
        base, no_fee = scenario_pair()
        with self.assertRaises(ValueError):
            fixed_fee_gap_bound(base, {**no_fee, "spread_raw_aud": D(".60")}, "50", ".5")


if __name__ == "__main__":
    unittest.main()
