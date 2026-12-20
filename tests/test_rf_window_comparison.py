"""Non-network comparison tests; synthetic records are never experimental results."""
import csv
from pathlib import Path
import tempfile
import unittest
import numpy as np
from compare_prospective_rf_windows import FEATURES,FileAccessGuard,event_analysis,load_split,metrics,select_candidate


class ComparisonTests(unittest.TestCase):
    def test_confusion_counts_and_undefined_category_recall(self):
        m=metrics([0,0,1,1],[0,1,0,1])
        self.assertEqual([m[k] for k in ('TN','FP','FN','TP')],[1,1,1,1])
        self.assertEqual([m[k] for k in ('precision','recall','f1','false_positive_rate','accuracy')],[.5]*5)
        m=metrics([0,0],[0,0]);self.assertFalse(m['recall_defined']);self.assertEqual(m['recall'],0)

    def test_stable_validation_f1_candidate_selection(self):
        a=dict(candidate_id=1,splits={'validation':{'f1':.8}})
        b=dict(candidate_id=2,splits={'validation':{'f1':.8}})
        self.assertEqual(select_candidate([a,b])['candidate_id'],1)
        b['splits']['validation']['f1']=.9
        self.assertEqual(select_candidate([a,b])['candidate_id'],2)

    def test_no_coverage_events_and_false_positive_not_hidden(self):
        ns=10**9
        events=[dict(trial_id=f'fixture-{i}',split='validation',category='low',actual_attack_event=True,
                     ground_truth=dict(actualStartMonotonicNs=10*ns,actualEndMonotonicNs=20*ns)) for i in range(9)]
        def row(trial,a,b,ready,label,name):
            return dict(trial_id=f'fixture-{trial}',window_start_ns=str(a*ns),window_end_ns=str(b*ns),
                        feature_available_ns=str(ready*ns),label=str(label),sample_id=name)
        rows=[row(0,1,9,9,0,'unrelated-fp'),row(1,11,12,12,1,'miss'),
              row(2,11,12,18,1,'late-ready'),row(2,12,14,15,1,'first-ready')]
        per_event,summary=event_analysis(events,rows,np.array([1,0,1,1]))
        self.assertEqual((summary['total_attack_events'],summary['covered_attack_events'],summary['detected_events']),(9,2,1))
        self.assertEqual(summary['conditional_detector_event_recall'],.5)
        self.assertEqual(summary['end_to_end_offline_event_recall'],1/9)
        self.assertEqual(per_event[0]['miss_reason'],'source_window_coverage')
        self.assertFalse(per_event[0]['detected'])
        self.assertEqual(per_event[1]['miss_reason'],'conditional_classifier_miss')
        self.assertEqual(per_event[2]['first_positive_sample_id'],'first-ready')
        self.assertEqual(per_event[2]['window_end_delay_seconds'],4)
        self.assertEqual(per_event[2]['feature_available_delay_seconds'],5)

    def test_guard_blocks_raw_test_and_input_writes(self):
        guard=FileAccessGuard(Path('/fixture/reconstruction'),Path('/fixture/results'))
        for p in ('/fixture/prospective-v1-raw/prospective/prospective-v1-low-10/a01/run/collector.jsonl',
                  '/fixture/reconstruction/window-1s/test.csv'):
            with self.assertRaises(PermissionError):guard.check(p)
        with self.assertRaises(PermissionError):guard.check('/fixture/reconstruction/window-1s/train.csv','w')
        guard.check('/fixture/reconstruction/window-1s/validation.csv','r')

    def test_matrix_excludes_label_category_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'window-1s';folder.mkdir()
            row=dict(split='train',nominal_window_s=1,classification_eligible=True,
                     sample_id='fixture',category='low',label=1,**dict(zip(FEATURES,[1,2,3,4,5])))
            with (folder/'train.csv').open('w',newline='') as h:
                w=csv.DictWriter(h,fieldnames=list(row));w.writeheader();w.writerow(row)
            _,matrix,labels=load_split(root,1,'train')
            self.assertEqual(list(matrix.columns),FEATURES)
            self.assertEqual(matrix.shape,(1,5));self.assertEqual(labels.tolist(),[1])
            with self.assertRaises(ValueError):load_split(root,1,'test')


if __name__=='__main__':unittest.main()
