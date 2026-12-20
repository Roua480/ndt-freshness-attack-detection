"""Non-attack tests: authorization, ordered checkpoints, credentials and audit semantics."""
import copy
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from sync_campaign_main import state,environment_line,progress,check_remaining_disk,remote_revision,git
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

    def test_privileged_remote_check_drops_to_research_identity(self):
        from types import SimpleNamespace
        account=SimpleNamespace(pw_dir='/home/research',pw_name='research',pw_gid=1000)
        with patch('sync_campaign_main.os.geteuid',return_value=0), \
             patch.dict('os.environ',{'SUDO_UID':'1000','HOME':'/root'}), \
             patch('sync_campaign_main.pwd.getpwuid',return_value=account), \
             patch('sync_campaign_main.os.getgrouplist',return_value=[1000]), \
             patch('sync_campaign_main.subprocess.check_output',return_value='abc refs/heads/codex/sync-campaign-design-pilot\n') as command:
            self.assertEqual(remote_revision(),'abc')
            kw=command.call_args.kwargs
            self.assertEqual((kw['user'],kw['group'],kw['env']['HOME']),(1000,1000,'/home/research'))
            self.assertEqual(kw['env']['GIT_TERMINAL_PROMPT'],'0')
            self.assertEqual(kw['timeout'],30)

    def test_direct_root_launch_does_not_request_github_credentials(self):
        with patch('sync_campaign_main.os.geteuid',return_value=0), \
             patch.dict('os.environ',{'SUDO_UID':'0'}), \
             patch('sync_campaign_main.subprocess.check_output') as command:
            with self.assertRaisesRegex(ValueError,'root Git credentials'):remote_revision()
            command.assert_not_called()

    def test_ordinary_remote_check_remains_noninteractive(self):
        with patch('sync_campaign_main.os.geteuid',return_value=1000), \
             patch('sync_campaign_main.subprocess.check_output',return_value='abc refs/heads/codex/sync-campaign-design-pilot\n') as command:
            self.assertEqual(remote_revision(),'abc')
            self.assertNotIn('user',command.call_args.kwargs)
            self.assertEqual(command.call_args.kwargs['env']['GIT_TERMINAL_PROMPT'],'0')

    def test_system_service_local_git_uses_checkout_owner_without_sudo_environment(self):
        from types import SimpleNamespace
        account=SimpleNamespace(pw_dir='/home/research',pw_name='research',pw_gid=1000)
        with patch('sync_campaign_main.os.geteuid',return_value=0), \
             patch('sync_campaign_main.ROOT') as root, \
             patch.dict('os.environ',{},clear=True), \
             patch('sync_campaign_main.pwd.getpwuid',return_value=account), \
             patch('sync_campaign_main.os.getgrouplist',return_value=[1000]), \
             patch('sync_campaign_main.subprocess.check_output',return_value='abc\n') as command:
            root.stat.return_value.st_uid=1000
            self.assertEqual(git('rev-parse','HEAD'),'abc')
            kw=command.call_args.kwargs
            self.assertEqual((kw['user'],kw['group'],kw['env']['HOME']),(1000,1000,'/home/research'))
            self.assertNotIn('safe.directory',' '.join(command.call_args.args[0]))

    def test_ordinary_local_git_keeps_user_identity(self):
        with patch('sync_campaign_main.os.geteuid',return_value=1000), \
             patch('sync_campaign_main.subprocess.check_output',return_value='abc\n') as command:
            self.assertEqual(git('rev-parse','HEAD'),'abc')
            self.assertNotIn('user',command.call_args.kwargs)
