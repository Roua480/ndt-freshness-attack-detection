"""Synthetic selection/held-out contract tests; no research raw inputs."""
import copy
import hashlib
from pathlib import Path
import tempfile
import time
import unittest

from freeze_primary_detector import write_once,verify_selection,PARAMETERS
from reconstruct_prospective_windows import FEATURES,POLICY_SHA,aggregate
from lr_operational_policy import POLICY,operational_events
from evaluate_frozen_heldout import HeldoutGuard,forbid_fit
from verify_frozen_heldout import independent_groups
from test_prospective_reconstruction import fixture
from test_lr_operational import fixture as event_fixture,add,NS


class HeldoutTests(unittest.TestCase):
    def test_default_still_blocks_test_and_explicit_scope_matches_frozen_semantics(self):
        obs,spec,context,_=fixture();spec['split']='test'
        truth=dict(actualStartMonotonicNs=5*NS,actualEndMonotonicNs=10*NS)
        with self.assertRaises(ValueError):aggregate(obs,spec,truth,context,6,'sha')
        shared,audit=aggregate(obs,spec,truth,context,6,'sha',allowed_splits=('test',))
        independent,tail=independent_groups(obs,spec,truth)
        for actual,expected in zip(shared,independent):
            self.assertTrue(all(actual[k]==v for k,v in expected.items()))
        self.assertEqual(audit['tail_sequence_ids'],[x['sequenceId'] for x in tail])
        self.assertEqual(len(shared),4);self.assertEqual(audit['closure_excluded_groups'],1)
        self.assertEqual(shared[0]['actual_window_duration_ns'],5_700_000_000)

    def test_benign_slow_not_labeled_attack(self):
        obs,spec,context,_=fixture();spec.update(split='test',mode='legitimate_slow',category='slow')
        rows,_=aggregate(obs,spec,dict(actualStartMonotonicNs=NS,actualEndMonotonicNs=20*NS),context,6,'sha',allowed_splits=('test',))
        self.assertTrue(all(r['label']==0 and r['classification_eligible'] for r in rows))

    def test_test_policy_keeps_nine_missed_events_and_null_delay(self):
        events,sources,rows,pred=event_fixture()
        for e in events:e['split']='test'
        add(rows,pred,left=5,right=15,ready=15,seq=1,positive=False)
        records,summary=operational_events(events,rows,pred,sources,split='test')
        self.assertEqual(summary['total_attack_events'],9)
        self.assertEqual(summary['missed_events'],9)
        self.assertTrue(all(r['feature_available_delay_seconds'] is None for r in records))

    def test_no_fit_allowed(self):
        with self.assertRaises(RuntimeError):forbid_fit(None,None,None)

    def test_guard_rejects_unapproved_raw_writes_and_access_before_seal(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);raw=base/'raw';out=base/'new';out.mkdir()
            with (out/'access.jsonl').open('x') as log:
                selection=dict(frozen_snapshots={str(base/'old'):{} })
                seal=dict(verified_before_test_unix_ns=time.time_ns()+10**12,selection_sha256='frozen')
                guard=HeldoutGuard(raw,selection,seal,out,log);p=raw/'prospective/test/a01/run/collector.jsonl'
                with self.assertRaises(PermissionError):guard.check(p)
                guard.allowed.add(p.resolve())
                with self.assertRaises(ValueError):guard.check(p)
                seal['verified_before_test_unix_ns']=0;guard.check(p)
                self.assertEqual(len(guard.accesses),1)
                with self.assertRaises(PermissionError):guard.check(p,True)
                with self.assertRaises(PermissionError):guard.check(out/'selection.json',True)
                with self.assertRaises(PermissionError):guard.check(base/'old/report.json',True)

    def test_selection_exclusive_write_readonly_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder);model=out/'model';model.write_bytes(b'fixture')
            record=dict(classifier='RandomForestClassifier',nominal_window_s=6,features=FEATURES,parameters=PARAMETERS,
                threshold=dict(attack_probability=.5,tie='class 0',implementation='unchanged sklearn RandomForestClassifier.predict'),
                model_path=str(model),model_sha256=hashlib.sha256(b'fixture').hexdigest(),aggregation_policy_sha256=POLICY_SHA,
                event_policy=POLICY,evaluation_code_sha256={})
            h=write_once(out/'selection.json',record,True)
            write_once(out/'selection-seal.json',dict(selection_sha256=h),True)
            verify_selection(out)
            with self.assertRaises(FileExistsError):write_once(out/'selection.json',record)
            model.write_bytes(b'tampered')
            with self.assertRaises(ValueError):verify_selection(out)


if __name__=='__main__':unittest.main()
