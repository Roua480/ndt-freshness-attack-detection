"""Non-attack tests: fake executors only; never starts Mininet or a real probe."""
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from collection_contract import authorize_trial, validate_frozen_contract
from prospective_collect import reserve_attempt, write_new
from prospective_batch import (ROOT, Ledger, completed, frozen_inputs, run_batch,
                               seal_trial, verify_evidence, ResourceGuard)


class FrozenTests(unittest.TestCase):
    def setUp(self):self.manifest,self.sha,self.contract,self.order=frozen_inputs(ROOT)

    def test_frozen_authorization_preserves_all_sixty_identities(self):
        for spec in self.manifest['trials']:
            self.assertEqual(authorize_trial(self.manifest,spec['trialId'],True,self.contract),spec)
        self.assertEqual(self.contract['splitCounts'],dict(train=30,validation=15,test=15))
        self.assertEqual(self.contract['candidatesSeconds'],[1,3,6,8,10,15,20,25])

    def test_unfrozen_or_changed_contract_cannot_authorize(self):
        spec=self.manifest['trials'][0]
        with self.assertRaises(ValueError):authorize_trial(self.manifest,spec['trialId'],True)
        changed=copy.deepcopy(self.contract);changed['candidatesSeconds']=[1]
        with self.assertRaises(ValueError):validate_frozen_contract(self.manifest,changed)
        changed=copy.deepcopy(self.manifest);changed['trials'][0]['split']='test'
        with self.assertRaises(ValueError):validate_frozen_contract(changed,self.contract)

    def test_recorded_order_is_complete_unique_and_reproducible(self):
        ids=[x['trialId'] for x in self.manifest['trials']]
        self.assertEqual(set(self.order['trialIds']),set(ids))
        self.assertEqual(len(self.order['trialIds']),60)
        self.assertNotEqual(self.order['trialIds'],ids)
        self.assertEqual(frozen_inputs(ROOT)[3],self.order)


class LedgerTests(unittest.TestCase):
    def test_exclusive_event_files_verify_and_never_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'ledger';ledger=Ledger(root)
            ledger.append('started',trialId='one');first=(root/'000001.json').read_bytes()
            ledger.append('finished',trialId='one')
            self.assertEqual((root/'000001.json').read_bytes(),first)
            self.assertEqual(len(Ledger(root).events),2)
            path=root/'000001.json';path.chmod(0o644)
            d=json.loads(path.read_text());d['event']['trialId']='changed';path.write_text(json.dumps(d))
            with self.assertRaises(ValueError):Ledger(root)

    def test_missing_event_and_changed_evidence_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ledger=Ledger(root/'ledger')
            ledger.append('one');ledger.append('two')
            (root/'ledger/000001.json').unlink()
            with self.assertRaises(ValueError):Ledger(root/'ledger')
            (root/'raw').write_text('changed')
            with self.assertRaises(ValueError):verify_evidence(root,dict(evidenceSha256={'raw':'wrong'}))

    def test_duplicate_valid_trial_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger=Ledger(Path(tmp)/'ledger')
            for _ in range(2):ledger.append('attempt_finished',trialId='one',valid=True)
            with self.assertRaises(ValueError):completed(ledger)

    def test_heldout_directory_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test';p.mkdir()
            if os.geteuid()==0:seal_trial(p,'test')
            else:
                with self.assertRaises(ValueError):seal_trial(p,'test')
            self.assertEqual(p.stat().st_mode&0o777,0o700)


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.limits=frozen_inputs(ROOT)[2]['resourceStops']
        self.sample=dict(monotonicNs=0,oomKills=0,freeDiskBytes=10**10,availableMemoryBytes=10**9)

    def test_brief_low_memory_recovers_but_sustained_stops(self):
        guard=ResourceGuard(self.limits)
        guard.check(dict(self.sample,availableMemoryBytes=1))
        guard.check(dict(self.sample,monotonicNs=29*10**9,availableMemoryBytes=1))
        guard.check(dict(self.sample,monotonicNs=30*10**9))
        guard.check(dict(self.sample,monotonicNs=31*10**9,availableMemoryBytes=1))
        with self.assertRaisesRegex(ValueError,'Sustained'):
            guard.check(dict(self.sample,monotonicNs=61*10**9,availableMemoryBytes=1))

    def test_disk_and_oom_fail_without_workload_or_model(self):
        with self.assertRaisesRegex(ValueError,'disk'):
            ResourceGuard(self.limits).check(dict(self.sample,freeDiskBytes=1))
        guard=ResourceGuard(self.limits);guard.check(self.sample)
        with self.assertRaisesRegex(ValueError,'OOM'):
            guard.check(dict(self.sample,oomKills=1))

    def test_high_cpu_is_recorded_not_a_performance_exclusion(self):
        ResourceGuard(self.limits).check(dict(self.sample,cpuBusyPercent=100))


