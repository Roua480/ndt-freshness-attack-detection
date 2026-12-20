#!/usr/bin/env python3
"""Train/validation-only prospective reconstruction; never loads a model or test raw files."""
import argparse
from collections import Counter
import csv
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import subprocess

COLLECTION_REVISION='4422376d85b1278c5332c623222516696d6eae52'
MANIFEST_SHA='eef835cf3025fda54cc772cb1aa461350e4a93ca9814ad3a6c0ba8278ed77c7d'
FEATURES=['active_http_connections','incomplete_http_requests','max_incomplete_age_seconds',
          'accepted_connections_per_window','completed_requests_per_window']
GAUGES=FEATURES[:3]
COUNT_KEYS={'accepted_connections_per_window':'accepted_connections_total',
            'completed_requests_per_window':'completed_requests_total'}
WINDOWS=(1,3,6,8,10,15,20,25)
ALLOWED_SPLITS=('train','validation')
POLICY=dict(schema='prospective-window-reconstruction-v1',anchor='first original service observation start',
    grouping='W consecutive nominal-one-second observations, non-overlapping; not exact wall-clock bins',
    firstObservation='retain shortened initial observation',tail='discard incomplete trailing groups',
    durations='preserve actual monotonic boundaries and durations; no interpolation, rounding or normalization',
    gauges='final constituent observation',counts='sum validated contiguous deltas; verify cumulative end minus start',
    label='attack_start < window_end and attack_end > window_start; non-attack modes are benign',
    closure='strict window_start < attack_end < window_end: retain in all-windows audit, exclude classifier CSV',
    split='frozen trial-level assignments; train/validation only',features=FEATURES,windows=list(WINDOWS),
    exploratoryAboveSeconds=10,allActualAttackEvents='retain independent event catalogue irrespective of eligible windows')


def require(ok,message):
    if not ok:raise ValueError(message)


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
POLICY_SHA=digest(POLICY)


def load(path):return json.loads(path.read_text(encoding='utf-8'))


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def numeric(value):return type(value) in (int,float) and math.isfinite(value) and value>=0


def load_source(raw,spec,event,hashes,accesses,allowed_splits=ALLOWED_SPLITS):
    # Refuse test BEFORE constructing or accessing any trial raw path.
    require(spec['split'] in allowed_splits,'Held-out raw access prohibited')
    trial=raw/'prospective'/spec['trialId']/event['attemptId']
    require(event['valid'] is True and event['evidencePath']==str(trial),'Accepted attempt mismatch')
    def read(relative,jsonl=False):
        p=trial/relative
        require(p.resolve().is_relative_to(trial.resolve()),'Input escaped allowed trial')
        name=str(p.relative_to(raw));data=p.read_bytes();h=hashlib.sha256(data).hexdigest()
        require(event['evidenceSha256'].get(name)==h,'Frozen source checksum mismatch')
        hashes[name]=h;accesses.add(name)
        if jsonl:
            require(not data or data.endswith(b'\n'),'Truncated source JSONL')
            return [json.loads(line) for line in data.decode().splitlines()]
        return json.loads(data)
    context=read('attempt.json');result=read('run/integration-results.json')
    require(context['planned']==spec and context['split']==spec['split'] and
            context['manifestSha256']==MANIFEST_SHA,'Trial/split contract mismatch')
    require(context['provenance']['gitCommit']==COLLECTION_REVISION,'Collection revision mismatch')
    run=context['runId']
    require(result['runId']==run and context['trialId']==spec['trialId'],'Run/trial mismatch')
    require(not result['collectionErrors'] and not result['workerErrors'] and not result['invalidTrialReasons'],
            'Invalid source collection')
    require(result['modelExecuted'] is False and result['modelDecisionCount']==0,'Unexpected inference')
    raw_records=read('run/collector.jsonl',True)
    service=[x for x in raw_records if x['streamId']=='service_A']
    require(not any(x['kind']=='collection_error' for x in raw_records),'Source collector error')
    baseline=[x for x in service if x['kind']=='initial_counter_baseline']
    obs=[x for x in service if x['kind']=='observation']
    require(len(baseline)==1 and bool(obs),'Missing service baseline/observations')
    validate_source(obs,baseline[0],run,result['measurementStartMonotonicNs'],result['measurementEndMonotonicNs'])
    truth=read('run/probe-ground-truth.json') if spec['mode']!='normal' else None
    if truth:
        require(truth['mode']==spec['mode'] and truth['actualStartMonotonicNs']<truth['actualEndMonotonicNs'],
                'Invalid independent ground truth')
    original=trial/'run/labeled-service-A.csv'
    name=str(original.relative_to(raw));hashes[name]=sha(original);accesses.add(name)
    require(event['evidenceSha256'][name]==hashes[name],'Original one-second CSV hash mismatch')
    return obs,truth,context,original,hashes[str((trial/'run/collector.jsonl').relative_to(raw))]


