"""Integrity-only raw collection audit. Never predicts or derives larger windows."""
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess

from collection_contract import collection_validity, require
from http_telemetry import COUNTERS, GAUGES, http_observation
from pipeline import observation
from prospective_collect import audit_requests, read_json, records

STREAMS = ('iot1', 'iot2', 'iot3', 'iot4', 'gw', 'service_A')


def tree_hashes(path):
    require(not any(p.is_symlink() for p in path.rglob('*')), 'Symlink in evidence tree')
    return {str(p.relative_to(path)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob('*')) if p.is_file()}


def audit_attempt(path, spec, commit, manifest_sha):
    context = read_json(path/'attempt.json')
    require(context['planned'] == spec and context['split'] == spec['split'], 'Trial/split mismatch')
    require(context['manifestSha256'] == manifest_sha, 'Manifest provenance mismatch')
    require(context['provenance']['gitCommit'] == commit, 'Source revision mismatch')
    require(not context['provenance']['workingTreeStatus'], 'Dirty source at collection')
    code=Path(__file__).resolve().parent
    for name,sha in context['provenance']['sourceSha256'].items():
        from revised_workload_contract import git_as_owner
        original=git_as_owner(code,'show',commit+':'+name,text=False)
        require(hashlib.sha256(original).hexdigest()==sha,'Source-file provenance mismatch')
    config = read_json(path/'run/integration-manifest.json')
    require(config['randomForestEnabled'] is False, 'Detector must be disabled')
    require(all(config['config'][k] == v for k,v in
                dict(duration=120, sample_interval=1, update_interval=1, read_interval=1,
                     delay=0, loss=0, seed=spec['seed'], ditto=True).items()), 'Baseline configuration changed')
    result = read_json(path/'run/integration-results.json')
    raw = records(path/'run/collector.jsonl')
    run = context['runId']
    require(run == result['runId'] == config['runId'], 'Run identity mismatch')
    require(all(x['runId'] == run for x in raw), 'Mixed collector epoch')
    obs = [x for x in raw if x['kind'] == 'observation']
    require(set(x['streamId'] for x in obs) == set(STREAMS), 'Missing/extra stream')
    start, end = result['measurementStartMonotonicNs'], result['measurementEndMonotonicNs']
    service = [x for x in obs if x['streamId'] == 'service_A']
    truth = read_json(path/'run/probe-ground-truth.json') if spec['mode'] != 'normal' else None
    validity = collection_validity(spec, result, service, run, truth)
    require(validity['collectionValid'], str(validity['invalidCollectionReasons']))
    if truth:
        require(0 < truth['opened'] <= spec['connections'] and truth['closed'] == truth['opened'],
                'Invalid realized connection counts')
        require(truth == read_json(path/'run/collection-trial.json')['groundTruth'], 'Ground-truth mismatch')
    streams = {}
    for stream in STREAMS:
        baseline = [x for x in raw if x['kind']=='initial_counter_baseline' and x['streamId']==stream]
        rows = [x for x in obs if x['streamId']==stream]
        require(len(baseline)==1 and len(rows)==result['samplesPerStream'][stream], 'Baseline/count mismatch')
        old, previous_end = baseline[0]['counters'], baseline[0]['readEndMonotonicNs']
        for i,x in enumerate(rows):
            a,b = x['observationStartMonotonicNs'], x['observationEndMonotonicNs']
            require(x['sequenceId']==i and a==previous_end and start<=a<b<=end, 'Sequence/clock gap')
            require(x['windowDurationNs']==b-a, 'Duration mismatch')
            require(a<=x['counterReadStartMonotonicNs']<=x['counterReadEndMonotonicNs']==b
                    <=x['featureReadyMonotonicNs'], 'Read/readiness timestamp mismatch')
            require(all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in x['values'].values()),
                    'Nonfinite/negative telemetry')
            if stream=='service_A':
                require(x['cumulativeCountersStart']=={k:old[k] for k in COUNTERS}, 'Counter baseline mismatch')
                require(x['sourceStatusStartMonotonicNs']==old['statusMonotonicNs'], 'Source clock mismatch')
                current=dict(x['cumulativeCountersEnd'], **{k:x['values'][k] for k in GAUGES},
                             statusMonotonicNs=x['sourceStatusEndMonotonicNs'])
                require(old['statusMonotonicNs']<=current['statusMonotonicNs']<=b, 'Invalid source clock')
                rebuilt=http_observation((old,a),current,x['counterReadStartMonotonicNs'],b,run,i)
            else:
                current=x['counters']
                rebuilt=observation((old,a),current,x['counterReadStartMonotonicNs'],b,run,stream,i)
            require(rebuilt['values']==x['values'], 'Feature/counter mismatch')
            old,previous_end=current,b
        streams[stream]=dict(observations=len(rows),firstSequence=0,lastSequence=len(rows)-1,
                            minimumDurationNs=min(x['windowDurationNs'] for x in rows),
                            maximumDurationNs=max(x['windowDurationNs'] for x in rows))
    requests=audit_requests(path/'run',start,end)
    reads=records(path/'run/twin-reads.jsonl')
    require(not any(x['kind']=='twin_model_decision' or x.get('prediction') is not None for x in reads),
            'Unexpected inference')
    require(not any(x['kind']=='twin_read_error' for x in reads), 'Twin-read technical failure')
    delivery=records(path/'run/delivery.jsonl')
    statuses=dict(Counter(x['status'] for x in delivery))
    if read_json(path/'manifest.json').get('schema')=='eece499-collection-v2':
        from revised_workload_contract import validate_delivery_accounting
        validate_delivery_accounting(obs,delivery,result['delivery'])
    else:
        require(statuses==result['delivery'] and set(statuses)<= {'queued','accepted','cancelled_at_horizon'},
                'Unexpected delivery outcome')
    accepted=[x for x in delivery if x['status']=='accepted']
    require(all(x['confirmed'] for x in accepted), 'Unconfirmed publication')
    for stream in STREAMS:
        source={x['sequenceId']:x for x in obs if x['streamId']==stream}
        require(all(x['sequenceId'] in source for x in delivery if x['streamId']==stream), 'Uncollected delivery ID')
        for x in reads:
            if x['streamId']==stream and x.get('initialized'):
                require(x['runId']==run and x['values']==source[x['sequenceId']]['values'], 'Twin/source mismatch')
    # Validate existing one-second labels only; no new aggregation or test inference.
    with (path/'run/labeled-service-A.csv').open() as handle:
        labeled=list(csv.DictReader(handle))
    expected=[]
    for x in service:
        a,b=x['observationStartMonotonicNs'],x['observationEndMonotonicNs']
        if spec['mode']=='attack' and a<truth['actualEndMonotonicNs']<b:
            continue
        label=int(spec['mode']=='attack' and a<truth['actualEndMonotonicNs'] and b>truth['actualStartMonotonicNs'])
        expected.append((x,label))
    require(len(labeled)==len(expected), 'Label row count mismatch')
    for row,(x,label) in zip(labeled,expected):
        require(row['trial_id']==spec['trialId'] and int(row['sequence_id'])==x['sequenceId']
                and int(row['label'])==label, 'Label identity/ground-truth mismatch')
        require(int(row['observation_start_ns'])==x['observationStartMonotonicNs']
                and int(row['observation_end_ns'])==x['observationEndMonotonicNs'], 'Label boundary mismatch')
        require(all(float(row[k])==v for k,v in x['values'].items()), 'Labeled feature mismatch')
    text=(path/'run/benign-server.log').read_text()
    exceptions=dict(Counter(re.findall(r'(?m)^([A-Za-z][A-Za-z0-9]*(?:Error|Exception)):',text)))
    require(set(exceptions)<=({'BrokenPipeError'} if spec['mode']=='attack' else set()), 'Unexpected server exception')
    require('Traceback' not in (path/'console.log').read_text(), 'Unexpected integration traceback')
    events=records(path/'attempt-events.jsonl')
    require(events[-1]['status']=='finished' and events[-1]['collectionValid'], 'Incomplete/invalid attempt')
    require(not any(x['status']=='forced_cleanup' for x in events), 'Forced cleanup requires review')
    return dict(trialId=spec['trialId'],split=spec['split'],category=spec['category'],valid=True,
                measurementStartMonotonicNs=start,measurementEndMonotonicNs=end,
                measurementDurationNs=end-start,sourceObservationCount=len(service),streams=streams,
                firstServiceAnchorMonotonicNs=service[0]['observationStartMonotonicNs'],
                lastServiceEndMonotonicNs=service[-1]['observationEndMonotonicNs'],
                sourceCoverageNs=service[-1]['observationEndMonotonicNs']-service[0]['observationStartMonotonicNs'],
                workloadRealization=validity['workloadExecutionStatus'],workloadGroundTruthPresent=bool(truth),
                workloadTimes=None if not truth else dict(startMonotonicNs=truth['actualStartMonotonicNs'],
                    endMonotonicNs=truth['actualEndMonotonicNs'],opened=truth['opened'],closed=truth['closed']),
                legitimateRequestOutcomes=requests,serverExceptionCounts=exceptions,
                deliveryStatuses=statuses,readCount=len(reads),detectorExecuted=False,
                note='Integrity only; no held-out classifier evaluation, feature selection or larger-window reconstruction')
