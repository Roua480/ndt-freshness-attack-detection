"""Read-only independent pilot audit; no main execution or model inference."""
import argparse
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
from live_rf_w6 import MODEL_SHA,require


def stats(v):
    if not v:return dict(n=0,min=None,median=None,mean=None,max=None,p95=None)
    return dict(n=len(v),min=min(v),median=statistics.median(v),mean=statistics.mean(v),max=max(v),p95=sorted(v)[math.ceil(.95*len(v))-1])


def wilson(successes,total,z=1.959963984540054):
    if not total:return [None,None]
    p=successes/total;den=1+z*z/total;centre=(p+z*z/(2*total))/den
    half=z*math.sqrt(p*(1-p)/total+z*z/(4*total*total))/den
    return [max(0,centre-half),min(1,centre+half)]


def analyse_attempt(path,row):
    root=path/'run';result=load(path/'pilot-result.json');integration=load(root/'integration-results.json')
    require(result['valid'] and result['status']=='PASS','Pilot technical failure: '+str(path))
    evaluation=load(path/'evaluation.json')[0];require(not load(path/'evaluation.invalid.json'),'Excluded pilot')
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
        dict(runId=integration['runId'],attemptId=path.name,provenance=dict(bootId='independent-pilot-audit')),6,sha(root/'collector.jsonl'))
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
        measuredSeconds=180,wallClockSeconds=result['wallClockSeconds'],overheadSeconds=result['overheadSeconds'],topology=topology,
        horizonComplete=True,mainStatisticsExcluded=True)


def analyse(output):
    config,seal,pilot=verify_design(output);ledger=Ledger(output/'execution-ledger')
    ids={r['trialId'] for r in pilot};finished={}
    for e in ledger.events:
        if e['kind']=='trial_started':require(e['trialId'] in ids and e['startedUnixNs']>seal['frozenUnixNs'],'Unplanned main trial or execution before freeze')
        if e['kind']=='trial_finished' and e['valid']:
            require(e['trialId'] not in finished,'Duplicate valid pilot identity');finished[e['trialId']]=e
    require(set(finished)==ids,'Pilot incomplete; preserve evidence and do not launch a campaign')
    results=[];hashes={}
    for row in pilot:
        e=finished[row['trialId']];path=Path(e['evidencePath'])
        require(path.resolve().is_relative_to((output/'pilot-attempts').resolve()) and sha(path/'pilot-result.json')==e['resultSha256'],'Attempt path/result provenance mismatch')
        results.append(analyse_attempt(path,row))
        for p in path.rglob('*'):
            if p.is_file():hashes[p.relative_to(output).as_posix()]=sha(p)
    require(all(r['topology']==results[0]['topology'] for r in results),'Physical topology changed')
    mean=statistics.mean(r['wallClockSeconds'] for r in results)
    estimates={name:dict(trials=n,estimatedWallHours=n*mean/3600,with20PercentReserveHours=n*mean*1.2/3600) for name,n in [('full',200),('fallback',100)]}
    recommended='full, provided a continuous 14-hour window is reserved' if estimates['full']['with20PercentReserveHours']<=14 else 'fallback; full exceeds the predeclared 14-hour budget with reserve'
    report=dict(status='PASS',designSealSha256=sha(output/'design-seal.json'),pilotTrials=6,mainTrialsExecuted=0,results=results,
        sourceAggregateComparisons=sum(r['independentAggregateComparisons'] for r in results),allActualHorizonsComplete=True,
        meanWallSeconds=mean,totalPilotWallSeconds=sum(r['wallClockSeconds'] for r in results),runtimeEstimates=estimates,
        recommendation=recommended,selectionBasis='Runtime only; never detection outcomes',inputSha256=hashes,
        technicalFailedAttempts=sum(e['kind']=='trial_finished' and not e['valid'] for e in ledger.events),
        phasePlanningAllowanceExceeded=sum(bool(r['phase'].get('onsetPlanningAllowanceExceeded')) for r in results),
        note='Technical pilot only, one attack per treatment; no statistical synchronization-effect claim. All valid misses retained.',command=sys.argv)
    write_new(output/'pilot-independent-audit.json',report)
    print(json.dumps({k:report[k] for k in ('status','pilotTrials','mainTrialsExecuted','meanWallSeconds','runtimeEstimates','recommendation')},indent=2))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True);a=p.parse_args();analyse(a.directory.resolve())
