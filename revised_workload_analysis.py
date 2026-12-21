"""Read-only old train/validation leakage audit and corrected pilot diagnostics."""
import argparse
from collections import Counter,defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics
from collection_contract import require
from prospective_collect import records,read_json,write_new
from reconstruct_prospective_windows import aggregate,validate_source,FEATURES,WINDOWS
from revised_workload_contract import manifest
from prospective_batch import Ledger

BASE=Path(__file__).resolve().parent.parent


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def stats(values):
    v=sorted(values)
    return dict(n=len(v),median=statistics.median(v) if v else None,
        p95=v[math.ceil(.95*len(v))-1] if v else None,p99=v[math.ceil(.99*len(v))-1] if v else None,
        mean=statistics.mean(v) if v else None,maximum=max(v) if v else None)


def separation(rows):
    """Descriptive in-sample diagnostics, never fitted or proposed detectors."""
    result={}
    for feature in FEATURES:
        groups=defaultdict(set)
        for r in rows:groups[float(r[feature])].add(int(r['label']))
        pos=[float(r[feature]) for r in rows if int(r['label'])==1]
        neg=[float(r[feature]) for r in rows if int(r['label'])==0]
        # One pass over sorted values checks all single thresholds, both directions.
        counts=Counter(int(r['label']) for r in rows);below=Counter();best=len(rows)
        for value in sorted(groups):
            best=min(best,below[1]+counts[0]-below[0],below[0]+counts[1]-below[1])
            for label,n in Counter(int(r['label']) for r in rows if float(r[feature])==value).items():below[label]+=n
        best=min(best,counts[0],counts[1])
        result[feature]=dict(positive=stats(pos),benign=stats(neg),
            rangeOverlap=bool(pos and neg and max(min(pos),min(neg))<=min(max(pos),max(neg))),
            sharedExactValues=sorted(set(pos)&set(neg)),distinctValues=len(groups),
            descriptiveLookupPerfect=bool(rows) and all(len(v)==1 for v in groups.values()),
            bestSingleThresholdErrors=best,
            note='Lookup perfection on unique continuous values can be memorization; no out-of-sample claim')
    return result


