import copy
import json
import os
from pathlib import Path
import unittest

from reconstruct_windows import FEATURES, POLICY_SHA, aggregate_trial, validate_observations, reconstruct


def fixture():
    # Small explicit unit fixture, never reported as experimental observations.
    rows=[]
    for i in range(10):
        rows.append(dict(runId='fixture',streamId='service_A',sequenceId=i,initialized=True,
                         observationStartMonotonicNs=i*10**9,observationEndMonotonicNs=(i+1)*10**9,
                         windowDurationNs=10**9,values=dict(zip(FEATURES,[i,i,i/10,i+1,2*(i+1)]))))
    return rows,dict(runId='fixture',streamId='service_A',readEndMonotonicNs=0)


class WindowTests(unittest.TestCase):
    def test_endpoint_gauges_and_accumulated_deltas(self):
        obs,b=fixture();validate_observations(obs,b,'fixture')
        rows,audit=aggregate_trial(obs,dict(trial_id='fixture',mode='normal',split='train'),None,6)
        self.assertEqual(len(rows),1)
        self.assertEqual([rows[0][k] for k in FEATURES],[5,5,.5,21,42])
        self.assertEqual(rows[0]['observation_start_ns'],0)
        self.assertEqual(rows[0]['observation_end_ns'],6*10**9)
        self.assertEqual(rows[0]['window_duration_ns'],6*10**9)
        self.assertEqual(audit['tail_base_observations'],4)

    def test_label_recalculation_and_closure_exclusion(self):
        obs,_=fixture();item=dict(trial_id='fixture',mode='attack',split='test')
        rows,audit=aggregate_trial(obs,item,(2*10**9,8*10**9),6)
        self.assertEqual(rows[0]['label'],1)
        rows,audit=aggregate_trial(obs,item,(2*10**9,5*10**9),6)
        self.assertEqual(rows,[]);self.assertEqual(audit['closure_excluded'],1)
        rows,_=aggregate_trial(obs,item,(6*10**9,8*10**9),6)
        self.assertEqual(rows[0]['label'],0)

    def test_missing_sequence_and_duplicate_rejected(self):
        obs,b=fixture()
        for rows in (obs[1:],obs[:4]+obs[5:],obs[:4]+[obs[3]]+obs[4:]):
            with self.assertRaises(ValueError):validate_observations(rows,b,'fixture')

    def test_missing_boundary_and_duration_rejected(self):
        obs,b=fixture()
        for field,value in [('observationStartMonotonicNs',1),('windowDurationNs',0),('observationEndMonotonicNs',0)]:
            rows=copy.deepcopy(obs);rows[0][field]=value
            with self.assertRaises(ValueError):validate_observations(rows,b,'fixture')
        rows=copy.deepcopy(obs);rows[2]['observationStartMonotonicNs']+=1;rows[2]['windowDurationNs']-=1
        with self.assertRaisesRegex(ValueError,'boundary'):validate_observations(rows,b,'fixture')

    def test_invalid_counter_deltas_rejected(self):
        for value in (-1,float('nan'),float('inf'),.5):
            obs,b=fixture();obs[0]['values'][FEATURES[3]]=value
            with self.assertRaises(ValueError):validate_observations(obs,b,'fixture')

    def test_identity_and_feature_validation(self):
        obs,b=fixture();obs[1]['runId']='another'
        with self.assertRaises(ValueError):validate_observations(obs,b,'fixture')
        obs,b=fixture();del obs[0]['values'][FEATURES[0]]
        with self.assertRaises(ValueError):validate_observations(obs,b,'fixture')

    def test_actual_irregular_duration_preserved(self):
        obs,b=fixture();obs[0]['observationStartMonotonicNs']=100;obs[0]['windowDurationNs']-=100;b['readEndMonotonicNs']=100
        validate_observations(obs,b,'fixture')
        rows,_=aggregate_trial(obs,dict(trial_id='fixture',mode='normal',split='train'),None,6)
        self.assertEqual(rows[0]['window_duration_ns'],6*10**9-100)


@unittest.skipUnless(os.environ.get('EECE499_V2_SOURCE'),'Set EECE499_V2_SOURCE for actual V2 validation')
class ActualV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.datasets,cls.manifest=reconstruct(Path(os.environ['EECE499_V2_SOURCE']))

    def test_all_original_rows_reproduced(self):
        self.assertEqual(self.manifest['original_one_second_rows_reproduced'],1760)
        self.assertEqual(self.manifest['policy_sha256'],POLICY_SHA)

    def test_feasibility_counts(self):
        expected={1:[(1056,65),(352,20),(352,19)],6:[(156,10),(52,4),(52,4)],
                  8:[(120,8),(40,2),(40,2)],10:[(84,7),(28,2),(28,2)]}
        for w,values in expected.items():
            for split,(total,positive) in zip(('train','validation','test'),values):
                rows=self.datasets[w][split]
                self.assertEqual((len(rows),sum(r['label'] for r in rows)),(total,positive))

    def test_trial_and_split_isolation_across_all_windows(self):
        assigned={}
        for w,splits in self.datasets.items():
            for split,rows in splits.items():
                for r in rows:
                    self.assertEqual(assigned.setdefault(r['trial_id'],split),split)
                    self.assertEqual(r['split'],split)
                    self.assertEqual(r['last_sequence_id']-r['first_sequence_id']+1,w)
                    self.assertEqual(r['window_duration_ns'],r['observation_end_ns']-r['observation_start_ns'])
                by_trial={}
                for r in rows:
                    previous=by_trial.get(r['trial_id'])
                    if previous:self.assertLessEqual(previous['observation_end_ns'],r['observation_start_ns'])
                    by_trial[r['trial_id']]=r
        self.assertEqual(len(assigned),30)


if __name__=='__main__':unittest.main()