class BatchTests(unittest.TestCase):
    def exercise(self,root,fail_identity=None,crash_finish=False):
        inputs=frozen_inputs(ROOT);calls=[]
        def fake_execute(code,manifest,sha,spec,output,attempt,frozen_contract):
            calls.append(spec['trialId'])
            path=reserve_attempt(output,manifest,sha,spec,attempt)
            write_new(path/'fixture.json',dict(testFixtureOnly=True))
            return 1 if spec['trialId']==fail_identity else 0
        class Watch:
            failure=None
            def __init__(self,path,*args):self.path=path
            def __enter__(self):self.path.write_text('{"fixture":true}\n');return self
            def __exit__(self,*args):pass
        code=root/'code';code.mkdir(exist_ok=True)
        stack=[patch('prospective_batch.frozen_inputs',return_value=inputs),
               patch('prospective_batch.source_revision',return_value='fixture-commit'),
               patch('prospective_batch.preflight',return_value={'fixture':True}),
               patch('prospective_batch.ResourceWatch',Watch),
               patch('prospective_batch.execute_pilot',side_effect=fake_execute),
               patch('prospective_batch.audit_attempt',return_value={'valid':True}),
               patch('prospective_batch.audit_resources',return_value={'fixture':True}),
               patch('prospective_batch.process_conflicts',return_value=([],[])),
               patch('prospective_batch.seal_trial'),
               patch('prospective_batch.audit_dataset',return_value={'complete':True}),
               patch('sys.stdout',new=io.StringIO())]
        if crash_finish:stack.append(patch('prospective_batch.record_finish',side_effect=RuntimeError('simulated crash')))
        from contextlib import ExitStack
        with ExitStack() as contexts:
            for item in stack:contexts.enter_context(item)
            rc=run_batch(code,root/'prospective-v1-raw','fixture-commit')
        return rc,calls

    def test_sixty_fake_trials_then_resume_runs_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            rc,calls=self.exercise(root)
            self.assertEqual(rc,0);self.assertEqual(len(calls),60)
            rc,calls=self.exercise(root)
            self.assertEqual((rc,calls),(0,[]))
            ledger=Ledger(root/'prospective-v1-raw/ledger')
            self.assertEqual(len(completed(ledger)),60)

    def test_first_failure_stops_and_no_automatic_retry(self):
        first=frozen_inputs(ROOT)[3]['trialIds'][0]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            rc,calls=self.exercise(root,fail_identity=first)
            self.assertEqual((rc,calls),(1,[first]))
            with self.assertRaisesRegex(ValueError,'explicit'):self.exercise(root)

    def test_crash_after_completion_receipt_recovers_without_repeating(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaisesRegex(RuntimeError,'simulated crash'):self.exercise(root,crash_finish=True)
            rc,calls=self.exercise(root)
            self.assertEqual(rc,0)
            self.assertEqual(len(calls),59)
            self.assertNotIn(frozen_inputs(ROOT)[3]['trialIds'][0],calls)


if __name__=='__main__':unittest.main()
