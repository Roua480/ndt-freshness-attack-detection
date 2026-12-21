"""Post-pilot completeness, matched service phases and source opportunity audit."""
import argparse,csv,json,sys,time
from pathlib import Path
from collections import Counter,defaultdict


def run(output,repo):
    sys.path.insert(0,str(repo))
    from revised_workload_contract import manifest
    from prospective_collect import records,read_json,write_new
    from revised_workload_analysis import phase_requests,stats,sha
    from reconstruct_prospective_windows import aggregate,WINDOWS
    report=read_json(output/'pilot-analysis-v1/pilot-report.json')
    require=lambda ok,msg:None if ok else (_ for _ in ()).throw(ValueError(msg))
    require(report['status']=='PASS' and len(report['trials'])==15,'Complete pilot report required')
    parse_counts=Counter();hashes={}
    # Structural completeness checks on every recorded JSON/JSONL evidence file.
    for folder in (output/'pilot',output/'monitoring',output/'pilot-execution-ledger'):
        for p in folder.rglob('*'):
            if not p.is_file():continue
            data=p.read_bytes();hashes[p.relative_to(output).as_posix()]=sha(p)
            if p.suffix=='.json':json.loads(data);parse_counts['jsonFiles']+=1
            elif p.suffix=='.jsonl':
                require(not data or data.endswith(b'\n'),'Unterminated JSONL: '+str(p))
                rows=[json.loads(line) for line in data.splitlines() if line.strip()]
                parse_counts['jsonlFiles']+=1;parse_counts['jsonlRecords']+=len(rows)
    matched=[];coverage=[];ids=set();mechanisms=[]
    for spec in manifest('pilot')['trials']:
        tid=spec['trialId'];ids.add(tid);path=output/'pilot'/tid/'a01';root=path/'run'
        context=read_json(path/'attempt.json');result=read_json(root/'integration-results.json')
        mechanisms.append({k:v for k,v in context['provenance']['sourceSha256'].items()
            if k in ('topology.py','integration.py','pipeline.py','http_telemetry.py','instrumented_http_server.py','workloads.py')})
        truth=read_json(root/'probe-ground-truth.json') if spec['mode']!='normal' else None
        source=[r for r in records(root/'collector.jsonl') if r.get('kind')=='observation' and r.get('streamId')=='service_A']
        a,b=result['measurementStartMonotonicNs'],result['measurementEndMonotonicNs']
        onset=truth['actualStartMonotonicNs'] if truth else source[0]['observationStartMonotonicNs']+spec['onsetSeconds']*10**9
        closure=truth['actualEndMonotonicNs'] if truth else onset+15*10**9
        duration=closure-onset;require(a<=onset<closure<=b,'Invalid actual workload/reference boundaries')
        requests=[]
        for stream in ('iot1','iot2','iot3','iot4'):
            requests.extend(r for r in records(root/(stream+'-benign.jsonl')) if a<=r['startMonotonicNs']<=r['endMonotonicNs']<=b)
        pbefore=phase_requests(requests,max(a,onset-duration),onset)
        pduring=phase_requests(requests,onset,closure)
        pafter=phase_requests(requests,closure,min(b,closure+duration))
        matched.append(dict(trialId=tid,category=spec['category'],repetition=int(tid[-2:]),
            referenceIsActualWorkload=truth is not None,actualPhaseSeconds=duration/1e9,
            matchedBeforeComplete=onset-duration>=a,matchedAfterComplete=closure+duration<=b,
            before=pbefore,during=pduring,after=pafter,
            latencyMedianRatioDuringToBefore=pduring['elapsedSeconds']['median']/pbefore['elapsedSeconds']['median']
                if pbefore['elapsedSeconds']['median'] and pduring['elapsedSeconds']['median'] else None,
            noServiceDisruptionAcceptanceRequirement=True))
        if spec['mode']=='attack':
            require(onset+60*10**9<=b,'Incomplete attack attribution horizon')
            by_seq={r['sequenceId']:r for r in source}
            for w in WINDOWS:
                groups,tail=aggregate(source,spec,truth,context,w,sha(root/'collector.jsonl'),allowed_splits=('pilot',))
                eligible=[g for g in groups if g['classification_eligible'] and g['label']==1]
                operational=[g for g in groups if g['label']==1 and g['feature_available_ns']<=onset+60*10**9 and any(
                    onset<=by_seq[s]['sourceStatusEndMonotonicNs']<closure and by_seq[s]['values']['incomplete_http_requests']>0
                    for s in g['source_sequence_ids'])]
                coverage.append(dict(trialId=tid,category=spec['category'],window=w,
                    eligiblePositiveWindows=len(eligible),operationalSourceEvidenceWindows=len(operational),
                    firstFeatureReadyOpportunitySeconds=(min(g['feature_available_ns'] for g in operational)-onset)/1e9 if operational else None,
                    discardedTailObservations=tail['incomplete_tail_observations'],
                    label='Offline source opportunity only; no detector or live NDT latency'))
    require(len(ids)==15 and Counter(r['category'] for r in matched)=={c:3 for c in ('normal','slow','low','medium','high')},'Pilot identity/category mismatch')
    require(all(m==mechanisms[0] for m in mechanisms),'Workload/architecture/source-feature code changed across pilots')
    summary=[]
    for cat in ('normal','slow','low','medium','high'):
        rows=[r for r in matched if r['category']==cat];requests=sum(r['during']['requests'] for r in rows)
        outcomes=Counter()
        for r in rows:outcomes.update(r['during']['outcomes'])
        summary.append(dict(category=cat,trials=3,activeRequests=requests,outcomes=dict(outcomes),
            successRate=outcomes['ok']/requests if requests else None,
            perTrialMedianSeconds=stats([r['during']['elapsedSeconds']['median'] for r in rows]),
            perTrialP95Seconds=stats([r['during']['elapsedSeconds']['p95'] for r in rows]),
            perTrialSuccessfulThroughput=stats([r['during']['successfulResponseThroughputPerSecond'] for r in rows]),
            medianLatencyRatioDuringToBefore=stats([r['latencyMedianRatioDuringToBefore'] for r in rows])))
    coverage_summary=[dict(window=w,totalAttackEvents=9,
        eventsWithEligiblePositiveWindows=sum(r['eligiblePositiveWindows']>0 for r in coverage if r['window']==w),
        eventsWithZeroEligiblePositiveWindows=sum(r['eligiblePositiveWindows']==0 for r in coverage if r['window']==w),
        eventsWithOperationalSourceEvidence=sum(r['operationalSourceEvidenceWindows']>0 for r in coverage if r['window']==w)) for w in WINDOWS]
    require(all(sha(output/p)==h for p,h in hashes.items()),'Evidence changed during audit')
    write_new(output/'pilot-analysis-v1/independent-validation-supplement.json',
        dict(status='PASS',parsed=dict(parse_counts),pilotTrials=15,attackEvents=9,matchedService=matched,
             categorySummary=summary,sourceCoverage=coverage,sourceCoverageSummary=coverage_summary,inputSha256=hashes,
             modelFitting=False,heldoutObservationsOpened=False,
             originalAuditFailurePreserved=True,normalReexecuted=False,
             unchangedMechanismSha256=mechanisms[0],
             limitations='Three independent attacks per configured category; descriptive impact, no power claim or disruption assumed'))
    print(json.dumps(dict(status='PASS',parsed=dict(parse_counts),categorySummary=summary,sourceCoverage=coverage_summary),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);p.add_argument('--repository',type=Path,required=True)
    a=p.parse_args();run(a.directory,a.repository)
