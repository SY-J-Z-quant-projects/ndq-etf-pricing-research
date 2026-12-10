"""Independent venue identities and exact opening-window concentration checks."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import json
import unittest
import pandas as pd

from src.analysis.microstructure import summarize_microstructure
from src.analysis.venues import error_metrics, midpoint_updates, paired_identities, summarize_venues


def sample():
    config = {'time': dict(session_filter_timezone='UTC', display_and_log_timezone='UTC',
                           target_date_sydney='2026-01-01', session_start_inclusive='00:00:00',
                           session_end_exclusive='00:02:30', bar_seconds=5, primary_available_delay_seconds=5,
                           segments=[['open', '00:00:00', '00:02:00'], ['middle', '00:02:00', '00:02:15'],
                                     ['close', '00:02:15', '00:02:30']]),
              'instruments': {'ndq_primary': {'ric': 'NDQ.AX'}, 'ndq_supplementary': {'ric': 'NDQ.CHA'}}}
    prices, observations, common, canonical = [], [], [], []
    labels = pd.date_range('2026-01-01', periods=30, freq='5s', tz='UTC')
    for ric in ['NDQ.AX', 'NDQ.CHA']:
        for i, timestamp in enumerate(labels):
            label = timestamp.isoformat().replace('+00:00', 'Z')
            available = (timestamp+pd.Timedelta(seconds=5)).isoformat().replace('+00:00', 'Z')
            segment = 'open' if i < 24 else ('middle' if i < 27 else 'close')
            mid = 99 if ric == 'NDQ.AX' or i >= 24 else (90 if i < 21 else 95)
            raw = {'#RIC': ric, 'Date-Time': label, 'Close Bid': str(mid-1), 'Close Ask': str(mid+1)}
            canonical.append(dict(ric=ric, asset_class='ETF', label_time_utc=label, in_research_session=True,
                                  session_segment=segment, bid=mid-1, ask=mid+1, bid_size=10, ask_size=10,
                                  last=float('nan'), volume=float('nan'), trade_count=float('nan'),
                                  quote_valid=True, depth_valid=True, trade_fields_present=False))
            observations.append(dict(ric=ric, label_time_utc=label, session_segment=segment, quote_valid='True',
                                     source_row=i+1, assumed_available_time=available, raw_fields=json.dumps(raw),
                                     source_file='synthetic.csv', source_sha256='0'*64, availability_verified='False'))
            row = dict(market_ric=ric, market_label_time_utc=label, time_scenario_id='A0', pricing_reference_id='R0',
                       pricing_model_id='P2', model_valid='True', market_quote_valid='True', session_segment=segment,
                       market_source_row=i+1, decision_time_utc=available, value_aud='100', market_bid_aud=str(mid-1),
                       market_ask_aud=str(mid+1), market_mid_aud=str(mid), availability_verified='False')
            prices.append(row)
            common.append(dict(row))
    return prices, observations, common, config, summarize_microstructure(pd.DataFrame(canonical), config['time'])


class VenueDiagnosticsTests(unittest.TestCase):
    def test_paired_mse_contains_cross_term_and_bps_use_two_denominators(self):
        pairs = []
        for index, (v, a, c) in enumerate([(102, 100, 110), (98, 100, 90)]):
            pairs.append((dict(value=Decimal(v), mid=Decimal(a), label=str(index)),
                          dict(value=Decimal(v), mid=Decimal(c), label=str(index))))
        rows, summary = paired_identities(pairs)
        self.assertEqual(summary['d_squared_aud2'], 100)
        self.assertEqual(summary['minus_two_eax_d_aud2'], -40)
        self.assertEqual(summary['squared_error_difference_aud2'], 60)
        self.assertEqual(summary['aud_identity_max_abs_residual'], 0)
        self.assertLess(summary['bps_identity_max_abs_residual'], 1e-50)
        self.assertAlmostEqual(float(rows[0]['error_cboe_bps']), -80000/110)
        self.assertEqual(summary['mse_identity_abs_residual_aud2'], 0)

    def test_exact_midpoint_updates_exclude_first_bar_and_ignore_spread_only_change(self):
        raw = [{'Close Bid': a, 'Close Ask': b} for a, b in [('0.1', '0.3'), ('0.15', '0.25'),
                                                          ('0.2', '0.3'), ('0.2', '0.3')]]
        result = midpoint_updates(raw)
        self.assertEqual(result['changed_adjacent_pairs'], 1)
        self.assertEqual(result['eligible_adjacent_pairs'], 3)
        self.assertEqual(result['fraction'], 1/3)
        self.assertEqual(error_metrics([-2, 1])['sse'], 5)

    def test_first_21_and_24_windows_reconcile_to_full_session_sse(self):
        prices, observations, common, config, micro = sample()
        result = summarize_venues(prices, observations, common, config, microstructure=micro)
        self.assertEqual(result['sample_count_per_market'], 30)
        selected = {(r['window'], r['squared_error_unit']): r for r in result['sse_contributions'] if r['ric'] == 'NDQ.CHA'}
        first21 = selected['first_21_labels', 'AUD2_per_unit2']
        first24 = selected['first_24_labels', 'AUD2_per_unit2']
        self.assertEqual(first21['N'], 21)
        self.assertEqual(first24['N'], 24)
        self.assertEqual(first21['sse_numerator'], 2100)
        self.assertEqual(first24['sse_numerator'], 2175)
        self.assertEqual(first24['sse_full_day_denominator'], 2181)
        self.assertEqual(first21['sse_share'], 2100/2181)
        self.assertEqual(first24['sse_share'], 2175/2181)
        # bps contributions differ because opening prices are 90, then 95, then 99.
        bps21 = 21 * Fraction(10, 90)**2
        bps24 = bps21 + 3 * Fraction(5, 95)**2
        total = bps24 + 6 * Fraction(1, 99)**2
        self.assertAlmostEqual(selected['first_21_labels', 'bps2']['sse_share'], float(bps21/total))
        self.assertAlmostEqual(selected['first_24_labels', 'bps2']['sse_share'], float(bps24/total))
        self.assertEqual(first24['observation_share'], .8)

    def test_venue_identity_and_availability_guards_fail_closed(self):
        prices, observations, common, config, micro = sample()
        changes = []
        p = deepcopy(prices); p[30]['value_aud'] = '101'; changes.append((p, observations, common))
        p = deepcopy(prices); p[0]['decision_time_utc'] = p[0]['market_label_time_utc']; changes.append((p, observations, common))
        changes.extend([(prices[:-1], observations, common), (prices, observations, common[:-1])])
        for p, o, c in changes:
            with self.assertRaises(ValueError):
                summarize_venues(p, o, c, config, microstructure=micro)
