"""Deterministic actual train/validation parity only; no held-out access or fitting."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from live_rf_w6 import ServiceAggregator,FEATURES,contract,require


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def verify(inputs,output):
    inputs=inputs.resolve();raw=inputs.parent/'prospective-v1-raw'
    require(not output.exists() and not output.resolve().is_relative_to(raw) and not output.resolve().is_relative_to(inputs),'New parity output outside frozen inputs required')
    manifest=json.loads((inputs/'reconstruction-manifest.json').read_text())
    catalogue=[json.loads(x) for x in (inputs/'workload-events.jsonl').read_text().splitlines()]
    require(len(catalogue)==45 and {e['split'] for e in catalogue}=={'train','validation'},'Permitted catalogue mismatch')
    allowed={(raw/'prospective'/e['trial_id']/e['attempt_id']/'run/collector.jsonl').resolve() for e in catalogue}
    opened=set()
    def hook(event,args):
        if event!='open' or not isinstance(args[0],(str,bytes,os.PathLike)):return
        path=Path(os.fsdecode(args[0])).resolve();mode=args[1];flags=args[2]
        writing=(isinstance(mode,str) and any(k in mode for k in 'wax+')) or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        if (path.is_relative_to(raw) and (path not in allowed or writing)) or (path.is_relative_to(inputs) and writing):
            raise PermissionError('Parity forbids held-out/unapproved raw reads or frozen writes')
        if path.is_relative_to(raw):opened.add(str(path))
    sys.addaudithook(hook)
    expected=[json.loads(x) for x in (inputs/'window-6s/all-windows.jsonl').read_text().splitlines()]
    audits=[];hashes={};compared=0
    for e in catalogue:
        path=raw/'prospective'/e['trial_id']/e['attempt_id']/'run/collector.jsonl';relative=path.relative_to(raw).as_posix()
        h=sha(path);require(h==manifest['input_sha256'][relative],'Frozen collector checksum mismatch');hashes[relative]=h
        source=[r for r in (json.loads(x) for x in path.read_text().splitlines()) if r['kind']=='observation' and r['streamId']=='service_A']
        agg=ServiceAggregator(e['source_run_id']);actual=[]
        for r in source:
            a=agg.offer(r)
            if a:actual.append(a)
        frozen=[r for r in expected if r['trial_id']==e['trial_id']]
        require(len(actual)==len(frozen),'Group count mismatch')
        for live,old in zip(actual,frozen):
            require(live['sourceSequenceIds']==old['source_sequence_ids'],'Constituent grouping mismatch')
            require(all(live[k]==old[v] for k,v in dict(observationStartMonotonicNs='window_start_ns',observationEndMonotonicNs='window_end_ns',
                featureReadyMonotonicNs='feature_available_ns',windowDurationNs='actual_window_duration_ns').items()),'Actual time mismatch')
            require([live['values'][f] for f in FEATURES]==[old[f] for f in FEATURES],'Exact feature parity mismatch')
            require(live['featureNames']==FEATURES and live['sourceObservationCount']==6,'Schema/order mismatch');compared+=1
        audits.append(dict(trial_id=e['trial_id'],split=e['split'],source_observations=len(source),completed_aggregates=len(actual),tail=agg.tail()))
    require(len(opened)==45 and all(sha(raw/name)==h for name,h in hashes.items()),'Parity input changed')
    report=dict(status='PASS',trials=45,training_trials=30,validation_trials=15,heldout_files_opened=0,
        exact_aggregate_comparisons=compared,contract=contract(),input_sha256=hashes,trial_audits=audits,command=sys.argv,
        note='Exact grouping, five features in frozen order, actual bounds/durations/readiness, and discarded tails; live aggregator receives no ground truth.')
    with output.open('x') as f:json.dump(report,f,indent=2)
    print(json.dumps({k:report[k] for k in ('status','trials','training_trials','validation_trials','heldout_files_opened','exact_aggregate_comparisons')}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--inputs',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();verify(a.inputs,a.output)
