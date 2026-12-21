"""Independent main audit. Uses the unchanged, audited pilot evidence rules."""
import argparse
import csv
from datetime import datetime
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import sys
from sync_campaign_pilot import verify_design,records,load,sha,write_new
from prospective_batch import Ledger,audit_resources
from sync_campaign_contract import POLICY,planned_duration_requirement
from reconstruct_prospective_windows import aggregate,FEATURES
from evaluate_experiment import metrics
from live_rf_w6 import MODEL_SHA,require,contract


from sync_campaign_analysis import stats,wilson

def slow_false_alerts(decisions,truth):
    active=[d for d in decisions if truth['actualStartMonotonicNs']<=d['decisionEndMonotonicNs']<truth['actualEndMonotonicNs']]
    def summarize(rows):
        count=sum(d['prediction']==1 for d in rows)
        return dict(decisions=len(rows),falseAlerts=count,falseAlertRate=count/len(rows) if rows else None)
    return dict(fullTrial=summarize(decisions),activeSlowSession=summarize(active),
        boundary='Actual independent workload start inclusive, closure exclusive; decision completion time')

def analyse_main_attempt(path,row):
    root=path/'run';result=load(path/'trial-result.json');integration=load(root/'integration-results.json')
    require(result['valid'] and result['status']=='PASS','Main technical failure: '+str(path))
    evaluation=load(path/'evaluation.json')[0];require(not load(path/'evaluation.invalid.json'),'Excluded trial')
    origin=load(root/'timing-origin.json');a=origin['synchronizationAnchorMonotonicNs'];period=int(row['intervalSeconds']*1e9)
    require(a==integration['measurementStartMonotonicNs'] and integration['measurementEndMonotonicNs']-a==180*10**9,'Measured duration/origin mismatch')
    runtime=load(root/'runtime-manifest.json');require(runtime['monotonic_start_ns']<=a,'Topology/measurement clocks reversed')
    collector=records(root/'collector.jsonl');source=[r for r in collector if r.get('kind')=='observation' and r['streamId']=='service_A']
    require(not any(r['kind']=='collection_error' for r in collector),'Source collection error')
    source_counts=Counter(r['streamId'] for r in collector if r['kind']=='observation')
    require(all(r['runId']==integration['runId'] for r in collector),'Source run epoch mismatch')
    require(set(source_counts)=={'iot1','iot2','iot3','iot4','gw','service_A'} and dict(source_counts)==integration['samplesPerStream'],'Six-stream source counts mismatch')
    for stream in source_counts:
        s=[r for r in collector if r['kind']=='observation' and r['streamId']==stream]
        require([r['sequenceId'] for r in s]==list(range(len(s))),'Source sequence discontinuity')
        require(all(x['observationEndMonotonicNs']==y['observationStartMonotonicNs'] for x,y in zip(s,s[1:])),'Source time discontinuity')
    truth=load(root/'probe-ground-truth.json') if row['mode']!='normal' else None
    attack=truth if row['mode']=='attack' else None;by_source={r['sequenceId']:r for r in source}
    expected,tail=aggregate(source,dict(trialId=integration['runId'],split='validation',category=row['category'],mode=row['mode']),truth,
        dict(runId=integration['runId'],attemptId=path.name,provenance=dict(bootId='independent-pilot-audit')),contract()['sourceObservationCount'],sha(root/'collector.jsonl'))
    groups=[r for r in records(root/'service-aggregates.jsonl') if r['kind']=='completed_aggregate']
    require(len(groups)==len(expected),'Live/offline group count mismatch')
    for live,offline in zip(groups,expected):
        require(live['sourceSequenceIds']==offline['source_sequence_ids'] and [live['values'][f] for f in FEATURES]==[offline[f] for f in FEATURES], 'Independent exact aggregation mismatch')
        require(all(live[k]==offline[v] for k,v in dict(observationStartMonotonicNs='window_start_ns',observationEndMonotonicNs='window_end_ns',featureReadyMonotonicNs='feature_available_ns',windowDurationNs='actual_window_duration_ns').items()),'Independent group time mismatch')
    by_group={r['sequenceId']:r for r in groups};delivery=records(root/'delivery.jsonl')
    service=[r for r in delivery if r['streamId']=='service_A'];selected=[r for r in service if r['status'] in ('queued','configured_drop')]
    require(all(r['runId']==integration['runId'] for r in delivery),'Delivery run epoch mismatch')
    require(selected and all((r['scheduledOpportunityMonotonicNs']-a)%period==0 and r['selectedMonotonicNs']>=r['scheduledOpportunityMonotonicNs'] for r in selected),'Selection grid does not match recorded scheduler origin')
    c=Counter(r['status'] for r in service);accepted={r['sequenceId'] for r in service if r['status']=='accepted'}
    require(len(groups)==len(selected)+c['scheduling_superseded']+c['unscheduled_at_horizon'],'Completed/selected/skip accounting mismatch')
    require(len(selected)==c['configured_drop']+c['queued'],'Selected/drop/queue accounting mismatch')
    require(c['queued']==c['accepted']+c['obsolete_or_duplicate']+c['concurrent_change_rejected']+c['delivery_failed_or_unconfirmed']+c['write_unconfirmed']+c['cancelled_at_horizon'],'Queued publication accounting mismatch')
    require(not any(c[k] for k in ('delivery_failed_or_unconfirmed','write_unconfirmed','concurrent_change_rejected')),'Publication technical failure')
    for r in service:
        if r['status']=='accepted':require(r['releasedMonotonicNs']-r['selectedMonotonicNs']>=row['delaySeconds']*10**9,'Configured holding not applied')
    reads=[r for r in records(root/'twin-reads.jsonl') if r['streamId']=='service_A' and a<=r['readStartMonotonicNs']<=integration['measurementEndMonotonicNs']]
    require(not any(r['kind']=='twin_read_error' for r in reads),'Twin read technical failure')
    decisions=[r for r in reads if r['kind']=='twin_model_decision'];current=[];historical=[];hits=[];candidates=[];stale_fp=0
    for d in decisions:
        require(d['runId']==integration['runId'],'Decision run epoch mismatch')
        g=by_group[d['sequenceId']];require(d['modelSha256']==MODEL_SHA and d['sequenceId'] in accepted and d['values']==g['values'] and d['sourceSequenceIds']==g['sourceSequenceIds'],'Decision/source/model resolution mismatch')
        t=d['decisionEndMonotonicNs'];left,right=g['observationStartMonotonicNs'],g['observationEndMonotonicNs']
        require(a<=d['readStartMonotonicNs']<=d['readEndMonotonicNs']<=d['decisionStartMonotonicNs']<=t<=integration['measurementEndMonotonicNs'],'Decision outside measurement')
        require(t-right==d['decisionObservationAgeNs'] and d['readEndMonotonicNs']-right==d['observationAgeNs'],'Observation age mismatch')
        y=int(bool(attack and attack['actualStartMonotonicNs']<=t<attack['actualEndMonotonicNs']))
        z=int(bool(attack and left<attack['actualEndMonotonicNs'] and right>attack['actualStartMonotonicNs']))
        current.append((y,d['prediction']))
        if not(attack and left<attack['actualEndMonotonicNs']<right):historical.append((z,d['prediction']))
        if attack and z and t<=attack['actualStartMonotonicNs']+60*10**9:
            witness=any(attack['actualStartMonotonicNs']<=by_source[i]['sourceStatusEndMonotonicNs']<attack['actualEndMonotonicNs'] and by_source[i]['values']['incomplete_http_requests']>0 and by_source[i]['sourceStatusEndMonotonicNs']<=right and by_source[i]['observationEndMonotonicNs']<=right for i in g['sourceSequenceIds'])
            if witness:
                candidates.append(d)
                if d['prediction']==1:hits.append(d)
        if attack and d['prediction']==1 and t>=attack['actualEndMonotonicNs'] and z:stale_fp+=1
    require(len(decisions)==integration['modelDecisionCount'] and metrics(current)==evaluation['currentState'] and metrics(historical)==evaluation['sourceWindow'],'Independent decision metrics mismatch')
    source_opportunities=[];eligible_positive=0;phase=load(path/'actual-phase.json')
    if truth:
        planned=a+int(row['plannedOnsetOffsetSeconds']*1e9)
        require(phase['plannedOnsetMonotonicNs']==planned and phase['actualPhaseFraction']==((truth['actualStartMonotonicNs']-a)%period)/period,'Actual phase recording mismatch')
        require(max(truth['actualEndMonotonicNs'],truth['actualStartMonotonicNs']+60*10**9)<=integration['measurementEndMonotonicNs'],'Incomplete actual horizon')
        times=[r['selectedMonotonicNs'] for r in selected]
        phase.update(secondsSincePreviousActualServiceSelection=(truth['actualStartMonotonicNs']-max(t for t in times if t<=truth['actualStartMonotonicNs']))/1e9,
            secondsUntilNextActualServiceSelection=(min(t for t in times if t>=truth['actualStartMonotonicNs'])-truth['actualStartMonotonicNs'])/1e9)
    if attack:
        for g in groups:
            left,right=g['observationStartMonotonicNs'],g['observationEndMonotonicNs']
            overlap=left<attack['actualEndMonotonicNs'] and right>attack['actualStartMonotonicNs']
            eligible_positive+=int(overlap and not(left<attack['actualEndMonotonicNs']<right))
            if overlap and g['featureReadyMonotonicNs']<=attack['actualStartMonotonicNs']+60*10**9 and any(attack['actualStartMonotonicNs']<=by_source[i]['sourceStatusEndMonotonicNs']<attack['actualEndMonotonicNs'] and by_source[i]['values']['incomplete_http_requests']>0 for i in g['sourceSequenceIds']):source_opportunities.append(g['featureReadyMonotonicNs'])
        first=min(hits,key=lambda d:d['decisionEndMonotonicNs']) if hits else None
        outcome='missed' if first is None else 'active' if first['decisionEndMonotonicNs']<attack['actualEndMonotonicNs'] else 'late'
        require(evaluation['attackEvent']['outcome']==outcome and evaluation['attackEvent']['totalAttackEvents']==1,'Independent event denominator/outcome mismatch')
        delay=(first['decisionEndMonotonicNs']-attack['actualStartMonotonicNs'])/1e9 if first else None
        require(evaluation['attackEvent']['firstDetectionSeconds']==delay,'Independent event timing mismatch')
    requests=[]
    for stream in ('iot1','iot2','iot3','iot4'):
        requests.extend(r for r in records(root/(stream+'-benign.jsonl')) if a<=r['startMonotonicNs']<=r['endMonotonicNs']<=integration['measurementEndMonotonicNs'])
    http=dict(outcomes=dict(Counter(r['outcome'] for r in requests)),statusCodes=dict(Counter(str(r['httpStatus']) for r in requests)),elapsedSeconds=stats([(r['endMonotonicNs']-r['startMonotonicNs'])/1e9 for r in requests]))
    resources=audit_resources(path/'resources.jsonl',POLICY['resourceStops'])
    resource_rows=records(path/'resources.jsonl')
    gaps=[(b['monotonicNs']-a['monotonicNs'])/1e9 for a,b in zip(resource_rows,resource_rows[1:])]
    wall_gaps=[(datetime.fromisoformat(b['utc'])-datetime.fromisoformat(a['utc'])).total_seconds() for a,b in zip(resource_rows,resource_rows[1:])]
    require(all(0<=x<=30 and 0<=y<=30 and abs(x-y)<=5 for x,y in zip(gaps,wall_gaps)),
            'Execution interruption or wall/monotonic clock jump; stop and preserve evidence')
    server=(root/'benign-server.log').read_text()
    selection_to_release=[r['realizedSelectionToReleaseNs']/1e9 for r in service if r['status']=='accepted']
    published=[r['confirmedMonotonicNs'] for r in service if r['status']=='accepted']
    topology={k:runtime['plan'][k] for k in ('clients','gateway','victim','switches','links')}
    return dict(trialId=row['trialId'],category=row['category'],conditionId=row['conditionId'],planned=row,phase=phase,
        schedulerOriginMonotonicNs=a,topologyToMeasurementStartSeconds=(a-runtime['monotonic_start_ns'])/1e9,
        sourceCounts=dict(source_counts),independentAggregateComparisons=len(groups),tail=tail,
        sourcePositiveEligibleGroups=eligible_positive,sourceOperationalOpportunityGroups=len(source_opportunities),
        firstSourceOpportunitySeconds=(min(source_opportunities)-attack['actualStartMonotonicNs'])/1e9 if source_opportunities else None,
        availableOperationalDecisionOpportunities=len(candidates),staleAttackWindowFalsePositives=stale_fp,
        serviceDelivery=dict(c),acceptanceRatios=dict(acceptedPerCompleted=len(accepted)/len(groups),acceptedPerSelected=len(accepted)/len(selected),acceptedPerQueued=len(accepted)/c['queued'] if c['queued'] else None),
        realizedConfiguredLoss=c['configured_drop']/len(selected),realizedSelectionToReleaseSeconds=stats(selection_to_release),
        confirmedPublicationIntervalsSeconds=stats([(b-a)/1e9 for a,b in zip(published,published[1:])]),
        observerIntervalsSeconds=stats([(b['readStartMonotonicNs']-a['readStartMonotonicNs'])/1e9 for a,b in zip(reads,reads[1:])]),
        achievedDecisionsPerMeasuredSecond=len(decisions)/180,evaluation=evaluation,legitimateHTTP=http,resources=resources,
        knownClosureExceptions=dict(BrokenPipeError=server.count('BrokenPipeError'),ConnectionResetError=server.count('ConnectionResetError'),tracebacks=server.count('Traceback')),
        legitimateSlowFalseAlerts=slow_false_alerts(decisions,truth) if row['mode']=='legitimate-slow' else None,
        measuredSeconds=180,wallClockSeconds=result['wallClockSeconds'],overheadSeconds=result['overheadSeconds'],topology=topology,
        horizonComplete=True,mainStatisticsExcluded=False)


