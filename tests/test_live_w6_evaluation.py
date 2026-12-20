import copy
import json
from pathlib import Path
import tempfile
import unittest
from evaluate_live_w6 import evaluate
from live_rf_w6 import ServiceAggregator,contract,MODEL_SHA
from test_prospective_reconstruction import fixture


def trial(root,unavailable=False):
    obs,_,_,_=fixture();run='fixture-run';a=ServiceAggregator(run);groups=[]
    for r in obs:
        g=a.offer(r)
        if g:
            g['aggregateCompletedMonotonicNs']=g['featureReadyMonotonicNs']+1;groups.append(g)
    def write(name,value):(root/name).write_text(json.dumps(value))
    def lines(name,rows):(root/name).write_text(''.join(json.dumps(r)+'\n' for r in rows))
    write('integration-manifest.json',dict(runId=run,primaryDetectorContract=contract(),randomForestEnabled=True,config={}))
    write('dataset-trial.json',dict(trialId=run,mode='normal'))
    write('integration-results.json',dict(runId=run,integrationPassed=True,invalidTrialReasons=[],collectionErrors=0,workerErrors=[],
        detectorInitialized=True,modelExecuted=not unavailable,modelDecisionCount=0 if unavailable else len(groups),
        noInferenceDueToConfiguredUnavailability=unavailable,measurementStartMonotonicNs=0,measurementEndMonotonicNs=27*10**9,elapsedMonotonicNs=28*10**9))
    lines('collector.jsonl',[dict(r,kind='observation') for r in obs])
    lines('service-aggregates.jsonl',[dict(g,kind='completed_aggregate') for g in groups]+[a.tail()])
    delivery=[];reads=[]
    for g in groups:
        b=g['observationEndMonotonicNs'];common=dict(runId=run,streamId='service_A',sequenceId=g['sequenceId'],aggregateId=g['aggregateId'],sourceSequenceIds=g['sourceSequenceIds'])
        if unavailable:delivery.append(dict(common,status='configured_drop'));continue
        delivery.extend([dict(common,status='queued'),dict(common,status='accepted',selectedMonotonicNs=b+3,releasedMonotonicNs=b+4,
            ingestionSentMonotonicNs=b+5,acknowledgedMonotonicNs=b+6,confirmedMonotonicNs=b+7,jsonPayloadBytes=100)])
        reads.append(dict(g,kind='twin_model_decision',prediction=0,modelSha256=MODEL_SHA,
            readStartMonotonicNs=b+8,readEndMonotonicNs=b+9,decisionStartMonotonicNs=b+10,decisionEndMonotonicNs=b+11,
            observationAgeNs=9,decisionObservationAgeNs=11,inferenceDurationNs=1))
    if unavailable:reads=[dict(kind='twin_read_not_model_decision',runId=run,streamId='service_A',initialized=False,detectorStatus='uninitialized',readStartMonotonicNs=10**9)]
    lines('delivery.jsonl',delivery);lines('twin-reads.jsonl',reads)
    return reads,lines


class LiveEvaluationTests(unittest.TestCase):
    def test_decisions_resolve_to_aggregates_and_boundaries_enforced(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);reads,lines=trial(root);r=evaluate(root)
            self.assertEqual(r['decisions'],4);self.assertEqual(r['acceptedPerCompletedAggregate'],1)
            for field,value in [('sourceSequenceIds',[6,7,8,9,10,11]),('decisionEndMonotonicNs',28*10**9),('modelSha256','wrong')]:
                bad=copy.deepcopy(reads);bad[0][field]=value;lines('twin-reads.jsonl',bad)
                with self.assertRaises(ValueError):evaluate(root)

    def test_intended_total_telemetry_loss_is_valid_unavailable_not_technical_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);trial(root,True);r=evaluate(root)
            self.assertEqual(r['availability'],0);self.assertEqual(r['decisions'],0)
            self.assertEqual(r['realizedConfiguredLoss'],1)
            self.assertIsNone(r['currentState']['recall'])


if __name__=='__main__':unittest.main()
