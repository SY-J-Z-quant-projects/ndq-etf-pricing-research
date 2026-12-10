"""Coverage denominators and quote/depth eligibility on a four-label grid."""
from copy import deepcopy
import unittest
import numpy as np
import pandas as pd

from src.analysis.microstructure import summarize_microstructure


def sample():
    time = dict(session_filter_timezone='UTC', display_and_log_timezone='UTC',
                target_date_sydney='2026-01-01', bar_seconds=5,
                session_start_inclusive='00:00:00', session_end_exclusive='00:00:20',
                segments=[['open', '00:00:00', '00:00:10'], ['close', '00:00:10', '00:00:20']])
    rows = []
    for ric, specs in [('NDQ.AX', [(0, 100, .02, 3, 1, True), (5, 200, .04, 0, 0, True),
                                  (15, 100, -.02, 3, 1, False)]),
                       ('NDQ.CHA', [(0, 100, .04, 1, 1, True), (5, 200, .02, 1, 1, True),
                                    (10, 100, .04, 1, 1, True), (15, 100, .02, 1, 1, True)])]:
        for second, mid, spread, bs, az, valid in specs:
            trade = ric == 'NDQ.AX' and second == 15
            rows.append(dict(ric=ric, asset_class='ETF', label_time_utc=f'2026-01-01T00:00:{second:02d}Z',
                             in_research_session=True, session_segment='open' if second < 10 else 'close',
                             bid=mid-spread/2, ask=mid+spread/2, bid_size=bs, ask_size=az,
                             quote_valid=valid, depth_valid=bs+az > 0,
                             last=100 if trade else np.nan, volume=np.nan, trade_count=2 if trade else np.nan,
                             trade_fields_present=trade))
    return pd.DataFrame(rows), time


class MicrostructureTests(unittest.TestCase):
    def test_valid_quote_depth_and_trade_denominators_remain_distinct(self):
        rows, time = sample()
        result = summarize_microstructure(rows, time)
        coverage = result['coverage'].query("ric == 'NDQ.AX' and session_segment == 'all'").iloc[0]
        expected = dict(theoretical_labels=4, observed_rows=3, missing_expected_labels=1,
                        valid_quote_rows=2, valid_depth_rows=1, trade_fields_present_rows=1,
                        positive_trade_count_rows=1, valid_quote_fraction_of_theoretical=.5,
                        valid_quote_fraction_of_observed=2/3, valid_depth_fraction_of_valid_quotes=.5)
        for key, value in expected.items():
            self.assertEqual(coverage[key], value, key)
        summary = result['summary'].query("ric == 'NDQ.AX' and session_segment == 'all'").set_index('metric')
        self.assertAlmostEqual(summary.loc['full_relative_spread_bps', 'mean'], 2, places=9)
        self.assertEqual(summary.loc['top_depth_units', 'n'], 1)
        self.assertEqual(summary.loc['top_depth_units', 'mean'], 4)
        self.assertEqual(summary.loc['top_quantity_imbalance', 'mean'], .5)
        # Invalid quotes still retain independently observed trade coverage.
        self.assertEqual(len(result['observations']), 7)

    def test_comparison_uses_only_same_label_eligible_pairs(self):
        rows, time = sample()
        result = summarize_microstructure(rows, time)
        pair = result['comparisons'].query("session_segment == 'all' and metric == 'full_relative_spread_bps'").iloc[0]
        self.assertEqual(pair['n'], 2)
        self.assertEqual(pair['paired_valid_fraction_of_theoretical'], .5)
        self.assertAlmostEqual(pair['mean'], .5, places=9)  # mean of +2 and -1
        frequency = result['spread_frequency'].query("ric == 'NDQ.AX' and session_segment == 'all'")
        self.assertEqual(dict(zip(frequency.spread_cents, frequency.observations)), {2: 1, 4: 1})

    def test_duplicate_offgrid_and_falsely_valid_inputs_are_rejected(self):
        rows, time = sample()
        bad = rows.copy()
        bad.loc[0, 'label_time_utc'] = '2026-01-01T00:00:01Z'
        invalid = rows.copy()
        invalid.loc[2, 'quote_valid'] = True
        depth = rows.copy()
        depth.loc[1, 'depth_valid'] = True
        for frame in [pd.concat([rows, rows.iloc[:1]]), bad, invalid, depth]:
            with self.assertRaises(ValueError):
                summarize_microstructure(frame, time)

    def test_time_flags_and_segment_partition_are_validated(self):
        rows, time = sample()
        for field, value in [('label_time_utc', '2026-01-01T00:00:00'),
                             ('in_research_session', False), ('session_segment', 'close'),
                             ('trade_fields_present', True)]:
            frame = rows.copy()
            frame.loc[0, field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                summarize_microstructure(frame, time)
        bad = deepcopy(time)
        bad['segments'][1][1] = '00:00:05'
        with self.assertRaises(ValueError):
            summarize_microstructure(rows, bad)
