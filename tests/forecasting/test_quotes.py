"""Quote causality, cost component, endpoint and history-window tests."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
from statistics import median
import sys
import unittest

from src.forecasting.quotes import build_quotes
from src.spread import make_quotes

START = datetime(2026, 10, 8, 23, tzinfo=timezone.utc)
STEP = timedelta(seconds=5)


def stamp(value):
    return value.isoformat().replace('+00:00', 'Z')


def make_panel(n=75):
    rows = []
    for i in range(n):
        label = stamp(START+i*STEP)
        bid = D('64')+D(i)*D('.01')
        width = D('.02') if i % 2 else D('.03')
        rows.append({'target_label_utc': label, 'decision_utc': label,
            'target_available_utc': stamp(START+(i+1)*STEP),
            'p2_known_aud': D('64'), 't_known_aud': D('64.0001'), 'pd_known_aud': D('64.005'),
            'L_known_aud': D('63.99'), 'U_known_aud': D('64.02'),
            'q0_half_aud': D('.04'), 'q1_half_aud': D('.05'),
            'nonhedge_rate': D('.0005'), 'marginal_rate': D('.0002'), 'tick_aud': D('.01'),
            'ax_bid_aud': bid, 'ax_ask_aud': bid+width, 'ax_mid_aud': bid+width/2,
            'cha_bid_aud': bid-D('.01'), 'cha_ask_aud': bid+width+D('.03'),
            'cha_mid_aud': bid+width/2+D('.01')})
    return rows


def pricing(panel):
    labels = {r['target_label_utc'] for r in panel}
    result = []
    for row in panel:
        t = datetime.fromisoformat(row['target_label_utc'].replace('Z', '+00:00'))
        missing = any(stamp(t-k*STEP) not in labels for k in range(2, 62))
        result.append({'target_label_utc': row['target_label_utc'], 'model': 'PM_ROLL', 'venue': 'BOTH',
                       'prediction_aud': row['p2_known_aud']+(D(0) if missing else D('.02')), 'fallback': missing})
    return result


def indexed(panel):
    return {(r['target_label_utc'], r['model'], r['venue']): r for r in build_quotes(panel, pricing(panel))}


class QuoteRules(unittest.TestCase):
    def test_complete_interface_and_no_mutation(self):
        panel = make_panel()
        predictions = pricing(panel)
        original = deepcopy((panel, predictions))
        output = build_quotes(panel, predictions)
        self.assertEqual(len(output), len(panel)*20)
        self.assertEqual(len({(r['target_label_utc'], r['model'], r['venue']) for r in output}), len(output))
        self.assertEqual((panel, predictions), original)
        self.assertEqual(sum(r['venue'] == 'BOTH' for r in output), len(panel)*16)

    def test_cost_allocation_and_no_double_hedge(self):
        panel = make_panel(1)
        output = indexed(panel)
        label = panel[0]['target_label_utc']
        d = output[label, 'QD_P2', 'BOTH']
        m = output[label, 'QE_MARGINAL_P2', 'BOTH']
        h = output[label, 'QE_HEDGE_ONLY_P2', 'BOTH']
        self.assertEqual((d['bid_raw_aud'], d['ask_raw_aud']), (D('63.958'), D('64.052')))
        self.assertEqual((h['bid_raw_aud'], h['ask_raw_aud']), (D('63.99'), D('64.02')))
        self.assertEqual(d['spread_raw_aud']-m['spread_raw_aud'], 2*D(64)*(D('.0005')-D('.0002')))
        self.assertEqual(m['spread_raw_aud']-h['spread_raw_aud'], 2*D(64)*D('.0002'))
        for r in (d, m, h):
            self.assertEqual(r['center_raw_aud'], D('64.005'))

    def test_center_change_keeps_amount_width_and_directional_shift(self):
        panel = make_panel(62)
        output = indexed(panel)
        label = panel[-1]['target_label_utc']
        for family in ('Q0', 'Q1', 'QD', 'QE_MARGINAL', 'QE_HEDGE_ONLY', 'QM_ROLL', 'QM_LAG'):
            original = output[label, family+'_P2', 'BOTH']
            shifted = output[label, family+'_PM_ROLL', 'BOTH']
            self.assertEqual(original['spread_raw_aud'], shifted['spread_raw_aud'])
            self.assertEqual(shifted['bid_raw_aud']-original['bid_raw_aud'], D('.02'))
            self.assertEqual(shifted['ask_raw_aud']-original['ask_raw_aud'], D('.02'))
        self.assertEqual(output[label, 'QD_PM_ROLL', 'BOTH']['center_raw_aud'], D('64.025'))
        self.assertEqual(output[label, 'Q1_PM_ROLL', 'BOTH']['center_raw_aud'], D('64.02'))

    def test_roll_cold_start_window_and_exact_even_median(self):
        panel = make_panel(63)
        output = indexed(panel)
        for i, row in enumerate(panel):
            quote = output[row['target_label_utc'], 'QM_ROLL_P2', 'BOTH']
            self.assertEqual(quote['width_fallback'], i < 61)
        first = output[panel[61]['target_label_utc'], 'QM_ROLL_P2', 'BOTH']
        expected = median([r['ax_ask_aud']-r['ax_bid_aud'] for r in panel[:60]])
        self.assertEqual(expected, D('.025'))
        self.assertEqual(first['spread_raw_aud'], expected)
        self.assertEqual(first['feature_last_label_utc'], panel[59]['target_label_utc'])
        self.assertEqual(first['feature_max_available_utc'], panel[59]['target_available_utc'])

    def test_missing_continuous_window_falls_back_without_skipping(self):
        panel = make_panel(75)
        target = panel[70]['target_label_utc']
        panel.pop(20)
        output = indexed(panel)
        roll = output[target, 'QM_ROLL_P2', 'BOTH']
        self.assertTrue(roll['width_fallback'])
        self.assertEqual(roll['spread_raw_aud'], D('.08'))
        self.assertEqual(roll['feature_last_label_utc'], '')
        self.assertFalse(output[target, 'QM_LAG_P2', 'BOTH']['width_fallback'])

    def test_strict_boundary_persistence_and_venue_transfer(self):
        panel = make_panel(3)
        output = indexed(panel)
        for i, row in enumerate(panel):
            strict = output[row['target_label_utc'], 'ASX_QUOTE_STRICT', 'BOTH']
            boundary = output[row['target_label_utc'], 'ASX_QUOTE_BOUNDARY', 'BOTH']
            self.assertEqual(strict['width_fallback'], i < 2)
            self.assertEqual(boundary['width_fallback'], i < 1)
        target = panel[2]['target_label_utc']
        self.assertEqual(output[target, 'QM_LAG_P2', 'BOTH']['spread_raw_aud'], D('.03'))
        for side in ('bid', 'ask'):
            self.assertEqual(output[target, 'ASX_QUOTE_STRICT', 'BOTH'][f'{side}_raw_aud'], panel[0][f'ax_{side}_aud'])
            self.assertEqual(output[target, 'ASX_QUOTE_BOUNDARY', 'BOTH'][f'{side}_raw_aud'], panel[1][f'ax_{side}_aud'])
            self.assertEqual(output[target, 'OWN_QUOTE_STRICT', 'NDQ.CHA'][f'{side}_raw_aud'], panel[0][f'cha_{side}_aud'])
        self.assertEqual(output[target, 'ASX_QUOTE_BOUNDARY', 'BOTH']['feature_max_available_utc'], panel[2]['decision_utc'])

    def test_current_and_future_target_quote_perturbations_do_not_leak(self):
        panel = make_panel(75)
        base = indexed(panel)
        changed = deepcopy(panel)
        cutoff = 65
        for row in changed[cutoff:]:
            for venue in ('ax', 'cha'):
                row[f'{venue}_bid_aud'] += D(7)
                row[f'{venue}_ask_aud'] += D(9)
                row[f'{venue}_mid_aud'] += D(8)
        after = indexed(changed)
        safe_labels = {r['target_label_utc'] for r in panel[:cutoff+1]}
        self.assertEqual({k:v for k,v in base.items() if k[0] in safe_labels},
                         {k:v for k,v in after.items() if k[0] in safe_labels})
        # Boundary is allowed to respond one decision later; strict two later.
        label1, label2 = panel[66]['target_label_utc'], panel[67]['target_label_utc']
        self.assertNotEqual(base[label1, 'ASX_QUOTE_BOUNDARY', 'BOTH'], after[label1, 'ASX_QUOTE_BOUNDARY', 'BOTH'])
        self.assertEqual(base[label1, 'ASX_QUOTE_STRICT', 'BOTH'], after[label1, 'ASX_QUOTE_STRICT', 'BOTH'])
        self.assertNotEqual(base[label2, 'ASX_QUOTE_STRICT', 'BOTH'], after[label2, 'ASX_QUOTE_STRICT', 'BOTH'])

    def test_original_public_tick_api_and_endpoint_boundaries(self):
        panel = make_panel(3)
        output = indexed(panel)
        label = panel[2]['target_label_utc']
        q0 = output[label, 'Q0_P2', 'BOTH']
        baseline = make_quotes(D(64), D('.04')/D(64), D('.01'))
        self.assertEqual(q0['bid_tick_aud'], baseline['bid_tick_aud'])
        self.assertEqual(q0['ask_tick_aud'], baseline['ask_tick_aud'])
        persistent = output[label, 'ASX_QUOTE_STRICT', 'BOTH']
        self.assertEqual(persistent['bid_tick_aud'], panel[0]['ax_bid_aud'])
        self.assertEqual(persistent['ask_tick_aud'], panel[0]['ax_ask_aud'])
        panel[0]['L_known_aud'] = D('63.999999999999999999999999999999')
        panel[0]['U_known_aud'] = D('64.020000000000000000000000000001')
        narrow = indexed(panel)[panel[0]['target_label_utc'], 'QE_HEDGE_ONLY_P2', 'BOTH']
        self.assertEqual(narrow['bid_tick_aud'], D('63.99'))
        self.assertEqual(narrow['ask_tick_aud'], D('64.03'))

    def test_explicit_rejection_of_bad_interface_or_timing(self):
        panel = make_panel(3)
        with self.assertRaises(ValueError):
            build_quotes(panel, pricing(panel)[:-1])
        with self.assertRaises(ValueError):
            build_quotes(list(reversed(panel)), pricing(panel))
        changed = deepcopy(panel)
        changed[0]['target_available_utc'] = changed[0]['target_label_utc']
        with self.assertRaises(ValueError):
            build_quotes(changed, pricing(changed))
        changed = deepcopy(panel)
        changed[0]['marginal_rate'] = D('.0001')
        with self.assertRaises(ValueError):
            build_quotes(changed, pricing(changed))


if __name__ == '__main__':
    unittest.main(verbosity=2)
