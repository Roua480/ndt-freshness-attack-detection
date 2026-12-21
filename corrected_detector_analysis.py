"""Corrected V2 train/validation reconstruction and existing RF/LR comparisons."""
import argparse,csv,hashlib,json,os,subprocess,sys,time
from pathlib import Path
from collections import Counter,defaultdict
from prospective_batch import Ledger,completed
from reconstruct_prospective_windows import (FEATURES,WINDOWS,POLICY,POLICY_SHA,validate_source,
    aggregate,reproduce_one_second)
from revised_workload_analysis import separation
from compare_prospective_rf_windows import write_json,write_csv,sha,canonical,load
from live_rf_w6 import require
from revised_workload_contract import git_as_owner

ROOT=Path(__file__).resolve().parent
RAW=ROOT.parent/'prospective-v2-raw'
OUTPUT=ROOT.parent/'corrected-detector-analysis-v1'
ML=ROOT.parent/'eece499-testbed/.venv-ml/bin/python'
SELECTION_POLICY=dict(schema='corrected-detector-selection-policy-v1',
    RF='Per window: maximum validation eligible F1; historical RF candidate order on exact tie',
    LR='Per window: maximum validation eligible F1; smaller C on exact tie',
    finalLexicographic=['maximize policy-B detected events / all nine validation attacks',
        'minimize legitimate-slow sample FPR','minimize normal sample FPR',
        'maximize eligible validation F1','minimize median feature-ready delay among detections',
        'smaller nominal window','LR on remaining exact tie'],
    threshold=.5,tieClass=0,preprocessing='RF none; LR train-only StandardScaler + pure L2',
    data='training fit only; validation selection only; no held-out observations',
    gates=['No raw/label/boundary/split mismatch','Explain suspicious perfect validation before freezing',
        'No useful event detections: stop before deployment','Held-out only after immutable selection record'],
    primary=[1,3,6,8,10],exploratory=[15,20,25],newTuning=False)


class Guard:
    def __init__(self,specs):
        self.test={r['trialId'] for r in specs if r['split']=='test'};self.reads=set();self.denied=[]
    def hook(self,event,args):
        if event!='open' or not isinstance(args[0],(str,bytes,os.PathLike)):return
        p=Path(os.fsdecode(args[0])).resolve()
        if not p.is_relative_to(RAW):return
        mode=args[1];flags=args[2]
        writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
        if writing or any(x in self.test for x in p.parts):
            self.denied.append(str(p));raise PermissionError('Frozen raw write/held-out observation access prohibited')
        self.reads.add(str(p.relative_to(RAW)))


