"""Permitted training/validation-only raw replay; no workload execution or held-out reads."""
import json,os,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent/'corrected-detector-analysis-v1';RAW=ROOT.parent/'prospective-v2-raw'
os.environ['EECE499_CORRECTED_SELECTION']=str(ROOT.parent/'corrected-frozen-detector-v1/selection.json')
from live_rf_w6 import ServiceAggregator,load_model,contract,FEATURES,require
from compare_prospective_rf_windows import sha
from freeze_primary_detector import write_once

def verify():
    started=time.monotonic();manifest=json.loads((BASE/'reconstruction/reconstruction-manifest.json').read_text())
    allowed=set(manifest['allowed_trial_ids'])
    def guard(event,args):
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0])).resolve()
            if p.is_relative_to(RAW):
                require(any(t in p.parts for t in allowed),'Only permitted train/validation trial paths')
                require(not isinstance(args[1],str) or not any(x in args[1] for x in 'wax+'),'Frozen raw writes forbidden')
    import sys;sys.addaudithook(guard)
    frozen=[json.loads(x) for x in (BASE/'reconstruction/window-1s/all-windows.jsonl').read_text().splitlines()]
    expected={(r['trial_id'],r['first_source_sequence_id']):r for r in frozen};count=0
    for name,h in manifest['input_sha256'].items():
        if not name.endswith('collector.jsonl'):continue
        p=RAW/name;require(sha(p)==h,'Raw source changed');trial=p.parts[-4]
        source=[r for r in (json.loads(x) for x in p.read_text().splitlines()) if r.get('kind')=='observation' and r['streamId']=='service_A']
        a=ServiceAggregator(source[0]['runId'])
        for s in source:
            actual=a.offer(s);want=expected[(trial,s['sequenceId'])]
            require(actual['sourceSequenceIds']==want['source_sequence_ids'],'Grouping mismatch')
            require([actual['values'][f] for f in FEATURES]==[want[f] for f in FEATURES],'Feature mismatch')
            for left,right in [('observationStartMonotonicNs','window_start_ns'),('observationEndMonotonicNs','window_end_ns'),
                ('featureReadyMonotonicNs','feature_available_ns'),('windowDurationNs','actual_window_duration_ns')]:
                require(actual[left]==want[right],'Timing mismatch')
            count+=1
    require(count==5355 and len(allowed)==45,'Incomplete replay');load_model()
    result=dict(status='PASS',sourceObservations=count,trials=45,heldoutReads=0,exactFeaturesGroupingTiming=True,
        contract=contract(),elapsedSeconds=time.monotonic()-started)
    write_once(BASE/'live-parity-a01.json',result);print(json.dumps(result,indent=2))

if __name__=='__main__':verify()
