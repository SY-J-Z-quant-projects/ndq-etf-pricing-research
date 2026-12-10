"""Independent synthetic economic checks; no NDQ market data are used."""

import copy
from decimal import Decimal
from fractions import Fraction
import inspect
import json
from pathlib import Path
import unittest

from src.pricing import calculate_values


class PricingTests(unittest.TestCase):
    synthetic = True

    def setUp(self):
        self.basket = dict(S0_usd=700, C0_usd=70, D_etf_units=10)
        self.ref = dict(F0_points=100, X0_usd_per_aud=0.7)

    def values(self, ft=110, xt=0.5, basket=None, ref=None):
        return calculate_values(ft, xt, basket if basket is not None else self.basket,
                                ref if ref is not None else self.ref)

    def prices(self, **kwargs):
        output = self.values(**kwargs)
        self.assertTrue(all(row['model_valid'] for row in output.values()), output)
        return {key: row['value_aud'] for key, row in output.items()}

    def test_reference_regression_and_hand_calculated_answers(self):
        for price in self.prices(ft=100, xt=0.7).values():
            self.assertAlmostEqual(price, 110)
        for model, expected in dict(T=169.4, P0=110, P1=120, P2=168).items():
            self.assertAlmostEqual(self.prices()[model], expected)

    def test_fx_direction_and_fixed_fx_models(self):
        first, stronger_aud = self.prices(), self.prices(xt=1)
        for model in ('T', 'P2'):
            self.assertAlmostEqual(stronger_aud[model], first[model] / 2)
        for model in ('P0', 'P1'):
            self.assertEqual(stronger_aud[model], first[model])

    def test_futures_direction_and_static_model(self):
        down, base, up = (self.prices(ft=f) for f in (90, 100, 110))
        self.assertEqual(down['P0'], up['P0'])
        for model in ('T', 'P1', 'P2'):
            self.assertLess(down[model], base[model])
            self.assertLess(base[model], up[model])

    def test_zero_cash_and_cash_only(self):
        no_cash = self.prices(basket={**self.basket, 'C0_usd': 0})
        self.assertAlmostEqual(no_cash['T'], 154)
        self.assertEqual(no_cash['T'], no_cash['P2'])
        cash = {**self.basket, 'S0_usd': 0}
        first, next_ = self.prices(basket=cash), self.prices(ft=120, basket=cash)
        for model, expected in dict(T=15.4, P0=10, P1=10, P2=14).items():
            self.assertAlmostEqual(first[model], expected)
        for model in ('P0', 'P1', 'P2'):
            self.assertEqual(first[model], next_[model])
        self.assertNotEqual(first['T'], next_['T'])

    def test_cash_difference_independent_fraction_oracle(self):
        for cash in (0, 70, -70):
            for ft in (90, 100, 110):
                p = self.prices(ft=ft, basket={**self.basket, 'C0_usd': cash})
                expected = Fraction(cash * (ft - 100), 100) / (10 * Fraction(1, 2))
                self.assertAlmostEqual(p['T'] - p['P2'], float(expected), places=11)

    def test_basket_units_and_futures_units(self):
        p = self.prices()
        scale = self.prices(basket={key: value * 5 for key, value in self.basket.items()})
        double_d = self.prices(basket={**self.basket, 'D_etf_units': 20})
        scale_f = self.prices(ft=1100, ref={**self.ref, 'F0_points': 1000})
        for model in p:
            self.assertAlmostEqual(p[model], scale[model])
            self.assertAlmostEqual(p[model] / 2, double_d[model])
            self.assertAlmostEqual(p[model], scale_f[model])

    def test_no_accumulated_return_or_state(self):
        before = copy.deepcopy((self.basket, self.ref))
        self.prices(ft=110)
        for model, expected in dict(T=184.8, P0=110, P1=130, P2=182).items():
            self.assertAlmostEqual(self.prices(ft=120)[model], expected)
        self.assertAlmostEqual(self.prices(ft=110)['T'], 169.4)
        self.assertEqual(before, (self.basket, self.ref))

    def test_x0_cancels_and_nav_expression(self):
        first, other = self.prices(), self.prices(ref={**self.ref, 'X0_usd_per_aud': 1.4})
        for model in ('T', 'P2'):
            self.assertEqual(first[model], other[model])
        for model in ('P0', 'P1'):
            self.assertAlmostEqual(first[model] / 2, other[model])
        nav = Decimal('110')
        reference = nav * Decimal('1.1') * Decimal('0.7') / Decimal('0.5')
        separated = (nav * Decimal('0.7') - Decimal('7')) * Decimal('1.1')
        separated = (separated + Decimal('7')) / Decimal('0.5')
        self.assertAlmostEqual(first['T'], float(reference))
        self.assertAlmostEqual(first['P2'], float(separated))

    def test_missing_inputs_are_model_specific(self):
        p = self.values(ft=None, xt=None, ref={'X0_usd_per_aud': .7})
        self.assertTrue(p['P0']['model_valid'])
        for model in ('T', 'P1', 'P2'):
            self.assertFalse(p[model]['model_valid'])
        p = self.values(xt=None)
        self.assertTrue(p['P1']['model_valid'])
        p = self.values(ref={'F0_points': 100})
        self.assertTrue(p['T']['model_valid'])
        self.assertTrue(p['P2']['model_valid'])
        self.assertFalse(p['P0']['model_valid'])
        self.assertFalse(p['P1']['model_valid'])

    def test_bad_inputs_and_output_serialization(self):
        for bad in (None, float('nan'), float('inf'), -float('inf'), 0, -1, True, '100', [100]):
            p = self.values(ft=bad)
            self.assertTrue(p['P0']['model_valid'])
            for model in ('T', 'P1', 'P2'):
                self.assertFalse(p[model]['model_valid'])
                self.assertIsNone(p[model]['value_aud'])
                self.assertTrue(p[model]['invalid_reason'])
            json.dumps(p, allow_nan=False)
        for key in self.basket:
            p = self.values(basket={**self.basket, key: None})
            self.assertFalse(any(row['model_valid'] for row in p.values()))
        self.assertFalse(self.values(basket={**self.basket, 'D_etf_units': 0})['P0']['model_valid'])
        self.assertFalse(self.values(basket={**self.basket, 'S0_usd': -1})['P0']['model_valid'])

    def test_numerical_failure_is_controlled(self):
        for b in ({'S0_usd': 1e308, 'C0_usd': 1e308, 'D_etf_units': 10},
                  {'S0_usd': 700, 'C0_usd': 70, 'D_etf_units': 1e-320}):
            p = self.values(basket=b, xt=1e-320)
            self.assertFalse(p['T']['model_valid'])
            json.dumps(p, allow_nan=False)

    def test_float_range_does_not_create_false_zero(self):
        p = self.values(basket={**self.basket, 'D_etf_units': 1e308},
                        xt=2, ref={**self.ref, 'X0_usd_per_aud': 2})
        self.assertFalse(any(row['model_valid'] for row in p.values()))
        p = self.values(ft=1e-320, ref={**self.ref, 'F0_points': 1e308})
        for model in ('T', 'P1', 'P2'):
            self.assertFalse(p[model]['model_valid'])
        for tiny in (Decimal('1e-9999'), 1e-320):
            p = self.values(basket={'S0_usd': tiny, 'C0_usd': 0, 'D_etf_units': 1e308})
            self.assertFalse(any(row['model_valid'] for row in p.values()))
        zero = self.prices(basket={**self.basket, 'S0_usd': 0, 'C0_usd': 0})
        self.assertEqual(set(zero.values()), {0})

    def test_no_market_input_and_no_p3(self):
        self.assertEqual(list(inspect.signature(calculate_values).parameters),
                         ['futures_mid_points', 'fx_mid_usd_per_aud', 'basket', 'pricing_reference', 'beta'])
        with self.assertRaises(TypeError):
            calculate_values(110, .5, self.basket, self.ref, market_mid=999)
        with self.assertRaises(ValueError):
            calculate_values(110, .5, self.basket, self.ref, beta=1)
        self.assertEqual(set(self.values()), {'T', 'P0', 'P1', 'P2'})

    def test_configured_scenarios_are_supported_without_changing_config(self):
        config = json.loads(Path('config/research_parameters.json').read_text())
        before = copy.deepcopy(config)
        for ref in config['pricing_reference']['scenarios'].values():
            p = calculate_values(ref['F0_points'], ref['X0_usd_per_aud'], config['basket'], ref)
            self.assertTrue(all(row['model_valid'] for row in p.values()))
            for model in ('T', 'P1', 'P2'):
                self.assertAlmostEqual(p[model]['value_aud'], p['P0']['value_aud'])
        self.assertEqual(config, before)


if __name__ == '__main__':
    unittest.main()