def leakage(output):
    raw=BASE/'prospective-v1-raw';reconstruction=BASE/'prospective-window-reconstruction-v1'
    plan=read_json(raw/'plan.json')['manifest'];specs=[r for r in plan['trials'] if r['split'] in ('train','validation')]
    require(len(specs)==45,'Expected 45 allowed trials')
    expected={};hashes={};collectors=[];accessed=set()
    for spec in specs:
        require(spec['split'] in ('train','validation'),'Held-out access blocked before path construction')
        path=raw/'prospective'/spec['trialId']/'a01';context=read_json(path/'attempt.json')
        run=path/'run';collector=records(run/'collector.jsonl')
        service=[r for r in collector if r.get('kind')=='observation' and r.get('streamId')=='service_A']
        baseline=next(r for r in collector if r.get('kind')=='initial_counter_baseline' and r.get('streamId')=='service_A')
        result=read_json(run/'integration-results.json')
        validate_source(service,baseline,context['runId'],result['measurementStartMonotonicNs'],result['measurementEndMonotonicNs'])
        truth=read_json(run/'probe-ground-truth.json') if spec['mode']!='normal' else None
        require(context['planned']==spec and context['split']==spec['split'],'Source/split mismatch')
        names=[path/'attempt.json',run/'collector.jsonl',run/'integration-results.json']+([run/'probe-ground-truth.json'] if truth else [])
        for p in names:hashes[str(p)]=sha(p)
        collectors.append(sha(run/'collector.jsonl'));accessed.add(spec['trialId'])
        for w in WINDOWS:
            rows,_=aggregate(service,spec,truth,context,w,sha(run/'collector.jsonl'))
            for r in rows:
                if r['classification_eligible']:expected[r['sample_id']]=r
    require(len(set(collectors))==45,'Identical complete raw collector files')
    counts=[];summaries={};by_width={}
    for w in WINDOWS:
        rows_by_split={}
        for split in ('train','validation'):
            p=reconstruction/f'window-{w}s'/f'{split}.csv';rows=list(csv.DictReader(p.open()));hashes[str(p)]=sha(p)
            require(all(r['split']==split and r['trial_id'] in accessed for r in rows),'Unexpected split membership')
            for r in rows:
                x=expected.pop(r['sample_id'])
                require(all(float(r[f])==x[f] for f in FEATURES),'Feature/source mismatch')
                require(int(r['label'])==x['label'] and int(r['window_start_ns'])==x['window_start_ns'] and int(r['window_end_ns'])==x['window_end_ns'],'Ground-truth label/time mismatch')
                require(int(r['feature_available_ns'])==x['feature_available_ns'],'Feature readiness mismatch')
            rows_by_split[split]=rows
            counts.append(dict(window=w,split=split,rows=len(rows),positive=sum(int(r['label']) for r in rows),
                trials=len({r['trial_id'] for r in rows})))
        require({r['trial_id'] for r in rows_by_split['train']}.isdisjoint(r['trial_id'] for r in rows_by_split['validation']),'Trial split leakage')
        train_vectors={tuple(float(r[f]) for f in FEATURES) for r in rows_by_split['train']}
        validation=rows_by_split['validation']
        summaries[str(w)]=dict(train=separation(rows_by_split['train']),validation=separation(validation),
            validationRowsWithTrainingFeatureVector=sum(tuple(float(r[f]) for f in FEATURES) in train_vectors for r in validation),
            oldCountRuleErrors=sum(int(float(r['incomplete_http_requests'])>0 and float(r['incomplete_http_requests'])!=4)!=int(r['label']) for r in validation),
            duplicateInterpretation='Same feature vectors across independent trials can arise from routine/zero traffic; do not imply copied raw records')
        by_width[w]=rows_by_split
    require(not expected,'Unmatched reconstructed rows')
    require(all(sha(Path(p))==h for p,h in hashes.items()),'Frozen inputs changed during audit')
    report=dict(status='PASS',scope='Old prospective train/validation only; no held-out observation files opened',
        rawTrials=45,trainTrials=30,validationTrials=15,uniqueCollectorHashes=len(set(collectors)),
        features=FEATURES,metadataExcludedFromModelInputs=True,sourceRecomputed=True,
        counts=counts,diagnostics=summaries,inputSha256=hashes,
        conclusion='No detected source/label/time/split inconsistency. Shortcut separability is not literal label leakage.',
        limitation='Does not independently refit historical models or re-audit root-protected old held-out raw records')
    write_new(output/'prior-train-validation-leakage-audit.json',report)
    print(json.dumps(dict(status=report['status'],rawTrials=45,counts=counts),indent=2))


def phase_requests(rows,start,end):
    starts=[r for r in rows if start<=r['startMonotonicNs']<end]
    outcomes=Counter(r['outcome'] for r in starts)
    completed=sum(start<=r['endMonotonicNs']<end and r['outcome']=='ok' for r in rows)
    seconds=(end-start)/1e9
    return dict(seconds=seconds,requests=len(starts),outcomes=dict(outcomes),
        successRate=outcomes['ok']/len(starts) if starts else None,
        timeoutRate=outcomes['timeout']/len(starts) if starts else None,
        connectionErrorRate=outcomes['connection_failure']/len(starts) if starts else None,
        responseErrorRate=outcomes['response_failure']/len(starts) if starts else None,
        successfulResponseThroughputPerSecond=completed/seconds if seconds else None,
        statusCodes=dict(Counter(str(r['httpStatus']) for r in starts)),
        elapsedSeconds=stats([(r['endMonotonicNs']-r['startMonotonicNs'])/1e9 for r in starts]),
        crossesPhaseEnd=sum(r['endMonotonicNs']>end for r in starts),
        availabilityMeaning='Observed full-response request success, not continuous uptime')


