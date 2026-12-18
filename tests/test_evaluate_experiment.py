import unittest
import json
import tempfile
from unittest.mock import patch
from pathlib import Path
from evaluate_experiment import active, overlap, event_result, metrics, evaluate, main, NS


class EvaluationTests(unittest.TestCase):
    def test_boundaries(self):
        attack=(20*NS,26*NS)
        self.assertEqual([active(t*NS,attack) for t in (19,20,25,26)], [0,1,1,0])
        self.assertEqual(overlap(25*NS,27*NS,attack),1)
        self.assertEqual(overlap(26*NS,27*NS,attack),0)

    def test_event_outcomes(self):
        a=(20*NS,26*NS)
        self.assertEqual(event_result(a,[(23*NS,1),(27*NS,1)])['outcome'],'active')
        self.assertEqual(event_result(a,[(26*NS,1)])['outcome'],'late')
        self.assertEqual(event_result(a,[(40*NS,1)])['outcome'],'late')
        self.assertEqual(event_result(a,[(41*NS,1),(23*NS,0)])['outcome'],'missed')
        self.assertEqual(event_result(a,[])['outcome'],'missed')
        self.assertEqual(event_result(None,[])['outcome'],'not_applicable')

    def test_metrics(self):
        m=metrics([(0,0),(0,1),(1,0),(1,1)])
        self.assertEqual([m[k] for k in ('TN','FP','FN','TP')],[1,1,1,1])
        self.assertEqual(m['F1'],.5)
        self.assertIsNone(metrics([(0,0)])['recall'])

    def test_log_integration(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            def write(name,data):
                (d/name).write_text(json.dumps(data))
            def lines(name,rows):
                (d/name).write_text(''.join(json.dumps(r)+'\n' for r in rows))
            truth=dict(mode='attack',actualStartMonotonicNs=20*NS,actualEndMonotonicNs=26*NS)
            write('integration-manifest.json',dict(runId='r',config={},randomForestEnabled=True))
            write('dataset-trial.json',dict(trialId='r',mode='attack',attackGroundTruth=truth))
            write('probe-ground-truth.json',truth)
            result=dict(runId='r',integrationPassed=True,parentProcessCpuNs=NS,elapsedMonotonicNs=60*NS,
                        detectorInitialized=True,modelExecuted=True,modelDecisionCount=3,
                        measurementStartMonotonicNs=0,measurementEndMonotonicNs=60*NS)
            write('integration-results.json',result)
            s=dict(kind='observation',streamId='service_A',runId='r',sequenceId=1,observationStartMonotonicNs=22*NS,observationEndMonotonicNs=23*NS,values={'x':1})
            lines('collector.jsonl',[s])
            lines('delivery.jsonl',[dict(runId='r',streamId='service_A',sequenceId=1,status=status) for status in ('queued','accepted')])
            def decision(t):
                return dict(kind='twin_model_decision',streamId='service_A',runId='r',sequenceId=1,values={'x':1},initialized=True,detectorSource='ditto_service_A',prediction=1,readStartMonotonicNs=t*NS-2,readEndMonotonicNs=t*NS-1,decisionStartMonotonicNs=t*NS-1,decisionEndMonotonicNs=t*NS,observationAgeNs=(t-23)*NS-1,decisionObservationAgeNs=(t-23)*NS,inferenceDurationNs=1)
            missing=dict(kind='twin_read_not_model_decision',streamId='service_A',runId='r',detectorStatus='uninitialized',readStartMonotonicNs=19*NS)
            reads=[missing,decision(24),decision(27),decision(28)]
            lines('twin-reads.jsonl',reads)
            r=evaluate(d)
            self.assertEqual(r['currentState']['TP'],1)
            self.assertEqual(r['currentState']['FP'],2)
            self.assertEqual(r['sourceWindow']['TP'],3)
            self.assertEqual(r['attackEvent']['outcome'],'active')
            self.assertEqual(r['falsePositiveEpisodes']['late_attack_snapshot'],1)
            self.assertEqual(r['availability'],.75)
            for mode in ('attack', 'normal', 'legitimate-slow'):
                write('dataset-trial.json',dict(trialId='r',mode=mode,attackGroundTruth=truth))
                for bad in (dict(decision(24),decisionStartMonotonicNs=-1), decision(61)):
                    lines('twin-reads.jsonl',[missing,bad,decision(27),decision(28)])
                    with self.assertRaisesRegex(ValueError, 'outside measured trial bounds'):
                        evaluate(d)
                    output=d/'boundary.json'
                    with patch('sys.argv',['evaluate_experiment.py',str(d),'--output',str(output)]): main()
                    self.assertEqual(json.loads(output.read_text()), [])
                    self.assertIn('outside measured',json.loads(output.with_suffix('.invalid.json').read_text())[0]['invalidationReason'])
                lines('twin-reads.jsonl',[missing,decision(24),decision(27),decision(60)])
                self.assertEqual(evaluate(d)['decisions'],3)
            write('dataset-trial.json',dict(trialId='r',mode='attack',attackGroundTruth=truth))
            lines('twin-reads.jsonl',reads)
            lines('twin-reads.jsonl',[missing])
            with self.assertRaisesRegex(ValueError, 'count mismatch'):
                evaluate(d)
            lines('twin-reads.jsonl',reads)
            for changes, reason in [
                ({'measurementEndMonotonicNs':40*NS-1}, 'Incomplete attack'),
                ({'measurementStartMonotonicNs':20*NS+1}, 'Incomplete attack'),
                ({'measurementEndMonotonicNs':None}, 'bounds unavailable'),
                ({'modelExecuted':False,'modelDecisionCount':0}, 'no inference'),
                ({'detectorInitialized':False}, 'initialization unverified'),
                ({'invalidTrialReasons':['Detector response timeout']}, 'timeout'),
            ]:
                write('integration-results.json',dict(result,**changes))
                with self.assertRaisesRegex(ValueError, reason): evaluate(d)
            output=d/'final.json'
            with patch('sys.argv', ['evaluate_experiment.py',str(d),'--output',str(output)]):
                main()
            self.assertEqual(json.loads(output.read_text()), [])
            self.assertIn('timeout', json.loads(output.with_suffix('.invalid.json').read_text())[0]['invalidationReason'])
            write('integration-results.json',dict(result,measurementEndMonotonicNs=40*NS))
            self.assertEqual(evaluate(d)['attackEvent']['outcome'],'active')
            write('integration-results.json',result)
            write('integration-manifest.json',dict(runId='r',config={},randomForestEnabled=False))
            with self.assertRaisesRegex(ValueError, 'intentionally disabled'): evaluate(d)
            write('integration-manifest.json',dict(runId='r',config={},randomForestEnabled=True))
            for field,val in [('runId','wrong'),('decisionObservationAgeNs',-1)]:
                broken=[missing,dict(reads[1],**{field:val})]
                lines('twin-reads.jsonl',broken)
                with self.assertRaises(ValueError): evaluate(d)

if __name__=='__main__': unittest.main()


