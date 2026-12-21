import unittest
from corrected_frozen_detector import ranked,forbid_fit,FEATURES

def window(w,events=9,slow=.1,f1=.8,delay=1):
    d=dict(policy_B=dict(detected_events=events,median_feature_available_delay_seconds=delay),
        classification_eligible_sample_metrics=dict(f1=f1),
        categories=dict(slow=dict(false_positive_rate=slow),normal=dict(false_positive_rate=0)))
    return dict(window_s=w,detectors={'RF':d,'LR':d})

class CorrectedFrozenTests(unittest.TestCase):
    def test_predeclared_priority(self):
        r=ranked(dict(windows=[window(1,events=8,slow=0,f1=1),window(6,events=9,slow=.5)]))
        self.assertEqual(r[0][1],6)
    def test_smaller_window_then_lr_tie(self):
        r=ranked(dict(windows=[window(6),window(1)]))
        self.assertEqual(r[0][1:3],(1,'LR'))
    def test_slow_specificity_before_f1(self):
        r=ranked(dict(windows=[window(1,slow=.1,f1=.7),window(6,slow=.2,f1=.9)]))
        self.assertEqual(r[0][1],1)
    def test_no_fit(self):
        with self.assertRaises(RuntimeError):forbid_fit()
    def test_five_features(self):
        self.assertEqual(FEATURES,['active_http_connections','incomplete_http_requests','max_incomplete_age_seconds',
            'accepted_connections_per_window','completed_requests_per_window'])

if __name__=='__main__':unittest.main()
