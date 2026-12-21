"""Bounded corrected contract and diagnostic tests; no network/model fitting."""
import copy
import unittest
from collection_contract import authorize_trial,validate_manifest
from revised_workload_contract import manifest,validate_manifest_v2,COUNTS,validate_delivery_accounting
from revised_workload_analysis import separation,phase_requests
from live_rf_w6 import FEATURES


class RevisedWorkloadTests(unittest.TestCase):
    def test_pilot_and_proposal_counts_and_split_isolation(self):
        from collections import Counter
        pilot=manifest('pilot');proposal=manifest('prospective')
        validate_manifest(pilot);validate_manifest(proposal)
        self.assertEqual(Counter(r['category'] for r in pilot['trials']),{c:3 for c in ('normal','slow','low','medium','high')})
        self.assertEqual(Counter(r['split'] for r in proposal['trials']),dict(train=30,validation=15,test=15))
        self.assertTrue({r['trialId'] for r in pilot['trials']}.isdisjoint(r['trialId'] for r in proposal['trials']))

    def test_count_support_overlaps_in_every_split(self):
        for purpose in ('pilot','prospective'):
            rows=manifest(purpose)['trials']
            for split in {r['split'] for r in rows}:
                s={r['connections'] for r in rows if r['split']==split and r['category']=='slow'}
                a={r['connections'] for r in rows if r['split']==split and r['mode']=='attack'}
                self.assertEqual(s,a);self.assertEqual(s,set(COUNTS))

    def test_no_workload_expansion_and_complete_horizons(self):
        for purpose in ('pilot','prospective'):
            for r in manifest(purpose)['trials']:
                self.assertLess(r['onsetSeconds']+60,120)
                self.assertLessEqual(r['connections'] or 0,10)
                self.assertLessEqual(r['holdSeconds'] or 0,15)
                self.assertEqual(r['headerIntervalSeconds'],2)

    def test_manifest_mutations_and_full_execution_rejected(self):
        for key,value in [('connections',11),('holdSeconds',30),('split','test')]:
            d=manifest('pilot');d['trials'][1][key]=value
            with self.assertRaises(ValueError):validate_manifest(d)
        d=manifest('prospective')
        with self.assertRaisesRegex(ValueError,'locked'):authorize_trial(d,d['trials'][0]['trialId'],execute=True)

    def test_pilot_execution_requires_matching_identity(self):
        d=manifest('pilot')
        self.assertEqual(authorize_trial(d,d['trials'][0]['trialId'],execute=True),d['trials'][0])
        with self.assertRaises(ValueError):authorize_trial(d,'prospective-v1-normal-01',execute=True)
        self.assertEqual(d,manifest('pilot'))

    def test_shared_values_prevent_perfect_lookup(self):
        rows=[]
        for label in (0,1):
            for count in (2,6,10):rows.append(dict(label=label,**{f:count for f in FEATURES}))
        result=separation(rows)
        for f in FEATURES:
            self.assertTrue(result[f]['rangeOverlap'])
            self.assertFalse(result[f]['descriptiveLookupPerfect'])
            self.assertEqual(result[f]['bestSingleThresholdErrors'],3)

    def test_single_threshold_diagnostic_and_empty_data(self):
        rows=[dict(label=i,**{f:i for f in FEATURES}) for i in (0,1)]
        self.assertEqual(separation(rows)[FEATURES[0]]['bestSingleThresholdErrors'],0)
        self.assertFalse(separation([])[FEATURES[0]]['descriptiveLookupPerfect'])

    def test_service_metrics_keep_failures_and_phase_crossings(self):
        rows=[dict(startMonotonicNs=1,endMonotonicNs=5,outcome='ok',httpStatus=200),
              dict(startMonotonicNs=6,endMonotonicNs=15,outcome='timeout',httpStatus=None)]
        result=phase_requests(rows,0,10)
        self.assertEqual(result['successRate'],.5);self.assertEqual(result['timeoutRate'],.5)
        self.assertEqual(result['crossesPhaseEnd'],1)

    def test_scheduling_skips_are_accounted_without_being_delivery_loss(self):
        from collections import Counter
        observations=[dict(streamId='service_A',sequenceId=i) for i in range(3)]
        delivery=[dict(streamId='service_A',sequenceId=i,status=s) for i,s in
                  ((0,'queued'),(0,'accepted'),(1,'scheduling_superseded'),(2,'unscheduled_at_horizon'))]
        validate_delivery_accounting(observations,delivery,dict(Counter(r['status'] for r in delivery)))
        for bad in (delivery[:-1],delivery+[delivery[1]],delivery+[dict(streamId='service_A',sequenceId=1,status='write_unconfirmed')]):
            with self.assertRaises(ValueError):
                validate_delivery_accounting(observations,bad,dict(Counter(r['status'] for r in bad)))
