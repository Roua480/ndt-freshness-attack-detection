"""No data/model fitting: corrected source guard and frozen selection contract."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import corrected_detector_analysis as analysis
from compare_prospective_rf_windows import FileAccessGuard


class CorrectedAnalysisTests(unittest.TestCase):
    def test_selection_rules_fixed_without_test_evidence(self):
        p=analysis.SELECTION_POLICY
        self.assertEqual(p['threshold'],.5);self.assertEqual(p['tieClass'],0)
        self.assertEqual(p['primary'],[1,3,6,8,10])
        self.assertEqual(p['exploratory'],[15,20,25])
        self.assertIn('policy-B',p['finalLexicographic'][0])
        self.assertFalse(p['newTuning'])

    def test_guard_blocks_test_before_open_and_any_raw_write(self):
        with tempfile.TemporaryDirectory() as td,patch.object(analysis,'RAW',Path(td)):
            guard=analysis.Guard([dict(trialId='sealed',split='test')])
            with self.assertRaises(PermissionError):guard.hook('open',(str(Path(td)/'prospective/sealed/a01/data.json'),'r',0))
            with self.assertRaises(PermissionError):guard.hook('open',(str(Path(td)/'plan.json'),'w',1))
            guard.hook('open',(str(Path(td)/'prospective/allowed/a01/collector.jsonl'),'r',0))
            self.assertEqual(len(guard.reads),1)

    def test_rf_guard_follows_corrected_raw_root(self):
        import json
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);inputs=root/'reconstruction';inputs.mkdir()
            raw=root/'prospective-v2-raw'
            (inputs/'reconstruction-manifest.json').write_text(json.dumps(dict(raw_root=str(raw))))
            guard=FileAccessGuard(inputs,root/'RF')
            with self.assertRaises(PermissionError):guard.check(raw/'prospective/anything/collector.jsonl')
