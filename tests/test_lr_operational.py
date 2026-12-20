"""Synthetic train-only/policy tests, never live workloads or held-out data."""
import copy
import csv
import tempfile
from pathlib import Path
import unittest
import numpy as np
import pandas as pd
from compare_prospective_lr_rf import FEATURES,ComparisonGuard,LR_PARAMS,pipeline,write_comparative_summary
from lr_operational_policy import POLICY,operational_events

NS=10**9


def fixture():
    events=[];sources={};rows=[];predictions=[]
    for i in range(9):
        identity=f'fixture-{i}'
        events.append(dict(trial_id=identity,category='low',split='validation',actual_attack_event=True,
            ground_truth=dict(actualStartMonotonicNs=10*NS,actualEndMonotonicNs=20*NS)))
        sources[identity]=dict(measurement_end_ns=100*NS,observations={
            0:dict(observationStartMonotonicNs=0,observationEndMonotonicNs=5*NS,sourceStatusEndMonotonicNs=4*NS,
                   values={'incomplete_http_requests':0}),
            1:dict(observationStartMonotonicNs=5*NS,observationEndMonotonicNs=15*NS,sourceStatusEndMonotonicNs=12*NS,
                   values={'incomplete_http_requests':2}),
            2:dict(observationStartMonotonicNs=15*NS,observationEndMonotonicNs=25*NS,sourceStatusEndMonotonicNs=18*NS,
                   values={'incomplete_http_requests':2})})
        rows.append(dict(trial_id=identity,sample_id=identity+'-benign',source_sequence_ids=[0],
                         window_start_ns=0,window_end_ns=5*NS,feature_available_ns=5*NS,classification_eligible=True))
        predictions.append(0)
    return events,sources,rows,predictions


def add(rows,predictions,left=15,right=25,ready=25,positive=1,seq=2):
    rows.append(dict(trial_id='fixture-0',sample_id='witness',source_sequence_ids=[seq],window_start_ns=left*NS,
                     window_end_ns=right*NS,feature_available_ns=int(ready*NS),classification_eligible=False))
    predictions.append(positive)


class OperationalTests(unittest.TestCase):
    def test_closure_window_late_detection_and_all_nine_denominator(self):
        events,sources,rows,pred=fixture();add(rows,pred)
        evidence,summary=operational_events(events,rows,pred,sources)
        self.assertEqual((summary['active_events'],summary['late_events'],summary['missed_events']),(0,1,8))
        self.assertEqual(summary['end_to_end_offline_event_recall'],1/9)
        self.assertEqual(evidence[0]['feature_available_delay_seconds'],15)
        self.assertFalse(evidence[0]['first_positive_classification_eligible'])
        self.assertEqual(evidence[0]['first_positive_witness_sequences'],[2])
        self.assertIsNone(evidence[1]['feature_available_delay_seconds'])

    def test_active_then_late_positive_counts_one_event(self):
        events,sources,rows,pred=fixture();add(rows,pred,left=5,right=15,ready=15,seq=1);add(rows,pred)
        evidence,summary=operational_events(events,rows,pred,sources)
        self.assertEqual((summary['active_events'],summary['late_events'],summary['detected_events']),(1,0,1))
        self.assertEqual(evidence[0]['feature_available_delay_seconds'],5)

    def test_unrelated_after_attack_false_positive_not_attributed(self):
        events,sources,rows,pred=fixture();add(rows,pred,left=21,right=25,ready=25)
        evidence,summary=operational_events(events,rows,pred,sources)
        self.assertEqual(summary['detected_events'],0)
        self.assertEqual(evidence[0]['unrelated_positive_groups_not_attributed'],1)

    def test_overlapping_but_unwitnessed_positive_not_attributed(self):
        events,sources,rows,pred=fixture();sources['fixture-0']['observations'][2]['values']['incomplete_http_requests']=0
        add(rows,pred);evidence,summary=operational_events(events,rows,pred,sources)
        self.assertEqual(summary['detected_events'],0)
        self.assertEqual(evidence[0]['overlapping_unwitnessed_positive_groups_not_attributed'],1)

    def test_closure_and_horizon_boundaries(self):
        for ready,expected in [(20,'late'),(70,'late'),(70.000000001,'missed')]:
            events,sources,rows,pred=fixture()
            sources['fixture-0']['observations'][2]['observationEndMonotonicNs']=19*NS
            add(rows,pred,left=15,right=19,ready=ready)
            evidence,_=operational_events(events,rows,pred,sources)
            self.assertEqual(evidence[0]['outcome'],expected)

    def test_incomplete_completed_horizon_reported_not_removed(self):
        events,sources,rows,pred=fixture();add(rows,pred)
        evidence,summary=operational_events(events,rows,pred,sources)
        self.assertFalse(evidence[0]['completed_window_horizon_complete'])
        self.assertEqual(summary['total_attack_events'],9)
        self.assertEqual(POLICY['horizon_seconds'],60)

    def test_future_source_witness_not_attributed(self):
        events,sources,rows,pred=fixture()
        sources['fixture-0']['observations'][1]['sourceStatusEndMonotonicNs']=18*NS
        add(rows,pred,left=5,right=15,ready=15,seq=1)
        evidence,summary=operational_events(events,rows,pred,sources)
        self.assertFalse(evidence[0]['detected'])


class PipelineTests(unittest.TestCase):
    def test_mixed_policy_csv_preserves_additional_horizon_fields(self):
        rows=[dict(policy='A',detected=9),dict(policy='B',detected=9,incomplete_source_horizons=0)]
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'summary.csv'
            write_comparative_summary(path,rows)
            with path.open() as stream:
                actual=list(csv.DictReader(stream))
        self.assertEqual(actual[0]['incomplete_source_horizons'],'')
        self.assertEqual(actual[1]['incomplete_source_horizons'],'0')

    def test_scaler_fit_only_train_and_frozen_l2_order(self):
        X=pd.DataFrame(np.arange(50).reshape(10,5),columns=FEATURES,dtype=float);y=np.array([0,1]*5)
        model=pipeline(1.0);model.fit(X,y)
        before=model.named_steps['scaler'].mean_.copy()
        model.predict(X+10000)
        np.testing.assert_array_equal(before,model.named_steps['scaler'].mean_)
        np.testing.assert_allclose(before,X.to_numpy().mean(axis=0))
        self.assertEqual(list(model.feature_names_in_),FEATURES)
        self.assertEqual(model.named_steps['logistic'].get_params()['l1_ratio'],0)
        self.assertEqual(model.named_steps['scaler'].n_samples_seen_,10)

    def test_raw_allowlist_and_frozen_writes_blocked(self):
        guard=ComparisonGuard(Path('/fixture/recon'),Path('/fixture/rf'),Path('/fixture/new'))
        allowed='/fixture/prospective-v1-raw/prospective/prospective-v1-low-07/a01/run/collector.jsonl'
        guard.allowed_raw.add(allowed);guard.check(allowed)
        with self.assertRaises(PermissionError):guard.check(allowed.replace('-07','-10'))
        with self.assertRaises(PermissionError):guard.check(allowed,'w')
        with self.assertRaises(PermissionError):guard.check('/fixture/rf/comparison.json','w')


if __name__=='__main__':unittest.main()
