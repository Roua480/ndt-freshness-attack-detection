"""Read-only dashboard checks using real checked-in logs, never invented trial results."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import dashboard_data as dashboard
import evaluate_experiment

ROOT = Path(__file__).resolve().parents[1]
HISTORICAL = ROOT/'runs/dataset-finalval-normal-01'


class ReaderTests(unittest.TestCase):
    def test_missing_files_are_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = dashboard.load_run(tmp)
            self.assertEqual(dashboard.entities(d), [])
            self.assertIsNone(dashboard.preview_freshness(d)['availability'])
            self.assertIsNone(dashboard.sync_summary(d)['accepted'])
            self.assertIsNone(dashboard.sync_summary(d)['collected'])
            self.assertIn('Unavailable', dashboard.disposition(d))
            self.assertEqual(dashboard.discover(Path(tmp)/'missing'), [])

    def test_incomplete_json_is_not_a_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'journal.jsonl'
            p.write_text('{"unfinished":', encoding='utf-8')
            warnings = []
            self.assertEqual(dashboard.read_rows(p, warnings), [])
            self.assertTrue(warnings)
            self.assertEqual(dashboard.read_json(p, []), {})


@unittest.skipUnless(HISTORICAL.exists(), 'Real historical run is not available')
class HistoricalTests(unittest.TestCase):
    def setUp(self):
        self.d = dashboard.load_run(HISTORICAL)

    def test_totals_match_original_journals_and_no_writes(self):
        before = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HISTORICAL.iterdir() if p.is_file()}
        delivery = [json.loads(l) for l in (HISTORICAL/'delivery.jsonl').read_text().splitlines() if l.strip()]
        collected = [json.loads(l) for l in (HISTORICAL/'collector.jsonl').read_text().splitlines() if l.strip()]
        summary = dashboard.sync_summary(self.d)
        self.assertEqual(summary['accepted'], sum(r.get('status') == 'accepted' for r in delivery))
        self.assertEqual(summary['collected'], sum(r.get('kind') == 'observation' for r in collected))
        self.assertEqual(summary['acceptedPayloadBytes'], sum(r['jsonPayloadBytes'] for r in delivery if r.get('status') == 'accepted'))
        self.assertEqual(summary['acceptedPayloadBytes'], sum(dashboard.sync_summary(self.d,s)['acceptedPayloadBytes'] for s in dashboard.entities(self.d)))
        dashboard.final_evaluation(HISTORICAL, dashboard.signature(HISTORICAL))
        after = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HISTORICAL.iterdir() if p.is_file()}
        self.assertEqual(before, after)

    def test_twin_provenance_and_repeated_age(self):
        twin, _ = dashboard.twin_snapshot(self.d, 'service_A', 'Confirmed accepted publication')
        self.assertTrue(any(r['sequenceId'] == twin['sequenceId'] and r.get('status') == 'accepted'
                            for r in dashboard.matching(self.d, 'delivery', 'service_A')))
        observed, _ = dashboard.twin_snapshot(self.d, 'service_A', 'Observed twin read')
        self.assertEqual(observed['values'], dashboard.latest(dashboard.matching(self.d, 'reads','service_A'), 'readEndMonotonicNs', 'readStartMonotonicNs')['values'])
        ages = [r['decisionObservationAgeNs']/1e9 for r in dashboard.decisions(self.d)]
        fresh = dashboard.preview_freshness(self.d)
        self.assertAlmostEqual(fresh['meanAgeSeconds'], sum(ages)/len(ages))
        self.assertEqual(fresh['maxAgeSeconds'], max(ages))
        self.assertEqual(fresh['availability'], len(ages)/len(dashboard.matching(self.d,'reads','service_A')))

    def test_strict_evaluator_rejection_is_preserved(self):
        with self.assertRaises(ValueError) as raised:
            evaluate_experiment.evaluate(HISTORICAL)
        output, reason = dashboard.final_evaluation(HISTORICAL, dashboard.signature(HISTORICAL))
        self.assertIsNone(output)
        self.assertEqual(reason, str(raised.exception))

    def test_live_append_partial_tail_then_completion_is_visible(self):
        # Copy real journals and simulate a reader catching a partial append. Not experimental evidence.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            for name in dashboard.FILES:
                if (HISTORICAL/name).exists(): shutil.copyfile(HISTORICAL/name, p/name)
            (p/'integration-results.json').unlink()
            (p/'dataset-trial.json').unlink()
            baseline = dashboard.load_run(p)
            self.assertIn('Running', dashboard.disposition(baseline))
            row = (HISTORICAL/'twin-reads.jsonl').read_text().splitlines()[0]
            cut = len(row)//2
            with (p/'twin-reads.jsonl').open('a', encoding='utf-8') as f: f.write(row[:cut])
            partial = dashboard.load_run(p)
            self.assertEqual(len(partial['reads']), len(baseline['reads']))
            self.assertTrue(partial['warnings'])
            with (p/'twin-reads.jsonl').open('a', encoding='utf-8') as f: f.write(row[cut:]+'\n')
            finished = dashboard.load_run(p)
            self.assertEqual(len(finished['reads']),len(baseline['reads'])+1)
            self.assertFalse(finished['warnings'])
            self.assertIsNone(dashboard.final_evaluation(p, dashboard.signature(HISTORICAL))[0])

    def test_invalid_trial_and_safe_topology(self):
        d = dict(self.d, result=dict(self.d['result'], integrationPassed=False))
        self.assertEqual(dashboard.disposition(d), 'Invalid')
        dot = dashboard.topology_dot(self.d['manifest']['topology'])
        for node in ('iot1','iot4','atk','gw','victim','s1','s2'): self.assertIn('"'+node+'"', dot)


@unittest.skipUnless(importlib.util.find_spec('streamlit'), 'Install dashboard dependencies for UI tests')
class AppTests(unittest.TestCase):
    def test_no_runs_does_not_crash(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, EECE499_RUNS_DIR=tmp):
            app = AppTest.from_file(str(ROOT/'dashboard.py')).run(timeout=30)
            self.assertEqual(len(app.exception),0)
            self.assertIn('No experiment logs',app.info[0].value)

    @unittest.skipUnless(HISTORICAL.exists(), 'Real historical run is not available')
    def test_historical_four_tabs_live_switch_and_source_selection(self):
        from streamlit.testing.v1 import AppTest
        with patch.dict(os.environ, EECE499_RUNS_DIR=str(HISTORICAL.parent)):
            app = AppTest.from_file(str(ROOT/'dashboard.py')).run(timeout=30)
            self.assertEqual(len(app.exception),0)
            self.assertEqual(len(app.tabs),4)
            self.assertIn('Normal',app.subheader[-1].value)
            app.radio[0].set_value('Confirmed accepted publication').run(timeout=30)
            self.assertEqual(len(app.exception),0)
            app.selectbox[1].set_value('iot1').run(timeout=30)
            self.assertEqual(len(app.exception),0)
            app.toggle[0].set_value(True).run(timeout=30)
            self.assertEqual(len(app.exception),0)


if __name__ == '__main__': unittest.main()