def reconstruct_and_audit():
    require(not OUTPUT.exists(),'Fresh analysis directory required')
    plan=load(RAW/'plan.json');final=load(RAW/'final-integrity-audit.json')
    require(final['status']=='PASS' and final['validTrials']==60,'Complete independent raw audit required')
    specs=plan['manifest']['trials'];guard=Guard(specs);sys.addaudithook(guard.hook)
    allowed=[r for r in specs if r['split'] in ('train','validation')]
    require(Counter(r['split'] for r in allowed)==dict(train=30,validation=15),'Split mismatch')
    OUTPUT.mkdir();write_json(OUTPUT/'selection-policy.json',dict(SELECTION_POLICY,frozenUnixNs=time.time_ns(),
        sourceRevision=git_as_owner(ROOT,'rev-parse','HEAD')))
    (OUTPUT/'selection-policy.json').chmod(0o444)
    recon=OUTPUT/'reconstruction';recon.mkdir()
    accepted=completed(Ledger(RAW/'ledger'));data={w:[] for w in WINDOWS}
    events=[];sources={};hashes={};counts=[];epochs=[];source_hashes=[];reproduced=0
    def read(p,jsonl=False):
        content=p.read_bytes();hashes[p.relative_to(RAW).as_posix()]=hashlib.sha256(content).hexdigest()
        if jsonl:
            require(not content or content.endswith(b'\n'),'Truncated JSONL')
            return [json.loads(x) for x in content.splitlines() if x.strip()]
        return json.loads(content)
    for spec in allowed:
        require(spec['split'] in ('train','validation'),'Test rejected before path construction')
        event=accepted[spec['trialId']];path=RAW/'prospective'/spec['trialId']/event['attemptId']
        def checked(name,jsonl=False):
            p=path/name;value=read(p,jsonl)
            require(hashes[p.relative_to(RAW).as_posix()]==event['evidenceSha256'][p.relative_to(RAW).as_posix()],'Accepted evidence hash mismatch')
            return value
        context=checked('attempt.json');result=checked('run/integration-results.json')
        require(context['planned']==spec and context['provenance']['gitCommit']==plan['sourceRevision'],'Source/manifest mismatch')
        require(result['modelExecuted'] is False and result['modelDecisionCount']==0,'Collection unexpectedly ran detector')
        records=checked('run/collector.jsonl',True)
        baseline=[r for r in records if r['kind']=='initial_counter_baseline' and r['streamId']=='service_A']
        obs=[r for r in records if r['kind']=='observation' and r['streamId']=='service_A']
        require(len(baseline)==1,'Source baseline missing')
        validate_source(obs,baseline[0],context['runId'],result['measurementStartMonotonicNs'],result['measurementEndMonotonicNs'])
        truth=checked('run/probe-ground-truth.json') if spec['mode']!='normal' else None
        epochs.append((context['provenance']['bootId'],result['measurementStartMonotonicNs'],result['measurementEndMonotonicNs']))
        source_sha=hashes[(path/'run/collector.jsonl').relative_to(RAW).as_posix()];source_hashes.append(source_sha)
        events.append(dict(trial_id=spec['trialId'],split=spec['split'],category=spec['category'],mode=spec['mode'],
            actual_attack_event=spec['mode']=='attack',ground_truth=truth,source_run_id=context['runId'],attempt_id=event['attemptId']))
        sources[spec['trialId']]=dict(observations={r['sequenceId']:r for r in obs},
            measurement_start_ns=result['measurementStartMonotonicNs'],measurement_end_ns=result['measurementEndMonotonicNs'])
        for w in WINDOWS:
            rows,tail=aggregate(obs,spec,truth,context,w,source_sha)
            data[w].extend(rows);counts.append(dict(tail,positive_eligible=sum(r['label']==1 and r['classification_eligible'] for r in rows)))
            if w==1:
                p=path/'run/labeled-service-A.csv';hashes[p.relative_to(RAW).as_posix()]=sha(p)
                require(hashes[p.relative_to(RAW).as_posix()]==event['evidenceSha256'][p.relative_to(RAW).as_posix()],'Original CSV hash')
                reproduced+=reproduce_one_second(rows,p)
    require(len(set(source_hashes))==45,'Duplicate whole raw collector files')
    for left,right in zip(sorted(epochs),sorted(epochs)[1:]):
        require(left[0]!=right[0] or left[2]<right[1],'Independent trials overlap in one boot')
    audits={}
    for w,rows in data.items():
        folder=recon/f'window-{w}s';folder.mkdir()
        with (folder/'all-windows.jsonl').open('x') as f:
            for r in rows:f.write(json.dumps(r)+'\n')
        split_rows={}
        for split in ('train','validation'):
            split_rows[split]=[r for r in rows if r['split']==split and r['classification_eligible']]
            flat=[{k:json.dumps(v) if isinstance(v,list) else v for k,v in r.items()} for r in split_rows[split]]
            write_csv(folder/(split+'.csv'),flat)
        train=split_rows['train'];val=split_rows['validation']
        require({r['trial_id'] for r in train}.isdisjoint(r['trial_id'] for r in val),'Trial leakage')
        vectors={tuple(r[f] for f in FEATURES) for r in train}
        joint=defaultdict(set)
        for r in val:joint[tuple(r[f] for f in FEATURES)].add(r['label'])
        audits[str(w)]=dict(trainSamples=len(train),validationSamples=len(val),
            validationRowsWithTrainingVector=sum(tuple(r[f] for f in FEATURES) in vectors for r in val),
            validationJointVectorsWithBothLabels=sum(len(v)>1 for v in joint.values()),
            foregroundSlowAttack=separation([r for r in rows if r['split']=='validation' and r['classification_eligible']
                and r['category']!='normal' and r['workload_start_ns'] is not None
                and r['window_start_ns']<r['workload_end_ns'] and r['window_end_ns']>r['workload_start_ns']]),
            eligible=separation(val),excludedClosureRows=sum(not r['classification_eligible'] for r in rows if r['split']=='validation'))
    with (recon/'workload-events.jsonl').open('x') as f:
        for e in events:f.write(json.dumps(e)+'\n')
    write_csv(recon/'counts.csv',counts,sorted({k for r in counts for k in r}))
    outputs={p.relative_to(recon).as_posix():sha(p) for p in recon.rglob('*') if p.is_file()}
    write_json(recon/'reconstruction-manifest.json',dict(policy=POLICY,policy_sha256=POLICY_SHA,raw_root=str(RAW),
        input_sha256=hashes,output_sha256=outputs,source_collection_revision=plan['sourceRevision'],
        allowed_trial_ids=sorted(r['trialId'] for r in allowed),trials=counts))
    write_json(recon/'reconstruction-audit.json',dict(status='PASS',classifier_features=FEATURES,heldout_raw_files_read=0,
        heldout_output_samples=0,original_one_second_rows_reproduced=reproduced,allowedTrials=45))
    require(not guard.denied and all(sha(RAW/p)==h for p,h in hashes.items()),'Frozen inputs changed/access violation')
    write_json(OUTPUT/'leakage-shortcut-audit.json',dict(status='PASS_NO_DIRECT_LEAKAGE_DETECTED',
        directSourceLabelAndTimeAlignment=True,disjointTrialSplits=True,rawCollectorHashesUnique=45,
        oldHistoricalDataUsed=False,heldoutObservationsOpened=0,windows=audits,
        slowHoldConfound='Training 10/15 s; validation controls 15 s. Report distribution shift.',
        completionConfound='Attack closure windows excluded from eligible samples; retain all completed policy B and source-label view.',
        continuousAge='Unique exact values can support retrospective lookup; not generalization evidence.',
        inputHashes=hashes,fileAccesses=sorted(guard.reads)))
    print('STAGES A/B PASS:',reproduced,'one-second rows reproduced; 45 trials; no held-out observations')


def compare():
    require(load(OUTPUT/'leakage-shortcut-audit.json')['heldoutObservationsOpened']==0,'Audit gate failed')
    commands=[['compare_prospective_rf_windows.py','--inputs',str(OUTPUT/'reconstruction'),'--output',str(OUTPUT/'RF')],
        ['verify_prospective_rf_windows.py','--output',str(OUTPUT/'RF')],
        ['compare_prospective_lr_rf.py','--inputs',str(OUTPUT/'reconstruction'),'--rf',str(OUTPUT/'RF'),'--output',str(OUTPUT/'LR-RF')],
        ['verify_lr_rf_comparison.py','--output',str(OUTPUT/'LR-RF')]]
    for index,command in enumerate(commands,1):
        started=time.monotonic()
        with (OUTPUT/f'comparison-step-{index}.log').open('x') as f:
            subprocess.run([str(ML),'-B',str(ROOT/command[0]),*command[1:]],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True)
        print('COMPARISON STEP',index,'PASS',round(time.monotonic()-started,2),'seconds',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--reconstruct-audit',action='store_true');p.add_argument('--compare',action='store_true')
    a=p.parse_args()
    if a.reconstruct_audit:reconstruct_and_audit()
    elif a.compare:compare()
