"""Connected forward workflow, using temporary synthetic input only."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from src.forecasting.pipeline import CONFIG, build_forward_panel, run_forecast
from src.intraday.processing import build_intraday_tables
from src.pipeline import _synthetic_inputs


class ForwardPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory()
        folder = Path(cls.scratch.name)
        ordinary = json.loads(CONFIG.read_text())
        cls.config = json.loads(CONFIG.read_text(), parse_float=Decimal)
        _synthetic_inputs(folder, ordinary, count=4320)
        tables = build_intraday_tables(
            {key: folder / (key + '.csv') for key in ('ndq', 'nq', 'fx')},
            ordinary['time'], instruments=ordinary['instruments'], root=folder,
        )
        cls.canonical, cls.aligned = tables['canonical_quotes'], tables['aligned_panel']
        cls.panel = build_forward_panel(cls.canonical, cls.aligned, cls.config)

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def test_full_panel_clock_and_original_decimal_targets(self):
        self.assertEqual(len(self.panel), 4320)
        for row in self.panel:
            decision = datetime.fromisoformat(row['decision_utc'])
            self.assertEqual(datetime.fromisoformat(row['target_label_utc']), decision)
            self.assertEqual(datetime.fromisoformat(row['hedge_label_utc']), decision - timedelta(seconds=5))
            self.assertEqual(datetime.fromisoformat(row['hedge_available_utc']), decision)
            self.assertEqual(datetime.fromisoformat(row['target_available_utc']), decision + timedelta(seconds=5))
        first = self.panel[0]
        source = self.canonical.loc[self.canonical.ric.eq('NDQ.AX') &
                                    self.canonical.label_time_utc.eq(first['target_label_utc'])].iloc[0]
        raw = json.loads(source.raw_fields)
        self.assertEqual(first['ax_bid_aud'], Decimal(raw['Close Bid']))
        self.assertEqual(first['ax_ask_aud'], Decimal(raw['Close Ask']))
        self.assertEqual(first['ax_mid_aud'], (Decimal(raw['Close Bid']) + Decimal(raw['Close Ask'])) / 2)
        self.assertFalse({'raw_fields', 'source_row'} & set(first))
        self.assertEqual([self.panel[i]['phase'] for i in (0, 1440, 2880)],
                         ['train', 'validation', 'holdout'])

    def test_incomplete_targets_are_rejected_without_sample_shrinkage(self):
        aligned = self.aligned.drop(self.aligned.index[self.aligned.time_scenario_id.eq('A0')][0])
        with self.assertRaisesRegex(ValueError, '4,320 valid paired'):
            build_forward_panel(self.canonical, aligned, self.config)

    def test_missing_prior_hedge_is_not_filled(self):
        first_hedge = self.panel[0]['hedge_label_utc']
        keep = ~(self.canonical.ric.eq('NQc1') & self.canonical.label_time_utc.eq(first_hedge))
        with self.assertRaisesRegex(ValueError, 'exact prior hedge'):
            build_forward_panel(self.canonical.loc[keep], self.aligned, self.config)

    def test_hedge_availability_at_wrong_boundary_is_rejected(self):
        canonical = self.canonical.copy(deep=True)
        first_hedge = self.panel[0]['hedge_label_utc']
        mask = canonical.ric.eq('NQc1') & canonical.label_time_utc.eq(first_hedge)
        canonical.loc[mask, 'assumed_available_time'] += timedelta(seconds=5)
        with self.assertRaisesRegex(ValueError, 'availability must equal decision'):
            build_forward_panel(canonical, self.aligned, self.config)

    def test_raw_decimal_target_must_match_validated_quote(self):
        canonical = self.canonical.copy(deep=True)
        first = self.panel[0]['target_label_utc']
        index = canonical.index[canonical.ric.eq('NDQ.AX') & canonical.label_time_utc.eq(first)][0]
        raw = json.loads(canonical.at[index, 'raw_fields'])
        raw['Close Bid'] = str(Decimal(raw['Close Bid']) + 1)
        canonical.at[index, 'raw_fields'] = json.dumps(raw)
        with self.assertRaisesRegex(ValueError, 'validated numeric identity'):
            build_forward_panel(canonical, self.aligned, self.config)


class ForecastCommandTests(unittest.TestCase):
    def test_mode_and_destination_checks_happen_before_input_access(self):
        with self.assertRaises(ValueError):
            run_forecast()
        with self.assertRaises(ValueError):
            run_forecast(data_dir='unused', demo=True)
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / 'keep.txt'
            marker.write_text('previous result')
            with self.assertRaises(FileExistsError):
                run_forecast(data_dir='unused', output_dir=folder)
            self.assertEqual(marker.read_text(), 'previous result')

    def test_demo_connects_models_quotes_and_aggregate_evaluation(self):
        with tempfile.TemporaryDirectory() as folder:
            result = run_forecast(demo=True, output_dir=folder)
            saved = json.loads((Path(folder) / 'receipt.json').read_text())
            self.assertEqual(saved, result['receipt'])
            self.assertTrue(saved['synthetic'])
            self.assertTrue(saved['sources_unchanged'])
            self.assertTrue(saved['outputs_are_aggregate_only'])
            self.assertFalse(saved['availability_verified'])
            self.assertEqual(saved['N_target_labels'], 4320)
            self.assertEqual(saved['paired_target_observations'], 8640)
            self.assertEqual(saved['pricing_predictions'], 4320 * 13)
            self.assertEqual(saved['quote_predictions'], 4320 * 20)
            self.assertEqual(saved['mature_common_labels'], 3959)
            self.assertEqual(saved['phases'], dict(train=1440, validation=1440, holdout=1440))
            self.assertEqual({p.name for p in Path(folder).iterdir()},
                             {'receipt.json', 'pricing_metrics.csv', 'quote_metrics.csv',
                              'quote_error_decomposition.csv'})
            for name, expected_hash in saved['output_sha256'].items():
                path = Path(folder) / name
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected_hash)
                with path.open() as stream:
                    rows = list(csv.DictReader(stream))
                self.assertGreater(len(rows), 0)
                self.assertFalse({'raw_fields', 'source_row', 'target_label_utc', 'decision_utc'} & set(rows[0]))
                self.assertTrue(all(int(row['N']) > 1 for row in rows))
            for field in ('pricing_metrics', 'quote_metrics'):
                holdout = [row for row in result[field] if row['group'] == 'phase:holdout']
                self.assertTrue(holdout)
                self.assertTrue(all(row['N'] == 1440 for row in holdout))
            prices = result['pricing_metrics']
            full = [row for row in prices if row['group'] == 'all']
            self.assertTrue(all(row['N'] == (4320 if row['scope'] == 'all_targets' else 3959)
                                for row in full))
            self.assertTrue({'P2_F', 'PD_F', 'PM_FIXED', 'PM_ROLL', 'OWN_LAG_STRICT'} <=
                            {row['model'] for row in prices})
            self.assertTrue({'Q1_P2', 'Q1_PM_ROLL', 'QE_MARGINAL_PM_ROLL', 'QM_ROLL_PM_ROLL',
                             'OWN_QUOTE_STRICT'} <= {row['model'] for row in result['quote_metrics']})
            for row in result['quote_error_decomposition']:
                base = row['center_mse'] + row['width_mse_quarter']
                self.assertAlmostEqual(row['bid_mse_identity'], base - row['cross_mean_center_times_width'])
                self.assertAlmostEqual(row['ask_mse_identity'], base + row['cross_mean_center_times_width'])


if __name__ == '__main__':
    unittest.main()
