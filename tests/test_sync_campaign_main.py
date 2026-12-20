"""Non-attack tests: authorization, ordered checkpoints, credentials and audit semantics."""
import copy
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from sync_campaign_main import state,environment_line,progress,check_remaining_disk
from sync_campaign_main_audit import summarize
from sync_campaign_contract import build
from sync_campaign_pilot import write_new
from prospective_batch import Ledger


class MainCampaignTests(unittest.TestCase):
    def setUp(self):
        self.rows=build()[0]

    def event(self,index=0,kind='trial_started',**kw):
        return dict(kind=kind,trialId=self.rows[index]['trialId'],attemptId='a01',**kw)

    def test_exact_frozen_order_and_counts(self):
        self.assertEqual(len(self.rows),200)
        self.assertEqual(len({r['trialId'] for r in self.rows}),200)
        self.assertTrue(all(sum(r['category']==c for r in self.rows)==40 for c in ('normal','slow','low','medium','high')))

    def test_checkpoint_retains_valid_and_identifies_next(self):
        events=[self.event(),self.event(kind='trial_finished',valid=True,wallClockSeconds=197)]
        s=state(events,self.rows)
        self.assertEqual(s['valid'],{self.rows[0]['trialId']})
        self.assertFalse(s['incomplete'])

    def test_failed_attempt_preserved_not_a_valid_miss(self):
        events=[self.event(),self.event(kind='trial_finished',valid=False,wallClockSeconds=20)]
        s=state(events,self.rows)
        self.assertEqual(s['invalid'],[self.rows[0]['trialId']]);self.assertFalse(s['valid'])

    def test_incomplete_attempt_identified(self):
        self.assertEqual(state([self.event()],self.rows)['incomplete'],{self.rows[0]['trialId']})

    def test_duplicate_and_out_of_order_rejected(self):
        for events in ([self.event(),self.event()],[self.event(1)]):
            with self.assertRaises(ValueError):state(events,self.rows)

    def test_unplanned_and_mismatched_attempt_rejected(self):
        bad=self.event();bad['trialId']='syncpilot-v1-B0-normal-r01'
        with self.assertRaises(ValueError):state([bad],self.rows)
        done=self.event(kind='trial_finished',valid=True);done['attemptId']='a02'
        with self.assertRaises(ValueError):state([self.event(),done],self.rows)

    def test_finish_or_audit_without_start_rejected(self):
        for e in (self.event(kind='trial_finished',valid=True),self.event(kind='trial_audited')):
            with self.assertRaises(ValueError):state([e],self.rows)

    def test_environment_escaping_and_no_injection(self):
        self.assertEqual(environment_line('EXAMPLE','a"b\\c$!'), 'EXAMPLE="a\\"b\\\\c$!"\n')
        for value in ('','a\nb','a\rb','a\0b'):
            with self.assertRaises(ValueError):environment_line('EXAMPLE',value)

    def test_progress_independent_of_detector_performance(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            with (p/'main-full-ledger.jsonl').open('w') as f:
                import json
                for r in self.rows:f.write(json.dumps(r)+'\n')
            ledger=Ledger(p/'execution-ledger')
            ledger.append('trial_started',trialId=self.rows[0]['trialId'],attemptId='a01')
            ledger.append('trial_finished',trialId=self.rows[0]['trialId'],attemptId='a01',valid=True,wallClockSeconds=200)
            s=progress(p)
            self.assertEqual((s['planned'],s['attempted'],s['valid'],s['remaining']),(200,1,1,199))
            self.assertEqual(s['meanCompletedWallSeconds'],200)

    def test_summary_misses_remain_denominator_and_delay_null(self):
        metric=dict(TP=0,TN=1,FP=0,FN=1,F1=0.,FPR=0.)
        base=dict(conditionId='B0',category='low',wallClockSeconds=197,
                  evaluation=dict(attackEvent=dict(totalAttackEvents=1,outcome='missed',firstDetectionSeconds=None),
                    decisionAgeSeconds=dict(mean=10),availability=.9,currentState=metric,sourceWindow=metric,
                    acceptedAllStreamPayloadBytes=100))
        hit=copy.deepcopy(base);hit['evaluation']['attackEvent'].update(outcome='late',firstDetectionSeconds=20)
        s=summarize([base,hit])[0]
        self.assertEqual((s['attackEvents'],s['missed'],s['late'],s['detectedDelayN']),(2,1,1,1))
        self.assertEqual(s['conditionalLiveDelaySeconds']['median'],20)
        self.assertEqual(s['eventRecall'],.5)

    def test_no_attack_controls_do_not_create_events(self):
        metric=dict(TP=0,TN=1,FP=0,FN=0,F1=None,FPR=0.)
        r=dict(conditionId='B0',category='normal',wallClockSeconds=197,
               evaluation=dict(attackEvent=dict(totalAttackEvents=0,outcome='not_applicable'),
                 decisionAgeSeconds=dict(mean=10),availability=.9,currentState=metric,sourceWindow=metric,
                 acceptedAllStreamPayloadBytes=100))
        self.assertIsNone(summarize([r])[0]['eventRecall'])

    def test_exclusive_writes_never_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'attempt.json';write_new(p,{'original':True})
            with self.assertRaises(FileExistsError):write_new(p,{'replacement':True})
