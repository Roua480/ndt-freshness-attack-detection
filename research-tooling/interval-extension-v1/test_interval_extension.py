import unittest
from collections import Counter
import interval_extension as m
class ExtensionTests(unittest.TestCase):
    def setUp(self): self.rows=m.build()
    def test_40_unique_new_trials(self):
        self.assertEqual(len(self.rows),40);self.assertEqual(len({r['trialId'] for r in self.rows}),40)
        self.assertTrue(all(r['trialId'].startswith('synclr-interval-ext-v1-') for r in self.rows))
    def test_conditions_only_10_20(self):
        self.assertEqual({(r['conditionId'],r['intervalSeconds'],r['delaySeconds'],r['loss']) for r in self.rows},{('I10',10,0,0),('I20',20,0,0)})
    def test_cells_and_attack_balance(self):
        for c in ('I10','I20'):
            for cat in m.CATEGORIES:
                rows=[r for r in self.rows if r['conditionId']==c and r['category']==cat]
                self.assertEqual(len(rows),4)
                if cat in ('low','medium','high'):self.assertEqual(Counter(r['holdSeconds'] for r in rows),{6:2,15:2})
    def test_phase_duration_counterbalance(self):
        for cat in ('low','medium','high'):
            for phase in m.PHASES:
                self.assertEqual(Counter(r['holdSeconds'] for r in self.rows if r['category']==cat and r['phaseFraction']==phase),{6:1,15:1})
    def test_unchanged_timing_contract(self):
        for r in self.rows:
            self.assertEqual((r['sourceIntervalSeconds'],r['observerIntervalSeconds'],r['measuredDurationSeconds'],r['horizonSeconds']),(1,1,180,60))
            self.assertLessEqual(r['plannedOnsetOffsetSeconds']+3+60+1+r['intervalSeconds']+3,180)
    def test_corrected_bounded_workloads(self):
        for r in self.rows:
            if r['category']=='normal':self.assertIsNone(r['connections'])
            elif r['category']=='slow':self.assertEqual(r['connections'],(2,6,10,6)[r['repetition']-1]);self.assertEqual(r['holdSeconds'],15)
            else:self.assertEqual(r['connections'],dict(low=2,medium=6,high=10)[r['category']])
            self.assertEqual(r['headerIntervalSeconds'],2)
    def test_deterministic_order(self):self.assertEqual(self.rows,m.build())
    def test_model_and_output_isolation(self):
        self.assertEqual(m.MODEL,'fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8')
        self.assertEqual(m.OUTPUT.name,'sync-interval-extension-v1')
        self.assertEqual(m.UNIT,'eece499-sync-interval-extension-v1')
        self.assertNotEqual(m.TOOL.parent,m.ROOT)
    def test_reuse_frozen_core(self):
        text=m.TOOL.read_text();self.assertIn('from sync_campaign_main import run_trial',text)
        self.assertIn('analyse_main_attempt(path,row)',text)
        self.assertIn("str(TOOL),'--execute'",text)
        self.assertNotIn('use_revised_200()',text)
if __name__=='__main__':unittest.main(verbosity=2)
