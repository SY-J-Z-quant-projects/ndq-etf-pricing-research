"""Hand-calculated signed-error checks on unequal market-price denominators."""
from copy import deepcopy
import unittest

from src.analysis.errors import diagnose_rows


def sample():
    prices, quotes = [], []
    for label, mid, value in [('a', 100, 99), ('b', 50, 50.5)]:
        row = dict(market_ric='NDQ.AX', time_scenario_id='A0', pricing_reference_id='R0',
                   pricing_model_id='P2', market_label_time_utc=label, model_valid=True,
                   market_quote_valid=True, value_aud=str(value), market_mid_aud=str(mid),
                   market_bid_aud=str(mid - 1), market_ask_aud=str(mid + 1))
        prices.append(row)
        for pair, halfwidth in [('P2+Q0', 2), ('P2+Q1', 3)]:
            quotes.append(dict(row, quote_pair_id=pair, basket_count='1', quote_valid=True,
                               center_raw_aud=str(value), center_tick_aud=str(value),
                               spread_tick_aud=str(2 * halfwidth),
                               bid_tick_aud=str(value - halfwidth), ask_tick_aud=str(value + halfwidth)))
    return prices, quotes


class ErrorDiagnosticsTests(unittest.TestCase):
    def test_row_denominators_population_variance_and_strict_bid_test(self):
        prices, quotes = sample()
        actual = diagnose_rows(prices, quotes, ['a', 'b'])
        p = actual['pricing_bias_decomposition']
        # AUD errors are -1 and +0.5; bps errors are -100 and +100.
        self.assertEqual(p['bias_aud'], -0.25)
        self.assertEqual(p['bias_bps'], 0)
        self.assertEqual(p['variance_population_bps2'], 10000)
        self.assertEqual(p['rmse_bps'], 100)
        self.assertEqual(p['bias_squared_share_of_mse'], 0)
        self.assertEqual(p['std_ddof'], 0)
        self.assertEqual(p['value_below_market_bid_count'], 0)  # equality is not below
        q0, q1 = actual['quote_signed_error_decomposition']
        for q, width_bias in [(q0, 300), (q1, 600)]:
            self.assertEqual(q['center_bias_bps'], 0)
            self.assertEqual(q['spread_bias_bps'], width_bias)
            self.assertEqual(q['bid_bias_bps'], -width_bias / 2)
            self.assertEqual(q['ask_bias_bps'], width_bias / 2)
            self.assertEqual(q['bid_decomposition_max_abs_residual_aud'], 0)
            self.assertEqual(q['ask_decomposition_max_abs_residual_bps'], 0)

    def test_constant_bias_explains_entire_mse(self):
        prices, quotes = sample()
        for p in prices:
            p['value_aud'] = str(float(p['market_mid_aud']) * .99)
        for q in quotes:
            p = next(p for p in prices if p['market_label_time_utc'] == q['market_label_time_utc'])
            value = float(p['value_aud'])
            half = float(q['spread_tick_aud']) / 2
            q.update(value_aud=p['value_aud'], center_raw_aud=p['value_aud'],
                     center_tick_aud=p['value_aud'], bid_tick_aud=str(value-half), ask_tick_aud=str(value+half))
        p = diagnose_rows(prices, quotes, ['a', 'b'])['pricing_bias_decomposition']
        self.assertEqual(p['bias_bps'], -100)
        self.assertEqual(p['variance_population_bps2'], 0)
        self.assertEqual(p['bias_squared_share_of_mse'], 1)

    def test_sample_and_quote_link_fail_closed(self):
        prices, quotes = sample()
        cases = [([*prices, prices[0]], quotes), (prices[:-1], quotes),
                 (prices, quotes[:-1]), (prices, [*quotes, quotes[0]])]
        bad = deepcopy(quotes)
        bad[0]['value_aud'] = '99.000000000000000000001'
        cases.append((prices, bad))
        bad = deepcopy(quotes)
        bad[0]['center_tick_aud'] = '99.01'
        cases.append((prices, bad))
        for p, q in cases:
            with self.subTest(rows=(len(p), len(q))), self.assertRaises(ValueError):
                diagnose_rows(p, q, ['a', 'b'])

    def test_nonfinite_invalid_and_empty_samples_are_rejected(self):
        prices, quotes = sample()
        for field, value in [('value_aud', 'NaN'), ('model_valid', False), ('market_mid_aud', '0')]:
            bad = deepcopy(prices)
            bad[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                diagnose_rows(bad, quotes, ['a', 'b'])
        with self.assertRaises(ValueError):
            diagnose_rows([], [], [])