def validate_source(obs,baseline,run,start,end):
    require(baseline['runId']==run and baseline['streamId']=='service_A','Baseline identity mismatch')
    previous_end=baseline['readEndMonotonicNs'];old=baseline['counters']
    for i,x in enumerate(obs):
        a,b=x['observationStartMonotonicNs'],x['observationEndMonotonicNs']
        require(x['runId']==run and x['streamId']=='service_A' and x['initialized'] is True,'Mixed/uninitialized source')
        require(type(x['sequenceId']) is int and x['sequenceId']==i,'Missing/duplicate source sequence')
        require(type(a) is int and type(b) is int and start<=a<b<=end and a==previous_end,'Noncontiguous source boundaries')
        require(x['windowDurationNs']==b-a,'Source duration mismatch')
        require(a<=x['counterReadStartMonotonicNs']<=x['counterReadEndMonotonicNs']==b<=x['featureReadyMonotonicNs'],
                'Source read/readiness time mismatch')
        require(all(numeric(x['values'].get(k)) for k in FEATURES),'Invalid feature value')
        require(old['statusMonotonicNs']==x['sourceStatusStartMonotonicNs'] and
                old['statusMonotonicNs']<=x['sourceStatusEndMonotonicNs']<=b,'Source status clock mismatch')
        for feature,counter in COUNT_KEYS.items():
            before,after=x['cumulativeCountersStart'][counter],x['cumulativeCountersEnd'][counter]
            require(before==old[counter] and type(before) is int and type(after) is int and 0<=before<=after,
                    'Cumulative counter discontinuity/reset')
            require(x['values'][feature]==after-before,'Counter delta mismatch')
        old=dict(x['cumulativeCountersEnd'],statusMonotonicNs=x['sourceStatusEndMonotonicNs']);previous_end=b


