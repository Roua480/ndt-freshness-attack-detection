"""W6 live decision-time and operational event evaluation; logs remain read-only."""
from collections import Counter
import json
import math
import statistics
from live_rf_w6 import FEATURES,MODEL_SHA,contract,validate_aggregate,ServiceAggregator,require

NS=10**9


def records(p):return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
def load(p):return json.loads(p.read_text())
def ratio(a,b):return a/b if b else None
def active(t,attack):return int(bool(attack and attack[0]<=t<attack[1]))
def overlap(s,attack):return bool(attack and s['observationStartMonotonicNs']<attack[1] and s['observationEndMonotonicNs']>attack[0])


def score(pairs):
    c=Counter(pairs);tn,fp,fn,tp=[c[k] for k in ((0,0),(0,1),(1,0),(1,1))]
    return dict(TN=tn,FP=fp,FN=fn,TP=tp,precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),F1=ratio(2*tp,2*tp+fp+fn),FPR=ratio(fp,fp+tn))


def summarize_age(values):
    return dict(mean=statistics.mean(values) if values else None,max=max(values) if values else None,
                p95=sorted(values)[math.ceil(.95*len(values))-1] if values else None)


def attributable(snapshot,source,attack):
    return bool(overlap(snapshot,attack) and any(attack[0]<=source[i]['sourceStatusEndMonotonicNs']<attack[1]
        and source[i]['values']['incomplete_http_requests']>0
        and source[i]['sourceStatusEndMonotonicNs']<=snapshot['observationEndMonotonicNs']
        and source[i]['observationEndMonotonicNs']<=snapshot['observationEndMonotonicNs'] for i in snapshot['sourceSequenceIds']))


def event(attack,decisions,aggregates,source,eligible_only=False):
    if attack is None:return dict(outcome='not_applicable',totalAttackEvents=0,detectedAttackEvents=0,firstDetectionSeconds=None)
    start,end=attack;deadline=start+60*NS
    def evidence(s):return overlap(s,attack) if eligible_only else attributable(s,source,attack)
    candidates=[(d,s) for d,s in decisions if evidence(s) and d['decisionEndMonotonicNs']<=deadline
                and (not eligible_only or not(s['observationStartMonotonicNs']<end<s['observationEndMonotonicNs']))]
    hits=[(d,s) for d,s in candidates if d['prediction']==1]
    first=min(hits,key=lambda p:(p[0]['decisionEndMonotonicNs'],p[1]['sequenceId'])) if hits else None
    covered=[s for s in aggregates.values() if evidence(s) and s['featureReadyMonotonicNs']<=deadline
             and (not eligible_only or not(s['observationStartMonotonicNs']<end<s['observationEndMonotonicNs']))]
    reason=None
    if not first:
        reason='source_window_coverage' if not covered else 'no_usable_attributable_twin_decision' if not candidates else 'classifier_miss_on_available_twin'
    return dict(totalAttackEvents=1,detectedAttackEvents=int(bool(first)),sourceCovered=bool(covered),
        availableAttributableDecisions=len(candidates),outcome='missed' if not first else 'active' if first[0]['decisionEndMonotonicNs']<end else 'late',
        firstDetectionSeconds=(first[0]['decisionEndMonotonicNs']-start)/NS if first else None,
        firstDetectionDecisionEndMonotonicNs=first[0]['decisionEndMonotonicNs'] if first else None,
        firstDetectionAggregateId=first[1]['aggregateId'] if first else None,
        sourceFeatureReadyOpportunitySeconds=(first[1]['featureReadyMonotonicNs']-start)/NS if first else None,
        missReason=reason,horizonEndMonotonicNs=deadline,
        completedAggregateHorizonComplete=max((s['featureReadyMonotonicNs'] for s in aggregates.values()),default=0)>=deadline)


