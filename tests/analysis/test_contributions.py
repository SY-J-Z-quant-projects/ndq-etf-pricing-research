"""Paired changes and exact width-gap coverage from controlled quote tables."""
from copy import deepcopy
import unittest
import pandas as pd

from src.analysis.contributions import fixed_fee_comparisons, input_contributions


def quotes_sample():
    rows = []
    # Includes a nonpositive original gap and a positive gap smaller than the
    # display zero band. Rounding plateaus are represented by unchanged widths.
    widths = [('0.04', '0.03', '0.02'), ('0.02', '0.02', '0.01'),
              ('0.01', '0.01', '0.01'), ('0.020000000001', '0.0200000000005', '0.02')]
    for label, values in enumerate(widths):
        for count, width, fixed in zip(('1', '5', 'infinity'), values, ('0.0001', '0.00002', '0')):
            rows.append(dict(market_ric='NDQ.AX', time_scenario_id='A0', pricing_reference_id='R0',
                             market_label_time_utc=str(label), session_segment='open', quote_pair_id='P2+Q0',
                             pricing_model_id='P2', quote_model_id='Q0', cost_reference_id='CE', basket_count=count,
                             value_aud='100', market_mid_aud='100', market_bid_aud='99.99', market_ask_aud='100.01',
                             tick_aud='.01', fixed_creation_rate=fixed, variable_creation_rate='.0001',
                             futures_hedge_rate='.0001', fx_hedge_rate='.0001', margin_rate='.0001', basis_rate='.0001',
                             spread_raw_aud=width, spread_tick_aud=width))
    return pd.DataFrame(rows)


class ContributionsTests(unittest.TestCase):
    def test_exact_gap_signs_are_separate_from_display_zero_band(self):
        result = fixed_fee_comparisons(quotes_sample())
        limit = result.query("basket_count == 'infinity' and segment == 'all' and rounding == 'tick'").iloc[0]
        self.assertEqual(limit['N'], 4)
        self.assertEqual(limit['N_positive_base_gap'], 2)
        self.assertEqual(limit['N_positive_base_gap_outside_zero_band'], 1)
        self.assertEqual(limit['N_base_gap_near_zero'], 2)
        self.assertEqual(limit['N_residual_positive'], 0)
        self.assertEqual(limit['N_residual_zero'], 2)
        self.assertEqual(limit['N_residual_negative'], 2)
        self.assertEqual(limit['N_width_reduced'], 3)
        self.assertEqual(limit['positive_gap_coverage_ratio_of_sums_aud'], 1)
        self.assertAlmostEqual(limit['mean_reduction_aud'], (.02+.01+0+1e-12)/4, places=15)
        five = result.query("basket_count == '5' and segment == 'all' and rounding == 'tick'").iloc[0]
        self.assertEqual(five['N_width_reduced'], 2)
        self.assertEqual(five['N_residual_positive'], 2)
        self.assertEqual(five['N_residual_zero'], 1)
        self.assertEqual(five['N_residual_negative'], 1)
        self.assertAlmostEqual(five['positive_gap_coverage_ratio_of_sums_aud'], .5, places=12)

    def test_counterfactual_controls_and_complete_pairing_are_required(self):
        frame = quotes_sample()
        for field, value in [('fx_hedge_rate', '.0002'), ('value_aud', '101'),
                             ('fixed_creation_rate', '.0002'), ('spread_tick_aud', '.05')]:
            bad = frame.copy()
            bad.loc[1, field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                fixed_fee_comparisons(bad)
        with self.assertRaises(ValueError):
            fixed_fee_comparisons(frame.iloc[:-1])

    def test_pricing_and_width_changes_use_each_rows_market_denominator(self):
        pricing, quotes = [], []
        for label, mid, values in [('a', 100, [100, 100, 101, 103]), ('b', 50, [50, 50, 52, 51])]:
            context = dict(market_ric='NDQ.AX', time_scenario_id='A0', pricing_reference_id='R0',
                           market_label_time_utc=label, session_segment='open', market_mid_aud=str(mid))
            for model, value in zip(('T', 'P0', 'P1', 'P2'), values):
                pricing.append(dict(context, pricing_model_id=model, value_aud=str(value)))
            for model, width in [('Q0', '.04'), ('Q1', '.06')]:
                q = quotes_sample().iloc[0].to_dict()
                q.update(context, pricing_model_id='P2', value_aud=str(values[-1]), quote_pair_id='P2+'+model,
                         quote_model_id=model, market_bid_aud=str(mid-.01), market_ask_aud=str(mid+.01),
                         spread_raw_aud=width, spread_tick_aud=width)
                quotes.append(q)
        prices, costs = input_contributions(pd.DataFrame(pricing), pd.DataFrame(quotes))
        p = prices.query("segment == 'all'").set_index('contribution')
        self.assertEqual(p.loc['futures_P1_minus_P0', 'mean_change_aud'], 1.5)
        self.assertEqual(p.loc['futures_P1_minus_P0', 'mean_change_bps'], 250)
        self.assertEqual(p.loc['FX_P2_minus_P1', 'mean_change_bps'], 0)
        self.assertEqual(p.loc['cash_separation_P2_minus_T', 'mean_change_bps'], 250)
        for value in costs.query("segment == 'all'").mean_change_bps:
            self.assertAlmostEqual(value, 3)
        with self.assertRaises(ValueError):
            input_contributions(pd.DataFrame(pricing[:-1]), pd.DataFrame(quotes))
        bad = deepcopy(quotes)
        bad[1]['value_aud'] = '103.00000000001'
        with self.assertRaises(ValueError):
            input_contributions(pd.DataFrame(pricing), pd.DataFrame(bad))