def aggregate(obs,spec,truth,context,width,collector_sha,allowed_splits=ALLOWED_SPLITS):
    require(spec['split'] in allowed_splits,'Held-out reconstruction prohibited')
    require(width in WINDOWS,'Unsupported candidate window')
    attack=truth if spec['mode']=='attack' else None
    rows=[]
    for first in range(0,len(obs)-width+1,width):
        chunk=obs[first:first+width];left=chunk[0];right=chunk[-1]
        a,b=left['observationStartMonotonicNs'],right['observationEndMonotonicNs']
        excluded=bool(attack and a<attack['actualEndMonotonicNs']<b)
        row=dict(sample_id=f'{spec["trialId"]}:w{width}:{left["sequenceId"]}-{right["sequenceId"]}',
            trial_id=spec['trialId'],attempt_id=context['attemptId'],source_run_id=context['runId'],
            split=spec['split'],category=spec['category'],scenario_mode=spec['mode'],
            attack_intensity=spec['category'] if attack else 'none',nominal_window_s=width,
            window_start_ns=a,window_end_ns=b,actual_window_duration_ns=b-a,
            first_source_sequence_id=left['sequenceId'],last_source_sequence_id=right['sequenceId'],
            source_observation_count=width,source_sequence_ids=[x['sequenceId'] for x in chunk],
            source_status_endpoint_ns=right['sourceStatusEndMonotonicNs'],
            feature_available_ns=max(x['featureReadyMonotonicNs'] for x in chunk),
            source_collector_sha256=collector_sha,policy_sha256=POLICY_SHA,
            boot_id=context['provenance']['bootId'],classification_eligible=not excluded,
            exclusion_reason='attack_closure_straddling' if excluded else None,
            label=int(bool(attack and a<attack['actualEndMonotonicNs'] and b>attack['actualStartMonotonicNs'])),
            workload_start_ns=truth['actualStartMonotonicNs'] if truth else None,
            workload_end_ns=truth['actualEndMonotonicNs'] if truth else None)
        row.update({key:right['values'][key] for key in GAUGES})
        for feature,counter in COUNT_KEYS.items():
            value=sum(x['values'][feature] for x in chunk)
            require(value==right['cumulativeCountersEnd'][counter]-left['cumulativeCountersStart'][counter],
                    'Aggregated/cumulative count mismatch')
            row[feature]=value
        rows.append(row)
    tail=obs[(len(obs)//width)*width:]
    return rows,dict(trial_id=spec['trialId'],split=spec['split'],category=spec['category'],nominal_window_s=width,
        source_observations=len(obs),complete_groups=len(rows),classifier_rows=sum(r['classification_eligible'] for r in rows),
        closure_excluded_groups=sum(not r['classification_eligible'] for r in rows),
        incomplete_tail_observations=len(tail),tail_sequence_ids=[x['sequenceId'] for x in tail],
        tail_duration_ns=tail[-1]['observationEndMonotonicNs']-tail[0]['observationStartMonotonicNs'] if tail else 0,
        source_coverage_ns=obs[-1]['observationEndMonotonicNs']-obs[0]['observationStartMonotonicNs'])


def reproduce_one_second(rows,path):
    eligible=[r for r in rows if r['classification_eligible']]
    with path.open(newline='',encoding='utf-8') as handle:original=list(csv.DictReader(handle))
    require(len(original)==len(eligible),'Original one-second row count mismatch')
    for old,new in zip(original,eligible):
        require(old['trial_id']==new['trial_id'] and old['mode']==new['scenario_mode'],'Original identity mismatch')
        require(int(old['sequence_id'])==new['last_source_sequence_id'] and int(old['label'])==new['label']
                and int(old['observation_start_ns'])==new['window_start_ns']
                and int(old['observation_end_ns'])==new['window_end_ns'],'Original boundary/label mismatch')
        require(all(float(old[k])==new[k] for k in FEATURES),'Original feature mismatch')
    return len(eligible)


def legacy_module(path):
    spec=importlib.util.spec_from_file_location('legacy_frozen_reconstruction',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def reconstruct(raw,audit_path,legacy_path,output):
    raw=raw.resolve();output=output.absolute()
    require(not output.exists() and not output.resolve().is_relative_to(raw),'Output must be new and outside raw data')
    independent=load(audit_path)
    require(independent['status']=='PASS' and independent['recomputedCounts']['fullyInspectedTrials']==60,
            'Completed independent integrity audit required')
    require(independent['rawDirectory']==str(raw) and independent['expectedSourceRevision']==COLLECTION_REVISION,
            'Independent audit provenance mismatch')
    plan=load(raw/'plan.json')
    require(plan['sourceRevision']==COLLECTION_REVISION and plan['manifestSha256']==MANIFEST_SHA,'Frozen plan mismatch')
    code=Path(__file__).resolve().parent
    frozen_manifest=subprocess.check_output(['git','-C',str(code),'show',COLLECTION_REVISION+':manifests/prospective-v1.json'])
    require(hashlib.sha256(frozen_manifest).hexdigest()==MANIFEST_SHA and
            plan['manifest']==json.loads(frozen_manifest),'Frozen source manifest mismatch')
    require(plan['frozenContract']['candidatesSeconds']==list(WINDOWS),'Candidate durations changed')
    specs=[x for x in plan['manifest']['trials'] if x['split'] in ALLOWED_SPLITS]
    require(len(specs)==45 and Counter(x['split'] for x in specs)=={'train':30,'validation':15},'Allowed trial/split counts')
    require(Counter(x['category'] for x in specs)=={c:9 for c in ('normal','slow','low','medium','high')},'Allowed category counts')
    all_ids=[x['trialId'] for x in plan['manifest']['trials']]
    require(len(all_ids)==len(set(all_ids))==60,'Duplicate manifest trial')
    events=[];previous=None
    for i,path in enumerate(sorted((raw/'ledger').glob('*.json')),1):
        require(path.name==f'{i:06}.json','Ledger gap')
        envelope=load(path);event=envelope['event']
        require(event['previousSha256']==previous and digest(event)==envelope['sha256'],'Ledger integrity failed')
        previous=envelope['sha256'];events.append(event)
    accepted={}
    allowed_ids={x['trialId'] for x in specs}
    for e in events:
        if e['kind']=='attempt_finished' and e['valid'] and e['trialId'] in allowed_ids:
            require(e['trialId'] not in accepted,'Duplicate valid allowed attempt')
            accepted[e['trialId']]=e
    require(set(accepted)==allowed_ids,'Missing accepted allowed trial')
    legacy=legacy_module(legacy_path)
    hashes={'plan.json':sha(raw/'plan.json')};accesses=set();all_rows={w:[] for w in WINDOWS};trial_audits=[];catalogue=[]
    reproduced=legacy_comparisons=0
    for spec in specs:
        obs,truth,context,original,collector_sha=load_source(raw,spec,accepted[spec['trialId']],hashes,accesses)
        catalogue.append(dict(trial_id=spec['trialId'],split=spec['split'],category=spec['category'],
            mode=spec['mode'],actual_attack_event=spec['mode']=='attack',ground_truth=truth,
            source_run_id=context['runId'],attempt_id=context['attemptId']))
        attack=(truth['actualStartMonotonicNs'],truth['actualEndMonotonicNs']) if spec['mode']=='attack' else None
        for w in WINDOWS:
            rows,a=aggregate(obs,spec,truth,context,w,collector_sha)
            trial_audits.append(a);all_rows[w].extend(rows)
            if w==1:reproduced+=reproduce_one_second(rows,original)
            if w in legacy.WINDOWS:
                old,_=legacy.aggregate_trial(obs,dict(trial_id=spec['trialId'],mode=spec['mode'],split=spec['split']),attack,w)
                new=[x for x in rows if x['classification_eligible']]
                require(len(old)==len(new),'Legacy policy row count mismatch')
                for x,y in zip(old,new):
                    require(x['observation_start_ns']==y['window_start_ns'] and x['observation_end_ns']==y['window_end_ns']
                            and x['window_duration_ns']==y['actual_window_duration_ns'] and x['label']==y['label']
                            and all(x[k]==y[k] for k in FEATURES),'Legacy policy behavior mismatch')
                legacy_comparisons+=1
    forbidden={x['trialId'] for x in plan['manifest']['trials'] if x['split']=='test'}
    require(not any(any(part in forbidden for part in Path(name).parts) for name in accesses),'Held-out input accessed')
    require(all(sha(raw/name)==h for name,h in hashes.items()),'Frozen inputs changed during reconstruction')
    output.mkdir(parents=True,exist_ok=False)
    for w,rows in all_rows.items():
        folder=output/f'window-{w}s';folder.mkdir()
        with (folder/'all-windows.jsonl').open('x',encoding='utf-8') as handle:
            for row in rows:handle.write(json.dumps(row,allow_nan=False)+'\n')
        for split in ALLOWED_SPLITS:
            selected=[x for x in rows if x['split']==split and x['classification_eligible']]
            fields=list(rows[0])
            with (folder/(split+'.csv')).open('x',newline='',encoding='utf-8') as handle:
                writer=csv.DictWriter(handle,fieldnames=fields);writer.writeheader()
                writer.writerows({k:json.dumps(v) if isinstance(v,list) else v for k,v in row.items()} for row in selected)
    with (output/'workload-events.jsonl').open('x',encoding='utf-8') as handle:
        for row in catalogue:handle.write(json.dumps(row,allow_nan=False)+'\n')
    artifact=dict(policy=POLICY,policy_sha256=POLICY_SHA,raw_root=str(raw),input_sha256=hashes,
        independent_audit_path=str(audit_path),independent_audit_sha256=sha(audit_path),
        reconstruction_script_sha256=sha(Path(__file__)),legacy_script=str(legacy_path),legacy_script_sha256=sha(legacy_path),
        reconstruction_source_revision=subprocess.check_output(['git','-C',str(code),'rev-parse','HEAD'],text=True).strip(),
        execution_command=list(__import__('sys').argv),
        original_one_second_rows_reproduced=reproduced,legacy_policy_comparisons=legacy_comparisons,
        accessed_trial_files=sorted(accesses),allowed_trial_ids=sorted(allowed_ids),excluded_test_trial_ids=sorted(forbidden),
        trials=trial_audits,source_collection_revision=COLLECTION_REVISION,
        output_sha256={str(p.relative_to(output)):sha(p) for p in output.rglob('*') if p.is_file()})
    (output/'reconstruction-manifest.json').write_text(json.dumps(artifact,indent=2,allow_nan=False)+'\n')
    print(json.dumps(dict(output=str(output),allowedTrials=45,testRawFilesRead=0,
                         oneSecondRowsReproduced=reproduced,legacyComparisons=legacy_comparisons),indent=2))
    return artifact


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--raw-root',required=True,type=Path);p.add_argument('--independent-audit',required=True,type=Path)
    p.add_argument('--legacy-script',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();reconstruct(a.raw_root,a.independent_audit,a.legacy_script,a.output)


if __name__=='__main__':main()
