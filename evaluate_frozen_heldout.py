#!/usr/bin/env python3
"""One fixed RF, one fixed W=6, authorized held-out trials; no fitting or selection."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from freeze_primary_detector import verify_selection,check_model,write_once
from reconstruct_prospective_windows import (FEATURES,COLLECTION_REVISION,MANIFEST_SHA,load,sha,require,digest,
                                            load_source,aggregate)
from compare_prospective_rf_windows import metrics,event_analysis,write_csv
from lr_operational_policy import augment_policy_a,operational_events


class HeldoutGuard:
    def __init__(self,raw,selection,seal,output,log):
        self.raw=raw.resolve();self.protected=[self.raw,*[Path(x) for x in selection['frozen_snapshots']]]
        self.selection_paths={output/'selection.json',output/'selection-seal.json'}
        self.allowed=set();self.seal=seal;self.log=log;self.accesses=[];self.denied=[]

    def check(self,path,writing=False):
        if not isinstance(path,(str,bytes,os.PathLike)):return
        p=Path(os.fsdecode(path)).resolve()
        if writing and (p in self.selection_paths or any(p.is_relative_to(root) for root in self.protected)):
            self.denied.append(str(p));raise PermissionError('Frozen input/selection write prohibited')
        if p.is_relative_to(self.raw):
            metadata=p==self.raw/'plan.json' or (p.parent==self.raw/'ledger' and p.suffix=='.json')
            if not metadata and p not in self.allowed:
                self.denied.append(str(p));raise PermissionError('Only accepted held-out files may be read')
            if not metadata:
                now=time.time_ns()
                require(now>self.seal['verified_before_test_unix_ns'],'Selection must predate held-out access')
                row=dict(path=str(p),requested_unix_ns=now,selection_sha256=self.seal['selection_sha256'])
                self.log.write(json.dumps(row)+'\n');self.log.flush();os.fsync(self.log.fileno());self.accesses.append(row)

    def hook(self,event,args):
        if event=='open':
            mode=args[1];flags=args[2]
            write=(isinstance(mode,str) and any(x in mode for x in 'wax+')) or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
            self.check(args[0],write)
        elif event in ('os.remove','os.rmdir','os.chmod','os.mkdir'):
            self.check(args[0],True)
        elif event in ('os.rename','os.link','os.symlink'):
            self.check(args[0],True);self.check(args[1],True)


def frozen_unchanged(selection):
    for root,hashes in selection['frozen_snapshots'].items():
        root=Path(root)
        actual={p.relative_to(root).as_posix():sha(p) for p in root.rglob('*') if p.is_file()}
        require(actual==hashes,'Frozen artifact directory changed: '+str(root))
    require(sha(Path(selection['model_path']))==selection['model_sha256'],'Selected model changed')


def accepted_test_specs(raw,guard,hashes):
    plan=load(raw/'plan.json');hashes['plan.json']=sha(raw/'plan.json')
    require(plan['sourceRevision']==COLLECTION_REVISION and plan['manifestSha256']==MANIFEST_SHA,'Frozen plan changed')
    require(digest(plan['manifest'])==digest(json.loads(__import__('subprocess').check_output(
        ['git','-C',str(Path(__file__).parent),'show',COLLECTION_REVISION+':manifests/prospective-v1.json']))),'Manifest source mismatch')
    all_specs=plan['manifest']['trials'];require(len({s['trialId'] for s in all_specs})==60,'Manifest trial count mismatch')
    specs=[s for s in all_specs if s['split']=='test'];ids={s['trialId'] for s in specs}
    require(len(specs)==15 and Counter(s['category'] for s in specs)=={c:3 for c in ('normal','slow','low','medium','high')},'Held-out split/category mismatch')
    require(not ids&{s['trialId'] for s in all_specs if s['split']!='test'},'Split leakage')
    accepted={};previous=None
    for i,path in enumerate(sorted((raw/'ledger').glob('*.json')),1):
        require(path.name==f'{i:06}.json','Ledger gap');env=load(path);e=env['event']
        hashes[path.relative_to(raw).as_posix()]=sha(path)
        require(e['previousSha256']==previous and digest(e)==env['sha256'],'Ledger integrity failed');previous=env['sha256']
        if e['kind']=='attempt_finished' and e['valid'] and e['trialId'] in ids:
            require(e['trialId'] not in accepted,'Duplicate accepted held-out attempt');accepted[e['trialId']]=e
    require(set(accepted)==ids,'Missing accepted test trial')
    for spec in specs:
        trial=raw/'prospective'/spec['trialId']/accepted[spec['trialId']]['attemptId']
        names=['attempt.json','run/integration-results.json','run/collector.jsonl','run/labeled-service-A.csv']
        if spec['mode']!='normal':names.append('run/probe-ground-truth.json')
        guard.allowed.update((trial/n).resolve() for n in names)
    return specs,accepted


def matrix(rows):
    return pd.DataFrame([[float(r[k]) for k in FEATURES] for r in rows],columns=FEATURES,dtype=np.float64)


def forbid_fit(*args,**kwargs):raise RuntimeError('Fitting is forbidden during independent held-out evaluation')


def evaluate(output):
    output=output.resolve();selection,seal=verify_selection(output)
    frozen_unchanged(selection)  # no raw reads before verifying the persisted selection
    destination=output/'evaluation';destination.mkdir(exist_ok=False)
    raw=output.parent/'prospective-v1-raw';raw_hashes={};accesses=set()
    log=(destination/'heldout-access.jsonl').open('x')
    guard=HeldoutGuard(raw,selection,seal,output,log);sys.addaudithook(guard.hook)
    RandomForestClassifier.fit=forbid_fit
    specs,accepted=accepted_test_specs(raw,guard,raw_hashes)
    groups=[];audits=[];events=[];sources={}
    for spec in specs:
        obs,truth,context,original,collector_sha=load_source(raw,spec,accepted[spec['trialId']],raw_hashes,accesses,allowed_splits=('test',))
        rows,audit=aggregate(obs,spec,truth,context,6,collector_sha,allowed_splits=('test',))
        require(rows and all(r['split']=='test' for r in rows),'Missing/mixed held-out groups')
        groups.extend(rows);audits.append(audit)
        result=load(raw/'prospective'/spec['trialId']/context['attemptId']/'run/integration-results.json')
        sources[spec['trialId']]=dict(observations={o['sequenceId']:o for o in obs},measurement_end_ns=result['measurementEndMonotonicNs'])
        if truth:require(result['measurementStartMonotonicNs']<=truth['actualStartMonotonicNs']<truth['actualEndMonotonicNs']<=result['measurementEndMonotonicNs'],'Incomplete workload boundaries')
        events.append(dict(trial_id=spec['trialId'],split='test',category=spec['category'],mode=spec['mode'],
            actual_attack_event=spec['mode']=='attack',ground_truth=truth,source_run_id=context['runId'],attempt_id=context['attemptId']))
    require(len({r['trial_id'] for r in groups})==15 and sum(e['actual_attack_event'] for e in events)==9,'Held-out trial/event count mismatch')
    model=check_model(Path(selection['model_path']))['model'];X=matrix(groups)
    require(np.isfinite(X.to_numpy()).all() and (X.to_numpy()>=0).all(),'Invalid features')
    predictions=model.predict(X);probabilities=model.predict_proba(X)[:,1]
    require(np.array_equal(predictions,(probabilities>0.5).astype(int)),'Unchanged RF threshold semantics mismatch')
    eligible=[r for r in groups if r['classification_eligible']]
    positions=[i for i,r in enumerate(groups) if r['classification_eligible']]
    ep=predictions[positions];scores=metrics(np.asarray([r['label'] for r in eligible]),ep)
    categories={c:metrics(np.asarray([r['label'] for r in eligible if r['category']==c]),
        np.asarray([int(p) for r,p in zip(eligible,ep) if r['category']==c])) for c in ('normal','slow','low','medium','high')}
    ae,am=event_analysis(events,eligible,ep,split='test');ae,am=augment_policy_a(ae,am)
    be,bm=operational_events(events,groups,predictions,sources,split='test')
    rows=[dict(r,prediction=int(p),attack_probability=float(q)) for r,p,q in zip(groups,predictions,probabilities)]
    with (destination/'all-windows.jsonl').open('x') as f:
        for row in rows:f.write(json.dumps(row,allow_nan=False)+'\n')
    write_csv(destination/'test-classification-eligible.csv',[r for r in rows if r['classification_eligible']])
    write_once(destination/'workload-events.json',events)
    write_once(destination/'reconstruction-audit.json',audits)
    write_once(destination/'policy-A-events.json',ae);write_once(destination/'policy-B-events.json',be)
    report=dict(schema='eece499-independent-heldout-rf-w6-v1',selection_sha256=seal['selection_sha256'],model_sha256=selection['model_sha256'],
        independent_heldout=True,no_fit=True,no_model_or_window_reselection=True,features=FEATURES,nominal_window_s=6,
        test_trials=15,category_trial_counts=dict(Counter(s['category'] for s in specs)),actual_attack_events=9,
        source_observations=sum(a['source_observations'] for a in audits),all_completed_windows=len(groups),
        classification_eligible_windows=len(eligible),closure_straddling_windows=len(groups)-len(eligible),
        incomplete_tail_observations=sum(a['incomplete_tail_observations'] for a in audits),
        sample_metrics=scores,category_metrics=categories,policy_A=am,policy_B=bm,
        timing='Offline reconstructed source feature-ready opportunity only; not live synchronization/inference latency')
    write_once(destination/'results.json',report)
    for name,h in raw_hashes.items():require(sha(raw/name)==h,'Raw input changed')
    frozen_unchanged(selection);verify_selection(output)
    require(not guard.denied,'Forbidden access attempted')
    provenance=dict(selection_sha256=seal['selection_sha256'],seal_unix_ns=seal['verified_before_test_unix_ns'],
        first_heldout_access_request_unix_ns=min(x['requested_unix_ns'] for x in guard.accesses),
        raw_sha256=raw_hashes,raw_files_opened=sorted(set(x['path'] for x in guard.accesses)),denied=guard.denied,
        test_trial_ids=sorted(s['trialId'] for s in specs),accepted_attempts={k:v['attemptId'] for k,v in accepted.items()},
        inputs_unchanged=True,model_unchanged=True,code_revision=selection['source_revisions']['selection_tool'],
        command=sys.argv,output_sha256={p.relative_to(destination).as_posix():sha(p) for p in destination.rglob('*') if p.is_file()})
    write_once(destination/'provenance.json',provenance);log.close()
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--selection-directory',type=Path,required=True)
    a=p.parse_args();evaluate(a.selection_directory)