def evaluate(root,model=None):
    manifest=load(root/'integration-manifest.json');result=load(root/'integration-results.json');meta=load(root/'dataset-trial.json')
    require(manifest['primaryDetectorContract']==contract(),'Primary detector manifest mismatch')
    run=manifest['runId'];require(run==result['runId']==meta['trialId'],'Trial/run mismatch')
    require(manifest['randomForestEnabled'] and result['detectorInitialized'],'Primary detector not initialized')
    require(result['integrationPassed'] and not result['invalidTrialReasons'] and not result['collectionErrors'] and not result['workerErrors'],'Technical trial failure')
    start,end=result['measurementStartMonotonicNs'],result['measurementEndMonotonicNs'];require(start<end,'Invalid measured bounds')
    attack=None
    if meta['mode']=='attack':
        truth=load(root/'probe-ground-truth.json');require(truth==meta['attackGroundTruth'],'Independent ground truth mismatch')
        attack=(truth['actualStartMonotonicNs'],truth['actualEndMonotonicNs'])
        require(start<=attack[0]<attack[1]<=end and attack[0]+60*NS<=end,'Incomplete attack attribution horizon')
    source_list=[r for r in records(root/'collector.jsonl') if r.get('kind')=='observation' and r['streamId']=='service_A']
    source={r['sequenceId']:r for r in source_list};require(len(source)==len(source_list),'Duplicate raw source')
    replay=ServiceAggregator(run);expected=[]
    for s in source_list:
        require(start<=s['observationStartMonotonicNs']<s['observationEndMonotonicNs']<=end,'Source outside measurement')
        a=replay.offer(s)
        if a:expected.append(a)
    saved=[r for r in records(root/'service-aggregates.jsonl') if r['kind']=='completed_aggregate']
    require(len(saved)==len(expected)>0,'Aggregate count mismatch')
    for s,e in zip(saved,expected):require({k:s[k] for k in e}==e,'Offline/live aggregate mismatch')
    aggregates={s['sequenceId']:s for s in saved}
    delivery=records(root/'delivery.jsonl');service=[r for r in delivery if r['streamId']=='service_A']
    require(all(r['runId']==run and r['sequenceId'] in aggregates for r in service),'Unknown delivery source')
    accepted={r['sequenceId']:r for r in service if r['status']=='accepted'}
    require(not any(r['status'] in ('delivery_failed_or_unconfirmed','write_unconfirmed','concurrent_change_rejected') for r in delivery),'Delivery technical failure')
    selected={r['sequenceId'] for r in service if r['status'] in ('queued','configured_drop')}
    terminal={r['sequenceId'] for r in service if r['status'] not in ('queued',)}
    require(terminal==set(aggregates),'Completed aggregate not accounted for by delivery/scheduling')
    for r in accepted.values():
        s=aggregates[r['sequenceId']]
        require(r['aggregateId']==s['aggregateId'] and r['sourceSequenceIds']==s['sourceSequenceIds'],'Delivery aggregate mismatch')
        require(s['featureReadyMonotonicNs']<=s['aggregateCompletedMonotonicNs']<=r['selectedMonotonicNs']<=r['releasedMonotonicNs']<=r['ingestionSentMonotonicNs']<=r['acknowledgedMonotonicNs']<=r['confirmedMonotonicNs'],'Invalid publication timestamps')
    reads=[r for r in records(root/'twin-reads.jsonl') if r['streamId']=='service_A' and start<=r['readStartMonotonicNs']<=end]
    require(reads and all(r['runId']==run for r in reads),'Missing/mixed twin reads')
    require(not any(r['kind']=='twin_read_error' for r in reads),'Unexpected twin read error')
    pairs=[];historical=[];decisions=[];ages=[];read_ages=[];unavailable=Counter();repeated=0
    trace_keys=('aggregateId','sourceSequenceIds','observationStartMonotonicNs','observationEndMonotonicNs',
                'featureReadyMonotonicNs','schemaId','nominalWindowSeconds','sourceObservationCount','featureNames','featureUnits','values','aggregateCompletedMonotonicNs')
    for r in reads:
        if r['kind']!='twin_model_decision':unavailable[r.get('detectorStatus',r['kind'])]+=1;continue
        seq=r['sequenceId'];require(seq in aggregates and seq in accepted,'Decision source not collected/accepted')
        s=aggregates[seq];require(all(r.get(k)==s[k] for k in trace_keys),'Decision does not resolve to actual read aggregate')
        require(r.get('modelSha256')==MODEL_SHA,'Decision model mismatch')
        t=r['decisionEndMonotonicNs'];require(start<=r['readStartMonotonicNs']<=r['readEndMonotonicNs']<=r['decisionStartMonotonicNs']<=t<=end,'Decision outside measured bounds/order')
        require(s['featureReadyMonotonicNs']<=r['readEndMonotonicNs'] and accepted[seq]['ingestionSentMonotonicNs']<=r['readEndMonotonicNs'],'Future/unpublished decision evidence')
        b=s['observationEndMonotonicNs'];require(r['decisionObservationAgeNs']==t-b and r['observationAgeNs']==r['readEndMonotonicNs']-b,'Observation age mismatch')
        require(r['inferenceDurationNs']==t-r['decisionStartMonotonicNs'],'Inference time mismatch')
        require(r['prediction'] in (0,1),'Invalid prediction')
        pairs.append((active(t,attack),r['prediction']));decisions.append((r,s));ages.append((t-b)/NS);read_ages.append(r['observationAgeNs']/NS)
        repeated+=int(r.get('repeatedObservation',False))
        if not(attack and s['observationStartMonotonicNs']<attack[1]<b):historical.append((int(overlap(s,attack)),r['prediction']))
    require(len(decisions)==result['modelDecisionCount'],'Logged model decision count mismatch')
    require(bool(decisions)==result['modelExecuted'],'Model execution flag mismatch')
    require(decisions or result.get('noInferenceDueToConfiguredUnavailability'),'No inference unexplained by configured unavailability')
    c=Counter(r['status'] for r in service)
    output=dict(runId=run,mode=meta['mode'],config=manifest['config'],modelSha256=MODEL_SHA,
        currentState=score(pairs),sourceWindow=score(historical),sourceWindowExcludedClosureDecisions=len(pairs)-len(historical),
        attackEvent=event(attack,decisions,aggregates,source),classificationEligibleAttackEvent=event(attack,decisions,aggregates,source,True),
        serviceReadAttempts=len(reads),decisions=len(decisions),repeatedSnapshotDecisions=repeated,availability=ratio(len(decisions),len(reads)),unavailableReadOutcomes=dict(unavailable),
        decisionAgeSeconds=summarize_age(ages),readAgeSeconds=summarize_age(read_ages),
        completedServiceAggregates=len(aggregates),sourceServiceObservations=len(source),discardedIncompleteSourceObservations=len(replay.pending),
        selectedServiceAggregates=len(selected),acceptedServiceAggregates=len(accepted),serviceDelivery=dict(c),
        acceptedPerCompletedAggregate=ratio(len(accepted),len(aggregates)),acceptedPerSelectedAggregate=ratio(len(accepted),len(selected)),
        realizedConfiguredLoss=ratio(c['configured_drop'],c['configured_drop']+c['queued']),
        acceptedServicePayloadBytes=sum(r.get('jsonPayloadBytes',0) for r in service if r['status']=='accepted'),
        acceptedAllStreamPayloadBytes=sum(r.get('jsonPayloadBytes',0) for r in delivery if r['status']=='accepted'),
        payloadMetric='Accepted JSON payload volume; not total network bandwidth',
        elapsedSeconds=result['elapsedMonotonicNs']/NS,
        timing='Actual live NDT detection latency uses decision completion; source-feature-ready opportunity is a separate offline lower-stage timestamp')
    if model is not None:
        import pandas as pd
        eligible=[s for s in saved if not(attack and s['observationStartMonotonicNs']<attack[1]<s['observationEndMonotonicNs'])]
        p=model.predict(pd.DataFrame([{f:s['values'][f] for f in FEATURES} for s in eligible],columns=FEATURES))
        output['freshCollectorReference']=score([(int(overlap(s,attack)),int(q)) for s,q in zip(eligible,p)])
    return output
