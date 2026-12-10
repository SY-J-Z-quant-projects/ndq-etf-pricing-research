"""Aggregate-only output and input/output safety of the diagnostics entry point."""
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from src.analysis.pipeline import run_diagnostics


class DiagnosticPipelineTests(unittest.TestCase):
    def test_mode_is_explicit_and_missing_input_does_not_create_outputs(self):
        with self.assertRaises(ValueError):
            run_diagnostics()
        with self.assertRaises(ValueError):
            run_diagnostics(data_dir='unused', demo=True)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'output'
            with self.assertRaises(FileNotFoundError):
                run_diagnostics(data_dir=Path(folder) / 'missing', output_dir=output)
            self.assertFalse(output.exists())

    def test_existing_outputs_and_symlinks_are_protected_before_input_access(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'results'
            target.mkdir()
            marker = target / 'keep.txt'
            marker.write_text('preserve')
            with self.assertRaises(FileExistsError):
                run_diagnostics(data_dir='unused', output_dir=target)
            self.assertEqual(marker.read_text(), 'preserve')
            link = Path(folder) / 'linked'
            link.symlink_to(target, target_is_directory=True)
            with self.assertRaises(ValueError):
                run_diagnostics(data_dir='unused', output_dir=link)
            with self.assertRaises(ValueError):
                run_diagnostics(data_dir='unused', output_dir=marker)

    def test_full_synthetic_diagnostics_export_only_aggregate_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            result = run_diagnostics(demo=True, output_dir=folder)
            receipt = result['receipt']
            self.assertTrue(receipt['synthetic'])
            self.assertTrue(receipt['sources_unchanged'])
            self.assertTrue(receipt['outputs_are_aggregate_only'])
            self.assertFalse(receipt['availability_verified'])
            self.assertEqual(receipt['N_target_labels_per_venue'], 4320)
            self.assertEqual(receipt['pricing_records_in_memory'], 34560)
            self.assertEqual(receipt['quote_records_in_memory'], 77760)
            self.assertEqual(len(result['tables']), 21)
            folder = Path(folder)
            self.assertEqual(json.loads((folder/'receipt.json').read_text()), receipt)
            self.assertEqual(len(list(folder.glob('*.csv'))), 21)
            forbidden = {'raw_fields', 'source_file', 'market_label_time_utc', 'bid_tick_aud', 'ask_tick_aud'}
            for name, rows in result['tables'].items():
                self.assertTrue(rows, name)
                self.assertTrue(forbidden.isdisjoint(rows[0]), name)
                with (folder/(name+'.csv')).open(newline='') as stream:
                    self.assertEqual(len(list(csv.DictReader(stream))), len(rows))
            for name, digest in receipt['output_sha256'].items():
                self.assertEqual(hashlib.sha256((folder/name).read_bytes()).hexdigest(), digest)
            identity = result['tables']['venue_paired_identity'][0]
            self.assertLess(identity['bps_identity_max_abs_residual'], 1e-45)
            bias = result['tables']['pricing_bias_decomposition'][0]
            self.assertAlmostEqual(bias['mse_bps2'], bias['variance_population_bps2']+bias['bias_squared_bps2'])
            encoded = json.dumps(result)
            self.assertNotIn(str(folder), encoded)
            self.assertNotIn(str(Path.home()), encoded)