def summarize(results):
    """Preliminary, category-stratified summaries; the trial is the repetition."""
    summaries=[]
    for condition in sorted({r['conditionId'] for r in results}):
        for category in ('normal','slow','low','medium','high'):
            group=[r for r in results if r['conditionId']==condition and r['category']==category]
            if not group:continue
            events=[r['evaluation']['attackEvent'] for r in group if r['evaluation']['attackEvent']['totalAttackEvents']]
            active=sum(e['outcome']=='active' for e in events);late=sum(e['outcome']=='late' for e in events)
            delays=[e['firstDetectionSeconds'] for e in events if e['outcome'] in ('active','late')]
            current={k:sum(r['evaluation']['currentState'][k] for r in group) for k in ('TP','TN','FP','FN')}
            source={k:sum(r['evaluation']['sourceWindow'][k] for r in group) for k in ('TP','TN','FP','FN')}
            summaries.append(dict(conditionId=condition,category=category,trials=len(group),plannedTrials=4,
                attackEvents=len(events),active=active,late=late,missed=len(events)-active-late,
                eventRecall=(active+late)/len(events) if events else None,
                descriptiveEventRecallWilson=wilson(active+late,len(events)),
                conditionalLiveDelaySeconds=stats(delays),detectedDelayN=len(delays),
                meanDecisionAgeAcrossTrials=stats([r['evaluation']['decisionAgeSeconds']['mean'] for r in group if r['evaluation']['decisionAgeSeconds']['mean'] is not None]),
                availabilityAcrossTrials=stats([r['evaluation']['availability'] for r in group]),
                currentStatePooledConfusion=current,sourceWindowPooledConfusion=source,
                currentStateF1AcrossTrials=stats([r['evaluation']['currentState']['F1'] for r in group if r['evaluation']['currentState']['F1'] is not None]),
                currentStateFPRAcrossTrials=stats([r['evaluation']['currentState']['FPR'] for r in group if r['evaluation']['currentState']['FPR'] is not None]),
                acceptedAllStreamJSONBytes=sum(r['evaluation']['acceptedAllStreamPayloadBytes'] for r in group),
                wallSeconds=stats([r['wallClockSeconds'] for r in group]),
                poolingNote='Category-stratified; pooled confusion is descriptive, repeated reads are not independent trials'))
    return summaries


