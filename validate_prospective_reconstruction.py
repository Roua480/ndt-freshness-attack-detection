#!/usr/bin/env python3
"""Independent output checker: cumulative differences, not generator aggregation.

No imports from the reconstruction tool. No classifier or held-out raw access.
"""
import argparse
from collections import Counter,defaultdict
import csv
import hashlib
import json
from pathlib import Path
import statistics

FEATURES=['active_http_connections','incomplete_http_requests','max_incomplete_age_seconds',
          'accepted_connections_per_window','completed_requests_per_window']
WINDOWS=(1,3,6,8,10,15,20,25)


def require(ok,message):
    if not ok:raise ValueError(message)


def load(path):return json.loads(path.read_text(encoding='utf-8'))
def records(path):
    data=path.read_bytes();require(not data or data.endswith(b'\n'),'Truncated output JSONL')
    return [json.loads(x) for x in data.decode().splitlines()]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def stats(values):
    return dict(minimum=min(values),mean=statistics.mean(values),median=statistics.median(values),maximum=max(values)) if values else None


def validate(root):
    root=root.resolve();manifest=load(root/'reconstruction-manifest.json');raw=Path(manifest['raw_root'])
    require(not root.is_relative_to(raw.resolve()),'Artifacts inside frozen raw directory')
    require(manifest['policy']['features']==FEATURES and manifest['policy']['windows']==list(WINDOWS),'Feature/window policy changed')
    require(hashlib.sha256(json.dumps(manifest['policy'],sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
            ==manifest['policy_sha256'],'Policy hash mismatch')
    for name,value in manifest['output_sha256'].items():require(sha(root/name)==value,'Output checksum mismatch')
    plan=load(raw/'plan.json')
    allowed={x['trialId']:x for x in plan['manifest']['trials'] if x['split'] in ('train','validation')}
    excluded={x['trialId'] for x in plan['manifest']['trials'] if x['split']=='test'}
    require(len(allowed)==45 and len(excluded)==15 and not set(allowed)&excluded,'Split leakage')
    require(set(manifest['allowed_trial_ids'])==set(allowed) and set(manifest['excluded_test_trial_ids'])==excluded,
            'Manifest trial selection mismatch')
    for name in manifest['input_sha256']:
        require(not any(x in excluded for x in Path(name).parts),'Held-out raw input path found')
    require(all(sha(raw/name)==value for name,value in manifest['input_sha256'].items()),'Frozen source hash mismatch')
    finished={}
    for path in sorted((raw/'ledger').glob('*.json')):
        e=load(path)['event']
        if e['kind']=='attempt_finished' and e['valid'] and e['trialId'] in allowed:
            require(e['trialId'] not in finished,'Duplicate accepted trial');finished[e['trialId']]=e
    sources={};truths={};contexts={};source_hashes={}
    for identity,spec in allowed.items():
        require(spec['split']!='test','Held-out source rejected before path construction')
        path=raw/'prospective'/identity/finished[identity]['attemptId']
        contexts[identity]=load(path/'attempt.json')
        journal=records(path/'run/collector.jsonl')
        obs=[x for x in journal if x['kind']=='observation' and x['streamId']=='service_A']
        require(obs and [x['sequenceId'] for x in obs]==list(range(len(obs))),'Source sequence mismatch')
        require(all(obs[i]['observationEndMonotonicNs']==obs[i+1]['observationStartMonotonicNs'] for i in range(len(obs)-1)),
                'Source boundary mismatch')
        sources[identity]=obs
        truths[identity]=load(path/'run/probe-ground-truth.json') if spec['mode']!='normal' else None
        source_hashes[identity]=sha(path/'run/collector.jsonl')
    catalogue=records(root/'workload-events.jsonl')
    require(len(catalogue)==45 and {x['trial_id'] for x in catalogue}==set(allowed),'Event catalogue missing/duplicate trial')
    for item in catalogue:
        spec=allowed[item['trial_id']]
        require(item['split']==spec['split'] and item['category']==spec['category'] and
                item['ground_truth']==truths[item['trial_id']] and item['actual_attack_event']==(spec['mode']=='attack'),
                'Event catalogue mismatch')
    trial_audits={(x['trial_id'],x['nominal_window_s']):x for x in manifest['trials']}
    require(len(trial_audits)==45*len(WINDOWS),'Per-trial audit missing/duplicate')
    summaries=[];flat_counts=[];all_sample_ids=set()
    for width in WINDOWS:
        rows=records(root/f'window-{width}s/all-windows.jsonl');groups=defaultdict(list)
        for row in rows:
            identity=row['trial_id'];require(identity in allowed and identity not in excluded,'Held-out/unintended output')
            spec=allowed[identity];context=contexts[identity];obs=sources[identity];truth=truths[identity]
            require(row['split']==spec['split'] and row['category']==spec['category'] and row['scenario_mode']==spec['mode'],
                    'Output split/category/mode mismatch')
            first,last=row['first_source_sequence_id'],row['last_source_sequence_id']
            require(type(first) is int and first%width==0 and last==first+width-1 and last<len(obs),
                    'Malformed/incomplete source group')
            require(row['source_sequence_ids']==list(range(first,last+1)) and row['source_observation_count']==width,
                    'Constituent provenance mismatch')
            left,right=obs[first],obs[last]
            a,b=left['observationStartMonotonicNs'],right['observationEndMonotonicNs']
            require(row['window_start_ns']==a and row['window_end_ns']==b and row['actual_window_duration_ns']==b-a,
                    'Reconstructed boundary/duration mismatch')
            require(row['source_run_id']==context['runId'] and row['attempt_id']==context['attemptId'] and
                    row['boot_id']==context['provenance']['bootId'],'Cross-trial/run/epoch leakage')
            require(row['sample_id']==f'{identity}:w{width}:{first}-{last}' and row['sample_id'] not in all_sample_ids,
                    'Duplicate sample identity')
            all_sample_ids.add(row['sample_id'])
            require(row['nominal_window_s']==width and row['policy_sha256']==manifest['policy_sha256'],
                    'Window/policy provenance mismatch')
            require(row['source_collector_sha256']==source_hashes[identity],'Source journal hash mismatch')
            require(row['source_status_endpoint_ns']==right['sourceStatusEndMonotonicNs']<=b,
                    'Future endpoint source data')
            require(row['feature_available_ns']==max(x['featureReadyMonotonicNs'] for x in obs[first:last+1]),
                    'Feature readiness provenance mismatch')
            for key in FEATURES[:3]:require(row[key]==right['values'][key],'Endpoint gauge mismatch')
            for key,counter in [('accepted_connections_per_window','accepted_connections_total'),
                                ('completed_requests_per_window','completed_requests_total')]:
                expected=right['cumulativeCountersEnd'][counter]-left['cumulativeCountersStart'][counter]
                require(type(row[key]) is int and row[key]==expected>=0,'Independent cumulative aggregation mismatch')
            attack=truth if spec['mode']=='attack' else None
            label=int(bool(attack and a<attack['actualEndMonotonicNs'] and b>attack['actualStartMonotonicNs']))
            closure=bool(attack and a<attack['actualEndMonotonicNs']<b)
            require(row['label']==label and row['classification_eligible']==(not closure) and
                    row['exclusion_reason']==('attack_closure_straddling' if closure else None),'Label/exclusion mismatch')
            require(row['attack_intensity']==(spec['category'] if attack else 'none'),'Intensity provenance mismatch')
            require(row['workload_start_ns']==(truth['actualStartMonotonicNs'] if truth else None) and
                    row['workload_end_ns']==(truth['actualEndMonotonicNs'] if truth else None),'Truth provenance mismatch')
            groups[identity].append(row)
        require(set(groups)==set(allowed),'Candidate omitted a trial')
        eligible=[x for x in rows if x['classification_eligible']]
        for split in ('train','validation'):
            with (root/f'window-{width}s/{split}.csv').open(newline='',encoding='utf-8') as handle:
                reader=csv.DictReader(handle);csv_rows=list(reader)
                require(len(reader.fieldnames)==len(set(reader.fieldnames)),'Duplicate CSV columns')
            expected=[x for x in eligible if x['split']==split]
            require(len(csv_rows)==len(expected),'Classification CSV count mismatch')
            for csv_row,json_row in zip(csv_rows,expected):
                require(set(csv_row)==set(json_row),'CSV schema mismatch')
                for key,value in json_row.items():
                    text=csv_row[key]
                    if value is None:ok=text==''
                    elif type(value) is bool:ok=text==str(value)
                    elif type(value) is int:ok=int(text)==value
                    elif type(value) is float:ok=float(text)==value
                    elif isinstance(value,list):ok=json.loads(text)==value
                    else:ok=text==value
                    require(ok,'CSV/JSON provenance or feature mismatch')
            for category in ('normal','slow','low','medium','high'):
                selected=[x for x in expected if x['category']==category]
                flat_counts.append(dict(nominal_window_s=width,split=split,category=category,samples=len(selected),
                    benign=sum(x['label']==0 for x in selected),malicious=sum(x['label']==1 for x in selected)))
        available=complete=classified=closure_ns=tail_ns=tail_count=0
        for identity,group_rows in groups.items():
            obs=sources[identity];audit=trial_audits[(identity,width)]
            starts=[x['first_source_sequence_id'] for x in group_rows]
            require(starts==list(range(0,len(obs)-width+1,width)),'Group gap/overlap/order mismatch')
            tail=obs[(len(obs)//width)*width:]
            dt=tail[-1]['observationEndMonotonicNs']-tail[0]['observationStartMonotonicNs'] if tail else 0
            require(audit['tail_sequence_ids']==[x['sequenceId'] for x in tail] and
                    audit['incomplete_tail_observations']==len(tail) and audit['tail_duration_ns']==dt,
                    'Incomplete trailing-window audit mismatch')
            require(audit['complete_groups']==len(group_rows) and
                    audit['closure_excluded_groups']==sum(not x['classification_eligible'] for x in group_rows),
                    'Closure discard audit mismatch')
            available+=obs[-1]['observationEndMonotonicNs']-obs[0]['observationStartMonotonicNs']
            complete+=sum(x['actual_window_duration_ns'] for x in group_rows)
            classified+=sum(x['actual_window_duration_ns'] for x in group_rows if x['classification_eligible'])
            closure_ns+=sum(x['actual_window_duration_ns'] for x in group_rows if not x['classification_eligible'])
            tail_ns+=dt;tail_count+=len(tail)
        require(available==complete+tail_ns and complete==classified+closure_ns,'Duration coverage accounting mismatch')
        attack_ids=[i for i,s in allowed.items() if s['mode']=='attack']
        summaries.append(dict(nominal_window_s=width,complete_windows=len(rows),classifier_samples=len(eligible),
            by_split=dict(Counter(x['split'] for x in eligible)),by_category=dict(Counter(x['category'] for x in eligible)),
            labels=dict(Counter(str(x['label']) for x in eligible)),
            closure_excluded_windows=len(rows)-len(eligible),incomplete_tail_source_observations=tail_count,
            available_source_duration_ns=available,complete_window_duration_ns=complete,
            classified_duration_ns=classified,closure_excluded_duration_ns=closure_ns,discarded_tail_duration_ns=tail_ns,
            actual_complete_window_seconds=stats([x['actual_window_duration_ns']/1e9 for x in rows]),
            actual_attack_events=len(attack_ids),attack_events_zero_eligible_positive=sum(
                not any(x['label']==1 and x['classification_eligible'] for x in groups[i]) for i in attack_ids)))
    require(all(sha(raw/name)==value for name,value in manifest['input_sha256'].items()),'Raw inputs changed during validation')
    require(not any(p.name=='test.csv' for p in root.rglob('*.csv')),'Held-out artifact produced')
    report=dict(status='PASS',validation_method='Independent cumulative endpoint differences and source-index checks; no generator imports',
        raw_root=str(raw),output_root=str(root),policy_sha256=manifest['policy_sha256'],classifier_features=FEATURES,
        allowed_trials=45,split_trials=dict(Counter(x['split'] for x in allowed.values())),
        category_trials=dict(Counter(x['category'] for x in allowed.values())),heldout_raw_files_read=0,
        heldout_output_samples=0,original_one_second_rows_reproduced=manifest['original_one_second_rows_reproduced'],
        future_source_observations_used=0,cross_trial_groups=0,malformed_or_incomplete_emitted_windows=0,
        label_derived_features=0,window_summaries=summaries,classification_counts=flat_counts,
        validation_script_sha256=sha(Path(__file__)),input_hashes_unchanged=True,
        limitations=['Nominal widths are source observation counts, not exact elapsed-time bins.',
                     'Initial shortened observation retained under frozen policy.',
                     'Closure-straddling groups excluded only from classification; all valid events retained.',
                     'Offline source windows do not establish live inference or detection latency.'])
    with (root/'classification-counts.csv').open('x',newline='',encoding='utf-8') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(flat_counts[0]));writer.writeheader();writer.writerows(flat_counts)
    with (root/'reconstruction-audit.json').open('x',encoding='utf-8') as handle:
        handle.write(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps(dict(status='PASS',output=str(root),allowedTrials=45,heldoutRawFilesRead=0,
                         counts=[{k:x[k] for k in ('nominal_window_s','classifier_samples','by_split','by_category')}
                                 for x in summaries]),indent=2))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--artifacts',type=Path,required=True)
    validate(p.parse_args().artifacts)
