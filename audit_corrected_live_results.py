"""Independent read-only replay of the four corrected live verification records."""
import json,os,time
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent/'corrected-live-verification-v1'
os.environ['EECE499_CORRECTED_SELECTION']=str(ROOT.parent/'corrected-frozen-detector-v1/selection.json')
from live_rf_w6 import load_model,MODEL_SHA,contract,require
from evaluate_live_w6 import evaluate as evaluate_run
from freeze_primary_detector import write_once
import pandas as pd

def load(p):return json.loads(p.read_text())
def records(p):
    data=p.read_bytes();require(not data or data.endswith(b'\n'),'Truncated JSONL')
    return [json.loads(x) for x in data.splitlines() if x.strip()]

def audit():
    require(load(BASE/'all-four-completed.json')['status']=='PASS','All four must finish before independent audit')
    model=load_model();results=[]
    for case in ('normal','slow','attack','impaired'):
        p=BASE/case;run=p/'run';r=load(run/'integration-results.json');done=load(p/'verification-result.json')
        require(done['status']=='PASS' and r['integrationPassed'] and r['detectorInitialized'] and
            r['modelExecuted'] and r['modelDecisionCount']>0 and not r['invalidTrialReasons'],'Live validity failure')
        collector=records(run/'collector.jsonl');delivery=records(run/'delivery.jsonl');reads=records(run/'twin-reads.jsonl')
        streams={x['streamId'] for x in collector if x['kind']=='observation'}
        require(streams=={'iot1','iot2','iot3','iot4','gw','service_A'},'Missing architectural streams')
        sourceCounts={}
        for stream in sorted(streams):
            rows=[x for x in collector if x['kind']=='observation' and x['streamId']==stream]
            require([x['sequenceId'] for x in rows]==list(range(len(rows))),'Sequence gap')
            require(all(x['runId']==r['runId'] for x in rows),'Cross-run source')
            require(any(x['streamId']==stream and x['status']=='accepted' for x in delivery),'Stream never synchronized')
            sourceCounts[stream]=len(rows)
        decisions=[x for x in reads if x.get('kind')=='twin_model_decision']
        require(len(decisions)==r['modelDecisionCount'],'Decision count mismatch')
        X=pd.DataFrame([{f:x['values'][f] for f in contract()['featureNames']} for x in decisions],columns=contract()['featureNames'])
        predicted=model.predict(X);prob=model.predict_proba(X)[:,1]
        require(all(int(p)==x['prediction'] and abs(float(q)-x['attackScore'])<=1e-12 for x,p,q in zip(decisions,predicted,prob)),
            'Independent prediction replay mismatch')
        evaluated=evaluate_run(run,model=model)
        require(evaluated['modelSha256']==MODEL_SHA and evaluated['decisions']==len(decisions),'Independent evaluation mismatch')
        require(not r['collectionErrors'] and not r['workerErrors'],'Unexpected integration error')
        results.append(dict(case=case,status='PASS',integrationPassed=True,detectorInitialized=True,modelExecuted=True,
            invalidTrialReasons=[],sourceCounts=sourceCounts,loggedDecisionCount=len(decisions),
            independentPredictionReplay='PASS',evaluation=evaluated,wallClockSeconds=done['wallClockSeconds'],
            measuredSeconds=done['measurementSeconds'],overheadSeconds=done['orchestrationAndCleanupOverheadSeconds'],
            cleanupBridgesAbsent=done['cleanupBridgesAbsent'],resourceAfter=done['resourceAfter'],
            evidencePath=str(p),deliveryStatuses=dict(Counter(x['status'] for x in delivery))))
    report=dict(status='PASS',cases=results,modelSha256=MODEL_SHA,selectionSha256=contract()['selectionSha256'],
        meanWallClockSeconds=sum(x['wallClockSeconds'] for x in results)/4,
        meanOverheadSeconds=sum(x['overheadSeconds'] for x in results)/4,
        totalWallClockSeconds=sum(x['wallClockSeconds'] for x in results),
        limitation='Four controlled integration cases, not the main campaign or a statistical detector benchmark',
        impairments='Configured holding delay and loss in telemetry delivery only; topology and workload generation unchanged',
        repeatedInference='Unchanged: repeated snapshots remain eligible for inference; counts are not independent experimental repetitions')
    write_once(ROOT.parent/'corrected-detector-analysis-v1/live-audit.json',report);print(json.dumps(report,indent=2))

if __name__=='__main__':audit()
