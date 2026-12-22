"""Non-experiment tests for final analysis denominator and rounding policies."""
import unittest
from analyze_final import score,stats,summarize

class AnalysisTests(unittest.TestCase):
    def test_confusion_formulas(self):
        s=score(dict(TP=2,TN=6,FP=1,FN=1))
        self.assertAlmostEqual(s['precision'],2/3);self.assertAlmostEqual(s['recall'],2/3)
        self.assertAlmostEqual(s['F1'],2/3);self.assertAlmostEqual(s['FPR'],1/7)
    def test_undefined_ratios_not_zero(self):
        s=score(dict(TP=0,TN=0,FP=0,FN=0))
        self.assertIsNone(s['precision']);self.assertIsNone(s['recall']);self.assertIsNone(s['F1']);self.assertIsNone(s['FPR'])
    def test_nearest_rank_p95_and_missing_delay(self):
        self.assertEqual(stats(list(range(1,21)))['p95'],19)
        self.assertEqual(stats([None,3])['median'],3)
        self.assertEqual(stats([None])['n'],0)
    def test_missed_event_remains_denominator_not_zero_delay(self):
        b=dict(mode='attack',event_outcome='missed',live_latency_s=None,TP=0,TN=1,FP=0,FN=1,
            source_TP=0,source_TN=1,source_FP=0,source_FN=1,age_mean_s=1,age_p95_s=1,
            decision_availability=1,valid_twin_availability=1,configured_drops=0,selected=1,accepted=1,
            selection_release_mean_s=0,publication_interval_mean_s=1,precision=None,recall=0,F1=0,FPR=0)
        hit=dict(b,event_outcome='active',live_latency_s=3,TP=1,FN=0)
        s=summarize([b,hit]);self.assertEqual(s['event_recall'],.5)
        self.assertEqual(s['delay_seconds']['n'],1);self.assertEqual(s['delay_seconds']['median'],3)
        self.assertEqual(s['missed'],1)

if __name__=='__main__':unittest.main()