def audit_campaign(output):
    from sync_campaign_main import verify_execution,state
    config,seal,rows,auth=verify_execution(output)
    ledger=Ledger(output/'execution-ledger');s=state(ledger.events,rows)
    results=[];errors=[];hashes={};attempt_paths=set()
    audited={e['trialId']:e for e in ledger.events if e['kind']=='trial_audited'}
    for row in rows:
        event=s['done'].get(row['trialId'])
        if not event or not event['valid']:continue
        path=Path(event['evidencePath']);attempt_paths.add(path.resolve())
        try:
            require(path.resolve().is_relative_to((output/'main-attempts').resolve()),'Attempt escaped output directory')
            require(sha(path/'trial-result.json')==event['resultSha256'],'Trial result checksum mismatch')
            plan=load(path/'attempt.json')
            require(plan['planned']==row and plan['sourceRevision']==auth['executionRevision'] and plan['runId']==row['trialId']+'-'+event['attemptId'],'Attempt provenance mismatch')
            require(plan['designSealSha256']==auth['designSealSha256'],'Design seal mismatch')
            for p in path.rglob('*'):
                if p.is_file():hashes[p.relative_to(output).as_posix()]=sha(p)
            independent=analyse_main_attempt(path,row)
            require(row['trialId'] in audited and sha(path/'independent-trial-audit.json')==audited[row['trialId']]['auditSha256'],'Independent checkpoint missing/modified')
            require(independent==load(path/'independent-trial-audit.json'),'Independent replay differs')
            results.append(independent)
        except Exception as exc:errors.append(dict(trialId=row['trialId'],error=type(exc).__name__+': '+str(exc)))
    actual_attempts={p.resolve() for p in (output/'main-attempts').glob('*/*') if p.is_dir()}
    recorded={Path(e['evidencePath']).resolve() for e in s['starts'].values()}
    if actual_attempts!=recorded:errors.append(dict(error='Unrecorded or missing attempt directories'))
    require(len({r['topology'].__repr__() for r in results})<=1,'Topology varied across accepted trials')
    counts=dict(planned=200,attempted=len(s['starts']),valid=len(results),invalid=len(s['invalid'])+len(errors),
                incomplete=len(s['incomplete']),unattempted=200-len(s['starts']))
    final_status='PASS' if len(results)==200 and not errors and not s['invalid'] and not s['incomplete'] else 'INCOMPLETE' if not errors and not s['invalid'] else 'FAILED'
    target=output/'audits';target.mkdir(exist_ok=True)
    audit_dir=target/f'a{len(list(target.iterdir()))+1:02}';audit_dir.mkdir(exist_ok=False)
    report=dict(schema='sync-main-independent-audit-v1',status=final_status,counts=counts,
        plannedConditionCategoryCounts={c:{k:sum(r['conditionId']==c and r['category']==k for r in rows) for k in ('normal','slow','low','medium','high')} for c in sorted({r['conditionId'] for r in rows})},
        observedCategoryCounts=dict(Counter(r['category'] for r in results)),errors=errors,
        executionRevision=auth['executionRevision'],designSealSha256=auth['designSealSha256'],modelSha256=MODEL_SHA,
        results=results,perConditionCategory=summarize(results),inputSha256=hashes,
        totalTrialWallSeconds=sum(e['wallClockSeconds'] for e in s['done'].values()),
        note='All actual attack events retained; pilots excluded; incomplete full plan is not redefined as fallback',
        limitations='Four repetitions per category/condition; shared VM, correlated reads; delays conditional on detected events')
    write_new(audit_dir/'independent-audit.json',report,True)
    write_new(audit_dir/'per-condition-category.json',report['perConditionCategory'],True)
    with (audit_dir/'per-trial.csv').open('x',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['trialId','conditionId','category','wallSeconds','event','liveDelaySeconds','decisions','availability','meanDecisionAgeSeconds','acceptedJSONBytes'])
        writer.writeheader()
        for r in results:
            e=r['evaluation'];writer.writerow(dict(trialId=r['trialId'],conditionId=r['conditionId'],category=r['category'],
                wallSeconds=r['wallClockSeconds'],event=e['attackEvent']['outcome'],liveDelaySeconds=e['attackEvent'].get('firstDetectionSeconds'),
                decisions=e['decisions'],availability=e['availability'],meanDecisionAgeSeconds=e['decisionAgeSeconds']['mean'],acceptedJSONBytes=e['acceptedAllStreamPayloadBytes']))
    ledger.append('campaign_audited',status=final_status,reportPath=str(audit_dir/'independent-audit.json'),reportSha256=sha(audit_dir/'independent-audit.json'))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True);args=p.parse_args()
    r=audit_campaign(args.directory.resolve());print(json.dumps(dict(status=r['status'],counts=r['counts']),indent=2))