def analyse_pilots(output):
    rows=manifest('pilot')['trials'];ledger=Ledger(output/'pilot-execution-ledger')
    finished={e['trialId']:e for e in ledger.events if e['kind'] in ('trial_finished','trial_reaudit_passed')}
    require(set(finished)=={r['trialId'] for r in rows} and all(e['valid'] for e in finished.values()),'Pilot incomplete or failed; preserve evidence')
    features=[];trials=[];counts=[];hashes={}
    for spec in rows:
        path=output/'pilot'/spec['trialId']/'a01';root=path/'run';event=finished[spec['trialId']]
        from collection_audit import tree_hashes,audit_attempt
        seal=read_json(output/'pilot-seal.json')
        require(tree_hashes(path)==event['evidenceSha256'],'Pilot evidence hash changed')
        context=read_json(path/'attempt.json')
        audit=audit_attempt(path,spec,context['provenance']['gitCommit'],sha(output/'pilot-manifest.json'))
        result=read_json(root/'integration-results.json');context=read_json(path/'attempt.json')
        service=[r for r in records(root/'collector.jsonl') if r.get('kind')=='observation' and r.get('streamId')=='service_A']
        truth=read_json(root/'probe-ground-truth.json') if spec['mode']!='normal' else None
        a,b=result['measurementStartMonotonicNs'],result['measurementEndMonotonicNs']
        onset=truth['actualStartMonotonicNs'] if truth else service[0]['observationStartMonotonicNs']+int(spec['onsetSeconds']*1e9)
        closure=truth['actualEndMonotonicNs'] if truth else onset+15*10**9
        requests=[]
        for stream in ('iot1','iot2','iot3','iot4'):
            requests.extend(r for r in records(root/(stream+'-benign.jsonl')) if a<=r['startMonotonicNs']<=r['endMonotonicNs']<=b)
        server=records(output/'monitoring'/(spec['trialId']+'-server.jsonl'))
        cpu=[100*((y['userTicks']+y['systemTicks'])-(x['userTicks']+x['systemTicks']))/x['ticksPerSecond']/((y['monotonicNs']-x['monotonicNs'])/1e9)
             for x,y in zip(server,server[1:]) if x['pid']==y['pid'] and y['monotonicNs']>x['monotonicNs']]
        for w in WINDOWS:
            groups,tail=aggregate(service,spec,truth,context,w,sha(root/'collector.jsonl'),allowed_splits=('pilot',))
            counts.append(dict(tail,trialId=spec['trialId'],window=w))
            if w in (1,6):
                for g in groups:
                    foreground=g['window_start_ns']<closure and g['window_end_ns']>onset
                    features.append(dict(trialId=spec['trialId'],category=spec['category'],window=w,
                        label=g['label'],eligible=g['classification_eligible'],foreground=foreground,
                        windowStartNs=g['window_start_ns'],windowEndNs=g['window_end_ns'],
                        sourceSequences=json.dumps(g['source_sequence_ids']),**{f:g[f] for f in FEATURES}))
        trials.append(dict(trialId=spec['trialId'],category=spec['category'],planned=spec,truth=truth,
            audit=audit,overall=phase_requests(requests,a,b),active=phase_requests(requests,onset,closure),
            warmup=phase_requests(requests,a,onset),recovery=phase_requests(requests,closure,b),
            wallSeconds=event['wallSeconds'],modelExecuted=result['modelExecuted'],modelDecisionCount=result['modelDecisionCount'],
            serverResources=dict(samples=len(server),cpuPercentOneCore=stats(cpu),
                maxRSSBytes=max((r['rssBytes'] for r in server),default=None),maxThreads=max((r['threads'] for r in server),default=None))))
        hashes.update({str(path/name):h for name,h in event['evidenceSha256'].items()})
    require(all(not r['modelExecuted'] and r['modelDecisionCount']==0 for r in trials),'Unexpected inference')
    output_audit=output/'pilot-analysis-v1';output_audit.mkdir(exist_ok=False)
    with (output_audit/'feature-evidence.csv').open('x',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(features[0]));writer.writeheader();writer.writerows(features)
    diagnostics={}
    for w in (1,6):
        selected=[r for r in features if r['window']==w and r['eligible']]
        diagnostics[str(w)]=dict(allEligible=separation(selected),
            foregroundSlowVersusAttack=separation([r for r in selected if r['foreground'] and r['category']!='normal']))
    report=dict(status='PASS',trials=trials,diagnostics=diagnostics,windowCoverage=counts,inputSha256=hashes,
        inferenceExecuted=False,classificationModelsTrained=False,
        note='Three attack trials per configured intensity; one slow control per matched count. Descriptive pilot only, no causal/power claim.',
        impactInterpretation='Configured intensity is not an established service-impact ranking. Full-response client evidence is authoritative; server completions may differ.')
    write_new(output_audit/'pilot-report.json',report)
    print('Independent pilot analysis PASS:',output_audit)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True)
    p.add_argument('--prior-leakage',action='store_true');p.add_argument('--pilots',action='store_true')
    a=p.parse_args()
    require(a.prior_leakage!=a.pilots,'Choose exactly one analysis mode')
    if a.prior_leakage:leakage(a.directory)
    else:analyse_pilots(a.directory)
