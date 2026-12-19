"""Offline V2 window reconstruction. Originals are read-only; outputs must be new."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

FEATURES = ['active_http_connections', 'incomplete_http_requests', 'max_incomplete_age_seconds',
            'accepted_connections_per_window', 'completed_requests_per_window']
GAUGES, COUNTS = FEATURES[:3], FEATURES[3:]
WINDOWS = (1, 6, 8, 10)
POLICY = dict(version=1, anchor='first original service_A observation start',
              grouping='N consecutive nominal-one-second observations, non-overlapping, in recorded order',
              initialization='retain first shortened observation',
              endpoint_gauges=GAUGES, accumulated_deltas=COUNTS,
              incomplete_tail='discard; never cross trial boundaries',
              label='int(attack_start < window_end and attack_end > window_start)',
              closure_exclusion='window_start < attack_end < window_end',
              split='original complete-trial manifest; identical across durations',
              duration='nominal count-based; preserve actual timestamps and duration',
              classifier_features=FEATURES, windows=list(WINDOWS))
POLICY_SHA = hashlib.sha256(json.dumps(POLICY, sort_keys=True).encode()).hexdigest()
FIELDS = ['trial_id','mode','split','label','nominal_window_s','observation_start_ns',
          'observation_end_ns','window_duration_ns','sequence_id','first_sequence_id',
          'last_sequence_id','source_status_ns']+FEATURES


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def numeric(x):
    return isinstance(x, (int,float)) and not isinstance(x,bool) and math.isfinite(x) and x >= 0


def validate_observations(obs, baseline, run):
    require(bool(obs), run+': no service observations')
    require(baseline.get('runId') == run and baseline.get('streamId') == 'service_A', 'Baseline identity mismatch')
    require(obs[0].get('sequenceId') == 0, 'Missing first observation')
    require(obs[0]['observationStartMonotonicNs'] == baseline['readEndMonotonicNs'], 'Baseline boundary mismatch')
    previous = None
    for r in obs:
        require(r.get('runId') == run and r.get('streamId') == 'service_A' and r.get('initialized') is True,
                'Observation identity/initialization mismatch')
        a,b = r['observationStartMonotonicNs'],r['observationEndMonotonicNs']
        require(type(a) is int and type(b) is int and a < b, 'Invalid observation boundaries')
        require(r.get('windowDurationNs') == b-a, 'Duration/boundary mismatch')
        require(type(r.get('sequenceId')) is int, 'Invalid sequence')
        values = r['values']
        require(all(numeric(values.get(k)) for k in FEATURES), 'Invalid or negative/nonfinite feature/delta')
        require(all(float(values[k]).is_integer() for k in COUNTS), 'Fractional counter delta')
        if previous:
            require(r['sequenceId'] == previous['sequenceId']+1, 'Sequence gap or duplicate')
            require(a == previous['observationEndMonotonicNs'], 'Missing/overlapping observation boundary')
        previous = r


def aggregate_trial(obs, item, attack, width):
    require(width in WINDOWS, 'Unsupported window')
    rows, excluded = [], 0
    for i in range(0, len(obs)-width+1, width):
        g=obs[i:i+width]
        a,b=g[0]['observationStartMonotonicNs'],g[-1]['observationEndMonotonicNs']
        if attack and a < attack[1] < b:
            excluded += 1
            continue
        row=dict(trial_id=item['trial_id'],mode=item['mode'],split=item['split'],
                 label=int(bool(attack and a < attack[1] and b > attack[0])),nominal_window_s=width,
                 observation_start_ns=a,observation_end_ns=b,window_duration_ns=b-a,
                 sequence_id=g[-1]['sequenceId'],first_sequence_id=g[0]['sequenceId'],
                 last_sequence_id=g[-1]['sequenceId'],source_status_ns=g[-1].get('sourceStatusMonotonicNs'))
        row.update({k:g[-1]['values'][k] for k in GAUGES})
        row.update({k:sum(r['values'][k] for r in g) for k in COUNTS})
        rows.append(row)
    return rows,dict(closure_excluded=excluded,tail_base_observations=len(obs)%width)


def compare_original(rows, path):
    with path.open(newline='',encoding='utf-8') as f:
        original=list(csv.DictReader(f))
    require(len(rows)==len(original), 'One-second original row count mismatch')
    for r,c in zip(rows,original):
        require(all(r[k]==c[k] for k in ('trial_id','mode')), 'Original identity mismatch')
        require(all(r[k]==int(c[k]) for k in ('label','sequence_id','observation_start_ns','observation_end_ns')),
                'Original labels/timestamps/sequence mismatch')
        require(all(r[k]==float(c[k]) for k in FEATURES), 'Original feature mismatch')
    return len(rows)


def reconstruct(source):
    source=Path(source).resolve()
    hashes={}
    def read(path, jsonl=False):
        content=path.read_bytes()
        hashes[str(path.relative_to(source))]=hashlib.sha256(content).hexdigest()
        return [json.loads(l) for l in content.decode('utf-8').splitlines() if l.strip()] if jsonl else json.loads(content)
    manifest=read(source/'dataset_manifests/finalv2-full-manifest.json')
    plan=manifest['plan']
    require(len({i['trial_id'] for i in plan})==len(plan), 'Duplicate trial in manifest')
    require(manifest['sampleIntervalSeconds']==1, 'Not a nominal-one-second source dataset')
    datasets={w:{s:[] for s in ('train','validation','test')} for w in WINDOWS}
    audits=[]; reproduced=0
    for item in plan:
        require(item['split'] in ('train','validation','test'), 'Invalid split')
        require(Path(item['trial_id']).name==item['trial_id'], 'Unsafe trial identity')
        p=source/'runs'/('dataset-'+item['trial_id'])
        meta=read(p/'dataset-trial.json'); result=read(p/'integration-results.json')
        config=read(p/'integration-manifest.json')
        require(meta['trialId']==item['trial_id']==result['runId']==config['runId'], 'Trial identity mismatch')
        require(meta['mode']==item['mode'], 'Mode mismatch')
        require(result.get('integrationPassed') and not result.get('collectionErrors') and not result.get('workerErrors'),
                'Source trial integration/collection failure')
        require(config['config']['sample_interval']==1, 'Source sample interval changed')
        raw=read(p/'collector.jsonl',True)
        require(not any(r.get('kind')=='collection_error' for r in raw), 'Collection error in raw journal')
        service=[r for r in raw if r.get('streamId')=='service_A']
        obs=[r for r in service if r.get('kind')=='observation']
        baseline=[r for r in service if r.get('kind')=='initial_counter_baseline']
        require(len(baseline)==1, 'Missing or repeated service baseline')
        validate_observations(obs,baseline[0],item['trial_id'])
        attack=None
        if item['mode']=='attack':
            truth=read(p/'probe-ground-truth.json')
            require(truth==meta['attackGroundTruth'] and truth['mode']=='attack','Ground truth mismatch')
            attack=truth['actualStartMonotonicNs'],truth['actualEndMonotonicNs']
            require(all(type(t) is int for t in attack) and attack[0]<attack[1], 'Invalid ground truth times')
        for w in WINDOWS:
            rows,audit=aggregate_trial(obs,item,attack,w)
            datasets[w][item['split']].extend(rows)
            audits.append(dict(trial_id=item['trial_id'],split=item['split'],mode=item['mode'],nominal_window_s=w,
                               total=len(rows),malicious=sum(r['label'] for r in rows),**audit))
            if w==1:
                original=p/'labeled-service-A.csv'
                hashes[str(original.relative_to(source))]=hashlib.sha256(original.read_bytes()).hexdigest()
                reproduced+=compare_original(rows,original)
    require(all(hashlib.sha256((source/p).read_bytes()).hexdigest()==sha for p,sha in hashes.items()), 'Source changed during reconstruction')
    return datasets,dict(policy=POLICY,policy_sha256=POLICY_SHA,source_root=str(source),
                         input_sha256=hashes,original_one_second_rows_reproduced=reproduced,trials=audits)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    require(not args.output.exists(), 'Output already exists; choose a new directory')
    datasets,manifest=reconstruct(args.source_root)
    args.output.mkdir(parents=True,exist_ok=False)
    for w,splits in datasets.items():
        folder=args.output/f'window-{w}s';folder.mkdir()
        for split,rows in splits.items():
            with (folder/(split+'.csv')).open('x',newline='',encoding='utf-8') as f:
                writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader();writer.writerows(rows)
            print(json.dumps(dict(window_s=w,split=split,total=len(rows),benign=sum(r['label']==0 for r in rows),malicious=sum(r['label']==1 for r in rows))))
    manifest['output_sha256']={str(p.relative_to(args.output)):hashlib.sha256(p.read_bytes()).hexdigest() for p in args.output.glob('window-*/*.csv')}
    (args.output/'reconstruction-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print('POLICY_SHA256',POLICY_SHA)
    print('ONE_SECOND_REPRODUCED',manifest['original_one_second_rows_reproduced'])


if __name__=='__main__':main()
