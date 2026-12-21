import unittest,copy
from final_sync_campaign import build,CONDITIONS
from sync_campaign_main_audit import slow_false_alerts
from sync_campaign_main import state

class FinalCampaignTests(unittest.TestCase):
    def test_counts_and_new_ids(self):
        rows=build();self.assertEqual(len(rows),150);self.assertEqual(len({r['trialId'] for r in rows}),150)
        for c in CONDITIONS:
            for category in ('normal','slow','low','medium','high'):
                self.assertEqual(sum(r['conditionId']==c[0] and r['category']==category for r in rows),3)
    def test_corrected_slow_counts_and_bounded_attacks(self):
        for condition in CONDITIONS:
            rows=[r for r in build() if r['conditionId']==condition[0]]
            self.assertEqual({r['connections'] for r in rows if r['category']=='slow'},{2,6,10})
            for r in rows:
                if r['mode']!='normal':self.assertIn(r['connections'],(2,6,10));self.assertEqual(r['holdSeconds'],15)
    def test_deterministic_order_matched_independent_seed_blocks(self):
        rows=build();self.assertEqual(rows,build())
        seeds={}
        for r in rows:seeds.setdefault((r['category'],r['repetition']),set()).add(r['seed'])
        self.assertTrue(all(len(s)==1 for s in seeds.values()))
        self.assertEqual(len({next(iter(s)) for s in seeds.values()}),15)
    def test_timing_and_impairment_scope(self):
        for r in build():
            self.assertLess(r['plannedOnsetOffsetSeconds']+3+60+1+r['intervalSeconds']+r['delaySeconds']+3,180)
            self.assertFalse(r['delaySeconds'] and r['loss']);self.assertEqual(r['observerIntervalSeconds'],1)
    def test_active_slow_boundaries_and_valid_no_decisions(self):
        truth=dict(actualStartMonotonicNs=10,actualEndMonotonicNs=20)
        decisions=[dict(decisionEndMonotonicNs=t,prediction=1) for t in (9,10,19,20)]
        result=slow_false_alerts(decisions,truth)
        self.assertEqual(result['fullTrial']['falseAlerts'],4);self.assertEqual(result['activeSlowSession']['falseAlerts'],2)
        self.assertIsNone(slow_false_alerts([],truth)['activeSlowSession']['falseAlertRate'])
    def test_valid_miss_checkpoint_and_failed_attempt_distinction(self):
        rows=build();base=dict(trialId=rows[0]['trialId'],attemptId='a01')
        e=[dict(base,kind='trial_started'),dict(base,kind='trial_finished',valid=True,wallClockSeconds=195)]
        self.assertEqual(state(e,rows)['valid'],{rows[0]['trialId']})
        e[1]['valid']=False;self.assertEqual(state(e,rows)['invalid'],[rows[0]['trialId']])

if __name__=='__main__':unittest.main()
