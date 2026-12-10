"""Calendar admission keeps matched endpoints separate from formal usability."""
from copy import deepcopy
import unittest

from src.analysis.history import build_intervals, parse_number, positive_close


def close(ric, day, raw, source_row):
    value, state = parse_number(raw)
    return {'ric': ric, 'date_valid': True, 'trade_date': day, 'source_row': source_row,
            'Universal Close Price': value, 'Universal Close Price_raw': raw,
            'Universal Close Price_state': state}


def endpoints():
    # The intervening Saturday and Sunday may be bridged. Monday requires
    # affirmative common-closure evidence rather than absence of records.
    return [close('ETF', '2026-01-16', '100', 1), close('FUT', '2026-01-16', '200', 2),
            close('ETF', '2026-01-20', '110', 5), close('FUT', '2026-01-20', '180', 6)]


def intervals(rows, exclude='2026-01-21'):
    return build_intervals(rows, 'ETF', 'FUT', exclude)


class HistoricalAdmissionTests(unittest.TestCase):
    def test_common_source_coded_holiday_bridges_without_claiming_formal_usability(self):
        rows = endpoints() + [close(ric, '2026-01-19', '-9999402', i)
                              for ric, i in [('ETF', 3), ('FUT', 4)]]
        result = intervals(list(reversed(rows)))
        self.assertEqual(len(result), 1)
        row = result[0]
        self.assertTrue(row['calendar_valid'])
        self.assertTrue(row['numeric_pair_valid'])
        self.assertEqual(row['calendar_days'], 4)
        self.assertEqual(row['weekend_dates'], '2026-01-17;2026-01-18')
        self.assertEqual(row['common_holiday_dates'], '2026-01-19')
        self.assertEqual(row['qqq_simple_return'], .1)
        self.assertEqual(row['nq_simple_return'], -.1)
        self.assertFalse(row['formal_use_valid'])
        self.assertFalse(row['availability_verified'])
        self.assertEqual(set(row['formal_exclusion_reasons'].split(';')), {
            'qqq_adjustment_policy_unverified', 'continuous_contract_mapping_unverified',
            'close_time_mapping_unverified', 'point_in_time_availability_unverified'})

    def test_missing_weekday_is_retained_as_excluded_not_silently_bridged(self):
        # A one-leg intermediate close must not become that leg's own return
        # start, since both returns must cover identical dates.
        rows = endpoints() + [close('ETF', '2026-01-19', '105', 3)]
        row = intervals(rows)[0]
        self.assertFalse(row['calendar_valid'])
        self.assertEqual(row['calendar_exclusion_reasons'], 'unexplained_missing_or_invalid_weekday')
        self.assertEqual(row['start_trade_date'], '2026-01-16')
        self.assertEqual(row['end_trade_date'], '2026-01-20')
        self.assertEqual(row['qqq_simple_return'], .1)
        self.assertEqual(row['nq_simple_return'], -.1)
        self.assertEqual(row['qqq_start_source_row'], 1)
        self.assertEqual(row['nq_start_source_row'], 2)

    def test_one_sided_holiday_requires_policy_even_when_other_leg_has_close(self):
        rows = endpoints() + [close('ETF', '2026-01-19', '-9999402', 3),
                              close('FUT', '2026-01-19', '190', 4)]
        row = intervals(rows)[0]
        self.assertFalse(row['calendar_valid'])
        self.assertEqual(row['calendar_exclusion_reasons'], 'noncommon_market_closure_requires_policy')
        self.assertFalse(row['formal_use_valid'])
        self.assertFalse(row['availability_verified'])

    def test_no_trade_codes_are_not_reclassified_as_common_market_holidays(self):
        rows = endpoints() + [close(ric, '2026-01-19', '-9999401', i)
                              for ric, i in [('ETF', 3), ('FUT', 4)]]
        row = intervals(rows)[0]
        self.assertFalse(row['calendar_valid'])
        self.assertEqual(row['common_holiday_dates'], '')
        self.assertEqual(row['calendar_exclusion_reasons'], 'unexplained_missing_or_invalid_weekday')

    def test_duplicate_close_rejected_and_exclusion_date_is_strict(self):
        rows = endpoints()
        with self.assertRaisesRegex(ValueError, 'Duplicate candidate key'):
            intervals(rows + [deepcopy(rows[0])])
        self.assertEqual(intervals(rows, exclude='2026-01-20'), [])
        # An invalid-date or unrelated record must not supply a matched close.
        rows[2]['date_valid'] = False
        self.assertEqual(intervals(rows), [])

    def test_numeric_states_preserve_missingness_and_zero(self):
        expected = {'': (None, 'missing'), '  ': (None, 'missing'), 'bad': (None, 'unparseable'),
                    'NaN': (None, 'nonfinite'), 'Infinity': (None, 'nonfinite'),
                    '-9999402': (None, 'market_holiday'), '-9999401': (None, 'no_trade'),
                    '0': (0., 'numeric'), '1,234.50': (1234.5, 'numeric')}
        for text, result in expected.items():
            with self.subTest(text=text):
                self.assertEqual(parse_number(text), result)
        for text in ('0', '-1', '-9999402', ''):
            self.assertFalse(positive_close(close('ETF', '2026-01-16', text, 1)))
        self.assertTrue(positive_close(close('ETF', '2026-01-16', '0.01', 1)))
