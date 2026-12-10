"""Synthetic checks for common-sample and error semantics."""
import unittest
import numpy as np
import pandas as pd
from src.integration.evaluation import evaluate_pricing, evaluate_quotes

COUNTS = {'all': 3, 'open': 2, 'middle': 1, 'close': 0}


def pricing():
    rows = []
    for i, (mid, segment) in enumerate([(10., 'open'), (100., 'open'), (20., 'middle')]):
        for model in ('T', 'P0', 'P1', 'P2'):
            rows.append(dict(market_ric='NDQ.AX', time_scenario_id='A0', pricing_reference_id='R0',
                             market_label_time_utc=f'2026-10-08T23:00:{i*5:02d}Z', session_segment=segment,
                             pricing_model_id=model, value_aud=mid + (1 if i < 2 else -2),
                             model_valid=True, market_quote_valid=True, market_mid_aud=mid))
    return pd.DataFrame(rows)


def quotes():
    rows = []
    for i, (mid, segment) in enumerate([(10., 'open'), (100., 'open'), (20., 'middle')]):
        for pair in ('T+Q0', 'P2+Q0', 'P2+Q1'):
            center, width = mid + 1, 0.4
            rows.append(dict(market_ric='NDQ.AX', time_scenario_id='A0', pricing_reference_id='R0',
                             market_label_time_utc=f'2026-10-08T23:00:{i*5:02d}Z', session_segment=segment,
                             quote_pair_id=pair, basket_count='1', quote_valid=True, market_quote_valid=True,
                             market_mid_aud=mid, market_bid_aud=mid - .1, market_ask_aud=mid + .1,
                             center_raw_aud=center, center_tick_aud=center,
                             spread_raw_aud=width, spread_tick_aud=width,
                             bid_raw_aud=center-width/2, ask_raw_aud=center+width/2,
                             bid_tick_aud=center-width/2, ask_tick_aud=center+width/2))
    return pd.DataFrame(rows)


