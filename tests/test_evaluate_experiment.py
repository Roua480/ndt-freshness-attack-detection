import unittest
import json
import tempfile
from pathlib import Path
from evaluate_experiment import active, overlap, event_result, metrics, evaluate, NS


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
            write('integration-manifest.json',dict(runId='r',config={}))
            write('dataset-trial.json',dict(trialId='r',mode='attack',attackGroundTruth=truth))
            write('probe-ground-truth.json',truth)
            write('integration-results.json',dict(runId='r',integrationPassed=True,parentProcessCpuNs=NS,elapsedMonotonicNs=60*NS))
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
            lines('twin-reads.jsonl',[missing])
            no_decisions=evaluate(d)
            self.assertEqual(no_decisions['attackEvent']['outcome'],'missed')
            self.assertEqual(no_decisions['availability'],0)
            self.assertIsNone(no_decisions['meanAgeSeconds'])
            for field,val in [('runId','wrong'),('decisionObservationAgeNs',-1)]:
                broken=[missing,dict(reads[1],**{field:val})]
                lines('twin-reads.jsonl',broken)
                with self.assertRaises(ValueError): evaluate(d)

if __name__=='__main__': unittest.main()
