"""Portable entry-point checks using only synthetic observations."""
import json
from pathlib import Path
import tempfile
import unittest

from src.pipeline import run_analysis


class PipelineTests(unittest.TestCase):
    def test_input_mode_is_explicit(self):
        with self.assertRaises(ValueError):
            run_analysis()
        with self.assertRaises(ValueError):
            run_analysis(data_dir='unused', demo=True)

    def test_previous_outputs_are_protected_before_reading_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)
            marker=target/'keep.txt'
            marker.write_text('previous result')
            with self.assertRaises(FileExistsError):
                run_analysis(data_dir='unused',output_dir=target)
            self.assertEqual(marker.read_text(),'previous result')

    def test_synthetic_pipeline_covers_all_core_scenarios_and_writes_aggregates(self):
        with tempfile.TemporaryDirectory() as folder:
            result=run_analysis(demo=True,output_dir=folder)
            self.assertTrue(result['synthetic'])
            self.assertEqual(result['panel_summary']['rows'],720)
            self.assertEqual(result['panel_summary']['joint_valid_rows'],720)
            self.assertEqual(result['panel_summary']['reference_checks'],'not_applicable_synthetic')
            self.assertEqual({r['pricing_model_id'] for r in result['pricing_metrics']},{'T','P0','P1','P2'})
            self.assertEqual({r['pricing_reference_id'] for r in result['pricing_metrics']},{'R0','R1','R2'})
            self.assertEqual({r['time_scenario_id'] for r in result['pricing_metrics']},{'A0','A1'})
            self.assertEqual({r['quote_pair_id'] for r in result['quote_metrics']},{'T+Q0','P2+Q0','P2+Q1'})
            self.assertEqual({r['basket_count'] for r in result['quote_metrics']},{'1','5','infinity'})
            whole=[r for r in result['pricing_metrics'] if r['segment']=='all']
            self.assertTrue(all(r['N']==180 and r['N_theoretical']==4320 for r in whole))
            empty=[r for r in result['pricing_metrics'] if r['segment']=='close']
            self.assertTrue(all(r['N']==0 and r['rmse_bps'] is None for r in empty))
            saved=json.loads((Path(folder)/'analysis.json').read_text())
            self.assertEqual(saved,result)
            self.assertEqual({p.name for p in Path(folder).iterdir()},
                             {'analysis.json','pricing_metrics.csv','quote_metrics.csv','market_metrics.csv',
                              'pricing_sample_audit.csv','quote_sample_audit.csv'})


if __name__=='__main__':
    unittest.main()
