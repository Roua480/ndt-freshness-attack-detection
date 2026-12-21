import unittest
from unittest.mock import patch
from collections import Counter
import final_sync_campaign as c

class RevisedCampaignTests(unittest.TestCase):
    def setUp(self):
        self.profile=patch.multiple(c,TRIAL_COUNT=200,REPETITIONS=4,REVISED=True,PHASES=(.125,.625,.375,.875))
        self.profile.start();self.addCleanup(self.profile.stop);self.rows=c.build()
    def test_exact_cells_and_no_old_ids(self):
        self.assertEqual(len(self.rows),200);self.assertEqual(len({r['trialId'] for r in self.rows}),200)
        self.assertTrue(all(r['trialId'].startswith('synclr-final-v2-') for r in self.rows))
        self.assertEqual(Counter(r['category'] for r in self.rows),{cat:40 for cat in c.CATEGORIES})
        for condition in c.CONDITIONS:
            for cat in c.CATEGORIES:self.assertEqual(sum(r['conditionId']==condition[0] and r['category']==cat for r in self.rows),4)
    def test_two_each_duration_and_all_phases_per_attack_cell(self):
        for condition in c.CONDITIONS:
            for cat in ('low','medium','high'):
                cell=[r for r in self.rows if r['category']==cat and r['conditionId']==condition[0]]
                self.assertEqual(Counter(r['holdSeconds'] for r in cell),{6:2,15:2})
                self.assertEqual({r['phaseFraction'] for r in cell},set(c.PHASES))
                for duration in (6,15):
                    phases=sorted(r['phaseFraction'] for r in cell if r['holdSeconds']==duration)
                    self.assertEqual(phases[1]-phases[0],.5)
    def test_duration_phase_counterbalance_across_conditions(self):
        for cat in ('low','medium','high'):
            for phase in c.PHASES:
                self.assertEqual(Counter(r['holdSeconds'] for r in self.rows if r['category']==cat and r['phaseFraction']==phase),{6:5,15:5})
    def test_controls_and_other_parameters_preserved(self):
        for r in self.rows:
            self.assertEqual(r['measuredDurationSeconds'],180);self.assertEqual(r['horizonSeconds'],60)
            self.assertEqual(r['sourceIntervalSeconds'],1);self.assertEqual(r['observerIntervalSeconds'],1)
            self.assertEqual(r['headerIntervalSeconds'],2)
            if r['category']=='slow':self.assertEqual(r['holdSeconds'],15);self.assertIn(r['connections'],(2,6,10))
            if r['category']=='normal':self.assertIsNone(r['connections']);self.assertIsNone(r['holdSeconds'])
            if r['mode']=='attack':self.assertEqual(r['connections'],dict(low=2,medium=6,high=10)[r['category']])
    def test_horizons_order_and_seed_rules(self):
        self.assertEqual(self.rows,c.build())
        for r in self.rows:
            self.assertLess(r['plannedOnsetOffsetSeconds']+3+60+1+r['intervalSeconds']+r['delaySeconds']+3,180)
            self.assertEqual(r['seed'],730000+100*c.CATEGORIES.index(r['category'])+10*r['repetition'])
        self.assertEqual(Counter(r['holdSeconds'] for r in self.rows if r['mode']=='attack'),{6:60,15:60})

if __name__=='__main__':unittest.main()
