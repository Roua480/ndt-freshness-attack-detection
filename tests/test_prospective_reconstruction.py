"""Synthetic unit fixtures only; never read held-out raw data or load a classifier."""
import copy
from pathlib import Path
import unittest
from reconstruct_prospective_windows import (FEATURES,WINDOWS,aggregate,load_source,validate_source)


def fixture():
    obs=[];previous_end=300_000_000;accepted=completed=0;status=200_000_000
    for i in range(26):
        end=(i+1)*10**9
        current_accepted=accepted+i+1;current_completed=completed+2
        obs.append(dict(runId='fixture-run',streamId='service_A',sequenceId=i,initialized=True,
            observationStartMonotonicNs=previous_end,observationEndMonotonicNs=end,
            windowDurationNs=end-previous_end,counterReadStartMonotonicNs=end-1000,
            counterReadEndMonotonicNs=end,featureReadyMonotonicNs=end+1,
            sourceStatusStartMonotonicNs=status,sourceStatusEndMonotonicNs=end-100,
            cumulativeCountersStart=dict(accepted_connections_total=accepted,completed_requests_total=completed),
            cumulativeCountersEnd=dict(accepted_connections_total=current_accepted,completed_requests_total=current_completed),
            values=dict(zip(FEATURES,[i,i,i/10,i+1,2]))))
        accepted,completed,previous_end,status=current_accepted,current_completed,end,end-100
    spec=dict(trialId='fixture',split='train',category='low',mode='attack')
    context=dict(attemptId='a01',runId='fixture-run',provenance=dict(bootId='fixture-boot'))
    baseline=dict(runId='fixture-run',streamId='service_A',readEndMonotonicNs=300_000_000,
                  counters=dict(accepted_connections_total=0,completed_requests_total=0,statusMonotonicNs=200_000_000))
    return obs,spec,context,baseline


class ReconstructionTests(unittest.TestCase):
    def test_endpoint_gauges_cumulative_deltas_and_actual_duration(self):
        obs,spec,context,baseline=fixture()
        validate_source(obs,baseline,'fixture-run',0,27*10**9)
        rows,audit=aggregate(obs,spec,None,context,6,'fixture-sha')
        row=rows[0]
        self.assertEqual([row[k] for k in FEATURES],[5,5,.5,21,12])
        self.assertEqual(row['actual_window_duration_ns'],5_700_000_000)
        self.assertEqual(row['source_sequence_ids'],list(range(6)))
        self.assertEqual(audit['tail_sequence_ids'],[24,25])
        self.assertEqual(audit['tail_duration_ns'],2*10**9)

    def test_all_candidates_nonoverlap_and_no_padding(self):
        obs,spec,context,_=fixture()
        for width in WINDOWS:
            rows,audit=aggregate(obs,spec,None,context,width,'sha')
            self.assertEqual(len(rows),26//width)
            self.assertEqual(audit['incomplete_tail_observations'],26%width)
            ids=[i for r in rows for i in r['source_sequence_ids']]
            self.assertEqual(ids,list(range((26//width)*width)))

    def test_labels_independent_closure_exclusion_and_benign_slow(self):
        obs,spec,context,_=fixture()
        truth=dict(actualStartMonotonicNs=2_500_000_000,actualEndMonotonicNs=8_500_000_000)
        rows,_=aggregate(obs,spec,truth,context,3,'sha')
        self.assertEqual([r['label'] for r in rows[:3]],[1,1,1])
        self.assertEqual([r['classification_eligible'] for r in rows[:3]],[True,True,False])
        slow=dict(spec,mode='legitimate-slow',category='slow')
        benign,_=aggregate(obs,slow,truth,context,3,'sha')
        self.assertTrue(all(r['label']==0 and r['classification_eligible'] for r in benign))

    def test_label_changes_do_not_change_features(self):
        obs,spec,context,_=fixture()
        truth=dict(actualStartMonotonicNs=2_500_000_000,actualEndMonotonicNs=8_500_000_000)
        a,_=aggregate(obs,spec,truth,context,6,'sha');b,_=aggregate(obs,spec,None,context,6,'sha')
        self.assertEqual([[r[k] for k in FEATURES] for r in a],[[r[k] for k in FEATURES] for r in b])

    def test_future_observation_cannot_change_earlier_window(self):
        obs,spec,context,_=fixture();a,_=aggregate(obs,spec,None,context,3,'sha')
        obs[3]['values']['active_http_connections']=9999
        b,_=aggregate(obs,spec,None,context,3,'sha')
        self.assertEqual(a[0],b[0])

    def test_test_split_rejected_before_any_raw_file_access(self):
        with self.assertRaisesRegex(ValueError,'Held-out'):
            load_source(Path('/must-not-be-accessed'),{'split':'test'},None,{},set())
        obs,spec,context,_=fixture();spec['split']='test'
        with self.assertRaisesRegex(ValueError,'Held-out'):aggregate(obs,spec,None,context,1,'sha')

    def test_gap_duplicate_wrong_trial_and_bad_clock_rejected(self):
        obs,spec,context,baseline=fixture()
        variants=[obs[1:],obs[:3]+obs[4:],obs[:3]+[obs[2]]+obs[3:]]
        bad=copy.deepcopy(obs);bad[3]['runId']='another';variants.append(bad)
        bad=copy.deepcopy(obs);bad[3]['observationStartMonotonicNs']+=1;variants.append(bad)
        for rows in variants:
            with self.assertRaises(ValueError):validate_source(rows,baseline,'fixture-run',0,27*10**9)

    def test_counter_reset_fractional_delta_nonfinite_rejected(self):
        obs,spec,context,baseline=fixture()
        for value in (-1,.5,float('nan'),float('inf')):
            bad=copy.deepcopy(obs);bad[0]['values']['accepted_connections_per_window']=value
            with self.assertRaises(ValueError):validate_source(bad,baseline,'fixture-run',0,27*10**9)


if __name__=='__main__':unittest.main()
