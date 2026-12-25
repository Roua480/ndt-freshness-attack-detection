"""Opt-in evidence check. No fallback trial or generated data is permitted."""
import json
import os
from pathlib import Path
import unittest

import dashboard_data as dashboard

RUN = os.environ.get('EECE499_VALIDATION_RUN')
EXPECTED = os.environ.get('EECE499_EVALUATION_OUTPUT')


@unittest.skipUnless(RUN and EXPECTED, 'live-verification01 VM files not provided; set both validation paths')
class LiveVerificationEvidenceTests(unittest.TestCase):
    def test_live_verification_matches_saved_evaluator_output(self):
        root = Path(RUN)
        d = dashboard.load_run(root)
        self.assertFalse(d['warnings'])
        actual, reason = dashboard.final_evaluation(root, dashboard.signature(root))
        self.assertIsNone(reason)
        expected = json.loads(Path(EXPECTED).read_text())
        if isinstance(expected, dict): expected = [expected]
        matches = [r for r in expected if r['runId'] == actual['runId']]
        self.assertEqual(len(matches), 1)
        reference = matches[0]
        for key in ('currentState','sourceWindow','attackEvent','serviceReadAttempts','decisions',
                    'unavailableReadOutcomes','availability','meanAgeSeconds','maxAgeSeconds','p95AgeSeconds',
                    'acceptedServicePayloadBytes','acceptedAllStreamPayloadBytes'):
            self.assertEqual(actual[key], reference[key], key)
        preview = dashboard.preview_freshness(d)
        for key in preview:
            self.assertAlmostEqual(preview[key], actual[key], msg=key)
        self.assertEqual(dashboard.sync_summary(d)['acceptedPayloadBytes'],actual['acceptedAllStreamPayloadBytes'])
        self.assertEqual(dashboard.sync_summary(d,'service_A')['acceptedPayloadBytes'],actual['acceptedServicePayloadBytes'])
        self.assertEqual(len(dashboard.decisions(d)),actual['decisions'])


if __name__ == '__main__': unittest.main()