class EvaluationTests(unittest.TestCase):
    def test_common_intersection_not_own_valid_sample(self):
        frame = pricing()
        frame.loc[(frame.pricing_model_id == 'P2') & (frame.session_segment == 'middle'), 'model_valid'] = False
        out = evaluate_pricing(frame, theoretical_counts=COUNTS)
        metrics = out['metrics'].query("segment == 'all'")
        self.assertEqual(metrics.N.tolist(), [2]*4)
        self.assertEqual(metrics.bias_aud.tolist(), [1.]*4)
        self.assertEqual(metrics.mae_aud.tolist(), [1.]*4)
        self.assertEqual(metrics.N_individual_evaluable.tolist(), [3,3,3,2])
        self.assertEqual(metrics.N_lost_to_intersection.tolist(), [1,1,1,0])
        self.assertEqual(len(out['common_keys']), 2)
        empty = out['metrics'].query("segment == 'close'")
        self.assertEqual(empty.N.tolist(), [0]*4)
        self.assertTrue(empty.bias_aud.isna().all())

    def test_bps_is_each_row_market_mid_not_mean_divisor(self):
        out = evaluate_pricing(pricing(), theoretical_counts=COUNTS)['metrics']
        row = out.query("segment == 'open' and pricing_model_id == 'P2'").iloc[0]
        self.assertAlmostEqual(row.bias_bps, 550.)
        self.assertAlmostEqual(row.rmse_bps, np.sqrt((1000**2+100**2)/2))
        self.assertNotAlmostEqual(row.bias_bps, 1/55*10000)
        self.assertEqual(row.max_abs_time_bps, '2026-10-08T23:00:00Z')
        self.assertEqual(row.max_abs_time_aud, '2026-10-08T23:00:00Z')

    def test_signed_errors_rmse_and_extrema(self):
        row = evaluate_pricing(pricing(), theoretical_counts=COUNTS)['metrics'].query(
            "segment == 'all' and pricing_model_id == 'P0'").iloc[0]
        self.assertAlmostEqual(row.bias_aud, 0)
        self.assertAlmostEqual(row.mae_aud, 4/3)
        self.assertAlmostEqual(row.rmse_aud, np.sqrt(2))
        self.assertAlmostEqual(row.median_error_aud, 1)
        self.assertAlmostEqual(row.abs_p95_aud, 1.9)
        self.assertEqual(row.max_abs_time_aud, '2026-10-08T23:00:10Z')

    def test_market_and_reference_groups_are_separate(self):
        f = pricing()
        other = f.copy();other['market_ric'] = 'NDQ.CHA';other['value_aud'] += 10
        ref = f.copy();ref['pricing_reference_id'] = 'R1';ref['value_aud'] -= 5
        out = evaluate_pricing(pd.concat([f,other,ref]), theoretical_counts=COUNTS)['metrics']
        allp = out.query("segment == 'all' and pricing_model_id == 'P2'")
        lookup = {(r.market_ric,r.pricing_reference_id):r.bias_aud for r in allp.itertuples()}
        self.assertEqual(lookup, {('NDQ.AX','R0'):0., ('NDQ.AX','R1'):-5., ('NDQ.CHA','R0'):10.})

    def test_duplicate_missing_model_and_missing_row_rejected(self):
        f = pricing()
        for bad in (pd.concat([f,f.iloc[[0]]]), f[f.pricing_model_id != 'P0'], f.iloc[1:]):
            with self.assertRaises(ValueError):
                evaluate_pricing(bad, theoretical_counts=COUNTS)

    def test_inconsistent_market_mid_or_flag_rejected(self):
        for column, value in [('market_mid_aud', 11), ('market_quote_valid', False), ('session_segment', 'middle')]:
            f = pricing();f.loc[0, column] = value
            with self.assertRaisesRegex(ValueError, 'inconsistent'):
                evaluate_pricing(f, theoretical_counts=COUNTS)

    def test_no_naive_time_or_string_boolean_or_nonfinite_valid_price(self):
        for column,value in [('market_label_time_utc','2026-10-08 23:00:00'),
                             ('model_valid','False'), ('value_aud',float('inf'))]:
            f = pricing();f[column] = f[column].astype(object);f.loc[0,column] = value
            with self.assertRaises(ValueError):
                evaluate_pricing(f, theoretical_counts=COUNTS)

    def test_invalid_market_is_not_invalid_model(self):
        f = pricing();mask = f.session_segment == 'middle'
        f.loc[mask,'market_quote_valid'] = False;f.loc[mask,'market_mid_aud'] = np.nan
        out = evaluate_pricing(f, theoretical_counts=COUNTS)['sample_audit'].query("segment == 'all'")
        self.assertTrue((out.N_model_valid == 3).all())
        self.assertTrue((out.N_valid_model_invalid_market == 1).all())
        self.assertTrue((out.N_common == 2).all())

    def test_quote_full_spread_and_bid_ask_errors(self):
        out = evaluate_quotes(quotes(), theoretical_counts=COUNTS)['metrics'].query(
            "segment == 'all' and quote_pair_id == 'P2+Q1' and rounding == 'tick'")
        values = {r.measure:r.bias_aud for r in out.itertuples()}
        self.assertAlmostEqual(values['center'], 1)
        self.assertAlmostEqual(values['spread'], .2)
        self.assertAlmostEqual(values['bid'], .9)
        self.assertAlmostEqual(values['ask'], 1.1)
        self.assertAlmostEqual(values['bid'], values['center']-values['spread']/2)
        self.assertAlmostEqual(values['ask'], values['center']+values['spread']/2)

    def test_quote_joint_sample_applies_raw_tick_all_measures(self):
        f = quotes();f.loc[(f.quote_pair_id == 'P2+Q1') & (f.session_segment == 'middle'),'quote_valid'] = False
        out = evaluate_quotes(f, theoretical_counts=COUNTS)
        self.assertTrue((out['metrics'].query("segment == 'all'").N == 2).all())
        self.assertEqual(len(out['metrics'].query("segment == 'all'")), 3*8)

    def test_basket_groups_separate_and_market_invalid_quotes_allowed(self):
        f = quotes();other = f.copy();other.basket_count = '5'
        mask = other.session_segment == 'middle'
        other.loc[mask,'market_quote_valid'] = False
        other.loc[mask,['market_bid_aud','market_ask_aud','market_mid_aud']] = np.nan
        out = evaluate_quotes(pd.concat([f,other]), theoretical_counts=COUNTS)['sample_audit']
        self.assertTrue((out.query("basket_count == '1' and segment == 'all'").N == 3).all())
        self.assertTrue((out.query("basket_count == '5' and segment == 'all'").N == 2).all())

    def test_quote_market_mid_must_match_sides(self):
        f = quotes();f['market_mid_aud'] += .01
        with self.assertRaisesRegex(ValueError, 'sides/midpoint'):
            evaluate_quotes(f, theoretical_counts=COUNTS)

    def test_theoretical_counts_and_basket_types_checked(self):
        with self.assertRaises(ValueError):
            evaluate_pricing(pricing(), theoretical_counts={'all':1,'open':1,'middle':0,'close':0})
        f = quotes();f['basket_count'] = 1
        with self.assertRaises(ValueError):
            evaluate_quotes(f, theoretical_counts=COUNTS)


if __name__ == '__main__':
    unittest.main()
