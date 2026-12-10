"""Economic identities for conditional beta sensitivity."""
from decimal import Decimal
import unittest

from src.pricing.sensitivity import center_delta, shifted_quotes


class BetaSensitivityTests(unittest.TestCase):
    def test_unit_beta_and_unchanged_futures_have_no_effect(self):
        self.assertEqual(center_delta(1, 64000, 1000, .7, 101, 100), 0)
        self.assertEqual(center_delta(1.2, 64000, 1000, .7, 100, 100), 0)

    def test_beta_and_return_direction(self):
        up = center_delta(1.2, 64000, 1000, .7, 101, 100)
        down = center_delta(1.2, 64000, 1000, .7, 99, 100)
        self.assertAlmostEqual(up, -down)
        self.assertGreater(up, 0)
        self.assertAlmostEqual(up, -center_delta(.8, 64000, 1000, .7, 101, 100))

    def test_zero_shift_keeps_exact_quotes(self):
        base, alternative = shifted_quotes(64, 0, Decimal('.0005'), Decimal('.01'))
        self.assertEqual(base, alternative)

    def test_invalid_economic_inputs_rejected(self):
        for bad in (None, True, float('nan'), float('inf')):
            with self.subTest(beta=bad), self.assertRaises(ValueError):
                center_delta(bad, 64000, 1000, .7, 101, 100)
        with self.assertRaises(ValueError):
            center_delta(1.2, 64000, 0, .7, 101, 100)
        with self.assertRaises(ValueError):
            shifted_quotes(64, -65, Decimal('.0005'), Decimal('.01'))
