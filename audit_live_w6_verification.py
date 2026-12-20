"""Independent read-only audit of the four fixed controlled live checks."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics
import sys
from live_rf_w6 import FEATURES,MODEL_SHA,require
from reconstruct_prospective_windows import aggregate
from evaluate_experiment import metrics


def load(p):return json.loads(p.read_text())
def records(p):
    data=p.read_bytes();require(not data or data.endswith(b'\n'),'Truncated JSONL: '+str(p))
    return [json.loads(line) for line in data.splitlines() if line.strip()]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def audit(root,output):
    require(not output.exists(),'Audit output must be new')
    results=[];hashes={};topologies=[];streams=('iot1','iot2','iot3','iot4','gw','service_A')
    for case in ('normal','slow','attack','impaired'):
        path=root/case;run=path/'run';runner=load(path/'verification-result.json');plan=load(path/'verification-plan.json')
        require(runner['status']=='PASS','Controlled trial not successful: '+case)
        summary=load(path/'evaluation.json');require(len(summary)==1 and not load(path/'evaluation.invalid.json'),'Evaluator inclusion failed')
        evaluation=summary[0];integration=load(run/'integration-results.json');manifest=load(run/'integration-manifest.json')
        require(integration['integrationPassed'] and integration['detectorInitialized'] and not integration['invalidTrialReasons'],'Integration invalid')
        collector=records(run/'collector.jsonl');delivery=records(run/'delivery.jsonl');reads=records(run/'twin-reads.jsonl')
        require(not any(r['kind']=='collection_error' for r in collector),'Collection error')
        require(not any(r['kind']=='twin_read_error' for r in reads),'Twin read error')
        require(not integration['workerErrors'],'Worker/cleanup failure')
        run_id=integration['runId'];counts={}
        for stream in streams:
            rows=[r for r in collector if r['kind']=='observation' and r['streamId']==stream]
            require(rows and all(r['runId']==run_id for r in rows),'Missing/mixed source stream')
            require([r['sequenceId'] for r in rows]==list(range(len(rows))),'Source sequence gap')
            require(all(a['observationEndMonotonicNs']==b['observationStartMonotonicNs'] for a,b in zip(rows,rows[1:])),'Source time gap')
            counts[stream]=len(rows)
        require(counts==integration['samplesPerStream'],'Source counts mismatch')
        source=[r for r in collector if r['kind']=='observation' and r['streamId']=='service_A']
        truth=load(run/'probe-ground-truth.json') if case!='normal' else None
        mode=plan['approvedPilot']['mode'];attack=truth if mode=='attack' else None
        frozen,tail=aggregate(source,dict(trialId=run_id,split='validation',category=case,mode=mode),truth,
            dict(attemptId='a01',runId=run_id,provenance=dict(bootId='live-audit')),6,sha(run/'collector.jsonl'))
        groups=[r for r in records(run/'service-aggregates.jsonl') if r['kind']=='completed_aggregate']
        require(len(groups)==len(frozen),'Independent aggregation count mismatch')
        for actual,expected in zip(groups,frozen):
            require([actual['values'][f] for f in FEATURES]==[expected[f] for f in FEATURES],'Independent feature mismatch')
            require(actual['sourceSequenceIds']==expected['source_sequence_ids'] and actual['featureReadyMonotonicNs']==expected['feature_available_ns']
                and actual['observationStartMonotonicNs']==expected['window_start_ns'] and actual['observationEndMonotonicNs']==expected['window_end_ns'],'Independent aggregate grouping/timing mismatch')
        by_seq={g['sequenceId']:g for g in groups};by_source={s['sequenceId']:s for s in source}
        decisions=[r for r in reads if r['kind']=='twin_model_decision']
        require(len(decisions)==integration['modelDecisionCount'] and bool(decisions)==integration['modelExecuted'],'Inference execution count mismatch')
        accepted={(r['streamId'],r['sequenceId']) for r in delivery if r['status']=='accepted'}
        current=[];historical=[];hits=[];previous=None;repeated=0
        for d in decisions:
            require(d['modelSha256']==MODEL_SHA and d['streamId']=='service_A' and d['runId']==run_id,'Wrong detector model/source')
            g=by_seq[d['sequenceId']];require((d['streamId'],d['sequenceId']) in accepted,'Unaccepted inference source')
            require(d['sourceSequenceIds']==g['sourceSequenceIds'] and d['values']==g['values'],'Wrong decision aggregate')
            t=d['decisionEndMonotonicNs'];end=g['observationEndMonotonicNs'];start=g['observationStartMonotonicNs']
            require(integration['measurementStartMonotonicNs']<=d['readStartMonotonicNs']<=d['readEndMonotonicNs']<=d['decisionStartMonotonicNs']<=t<=integration['measurementEndMonotonicNs'],'Decision outside measurement/order')
            require(t-end==d['decisionObservationAgeNs'] and d['readEndMonotonicNs']-end==d['observationAgeNs'],'Freshness age mismatch')
            y=int(bool(attack and attack['actualStartMonotonicNs']<=t<attack['actualEndMonotonicNs']))
            z=int(bool(attack and start<attack['actualEndMonotonicNs'] and end>attack['actualStartMonotonicNs']))
            current.append((y,d['prediction']))
            if not(attack and start<attack['actualEndMonotonicNs']<end):historical.append((z,d['prediction']))
            repeated+=int(previous==d['sequenceId']);previous=d['sequenceId']
            if attack and d['prediction']==1 and z and t<=attack['actualStartMonotonicNs']+60*10**9:
                witness=any(attack['actualStartMonotonicNs']<=by_source[i]['sourceStatusEndMonotonicNs']<attack['actualEndMonotonicNs']
                    and by_source[i]['values']['incomplete_http_requests']>0 and by_source[i]['sourceStatusEndMonotonicNs']<=end
                    and by_source[i]['observationEndMonotonicNs']<=end for i in g['sourceSequenceIds'])
                if witness:hits.append((t,g['aggregateId']))
        require(metrics(current)==evaluation['currentState'] and metrics(historical)==evaluation['sourceWindow'],'Independent classification mismatch')
        if attack:
            first=min(hits) if hits else None
            expected_outcome='missed' if not first else 'active' if first[0]<attack['actualEndMonotonicNs'] else 'late'
            e=evaluation['attackEvent'];require(e['outcome']==expected_outcome,'Independent event mismatch')
            delay=(first[0]-attack['actualStartMonotonicNs'])/1e9 if first else None
            require(e['firstDetectionSeconds']==delay and e['totalAttackEvents']==1,'Independent delay/denominator mismatch')
        else:require(evaluation['attackEvent']['outcome']=='not_applicable','Unexpected attack event')
        statuses=Counter(r['status'] for r in delivery if r['streamId']=='service_A')
        require(statuses['configured_drop']==evaluation['serviceDelivery'].get('configured_drop',0),'Drop count mismatch')
        require(sum(r.get('jsonPayloadBytes',0) for r in delivery if r['status']=='accepted')==evaluation['acceptedAllStreamPayloadBytes'],'All-stream accepted JSON volume mismatch')
        requests=[]
        for stream in streams[:4]:requests.extend(records(run/(stream+'-benign.jsonl')))
        elapsed=[(r['endMonotonicNs']-r['startMonotonicNs'])/1e9 for r in requests]
        require(all(x>=0 for x in elapsed),'Invalid request duration')
        server=(run/'benign-server.log').read_text()
        runtime=load(run/'runtime-manifest.json');topologies.append({k:runtime['plan'][k] for k in ('clients','gateway','victim','switches','links')})
        vm= (path/'vmstat.log').read_text().splitlines();numeric=[line.split() for line in vm if line.split() and line.split()[0].isdigit()]
        poll=sorted(r['readStartMonotonicNs'] for r in reads if r['streamId']=='service_A')
        poll_intervals=[(b-a)/1e9 for a,b in zip(poll,poll[1:])]
        published=sorted((r for r in delivery if r['streamId']=='service_A' and r['status']=='accepted'),key=lambda r:r['selectedMonotonicNs'])
        publication_intervals=[(b['selectedMonotonicNs']-a['selectedMonotonicNs'])/1e9 for a,b in zip(published,published[1:])]
        holding=[r['realizedSelectionToReleaseNs']/1e9 for r in published]
        def times(values):return dict(min=min(values),median=statistics.median(values),max=max(values)) if values else None
        resource=dict(samples=len(numeric),cpuIdleMeanPercent=statistics.mean(float(r[14]) for r in numeric[1:]) if len(numeric)>1 else None,
                      cpuWaitMaxPercent=max(float(r[15]) for r in numeric[1:]) if len(numeric)>1 else None,
                      swapInMax=max(int(r[6]) for r in numeric[1:]) if len(numeric)>1 else None,
                      swapOutMax=max(int(r[7]) for r in numeric[1:]) if len(numeric)>1 else None)
        results.append(dict(case=case,status='PASS',trialId=run_id,sourceCounts=counts,sourceRevision=plan['sourceRevision'],
            aggregateComparisons=len(groups),completedAggregates=len(groups),discardedTailSources=tail['incomplete_tail_observations'],
            actualWindowSeconds=dict(min=min(g['windowDurationNs'] for g in groups)/1e9,max=max(g['windowDurationNs'] for g in groups)/1e9),
            acceptedUpdatesPerStream=dict(Counter(r['streamId'] for r in delivery if r['status']=='accepted')),
            observedVersions=integration['observedTwinVersionsPerStream'],decisions=len(decisions),repeatedDecisions=repeated,
            serviceDelivery=dict(statuses),evaluation=evaluation,wallClockSeconds=runner['wallClockSeconds'],
            orchestrationAndCleanupOverheadSeconds=runner['orchestrationAndCleanupOverheadSeconds'],
            requestOutcomes=dict(Counter(r['outcome'] for r in requests)),httpStatusCounts=dict(Counter(str(r['httpStatus']) for r in requests)),
            requestElapsedSeconds=dict(mean=statistics.mean(elapsed),p95=sorted(elapsed)[__import__('math').ceil(.95*len(elapsed))-1],max=max(elapsed)),
            serverExceptions=dict(BrokenPipeError=server.count('BrokenPipeError'),ConnectionResetError=server.count('ConnectionResetError'),Traceback=server.count('Traceback')),
            resource=resource,resourceBefore=plan['resourceBefore'],resourceAfter=runner['resourceAfter'],
            cleanupBridgesAbsent=runner['cleanupBridgesAbsent'],representativeAggregate=groups[0],representativeDecision=decisions[0] if decisions else None))
        results[-1].update(observerReadIntervalSeconds=times(poll_intervals),acceptedSelectionIntervalSeconds=times(publication_intervals),
            realizedSelectionToReleaseSeconds=times(holding),
            firstAggregateFeatureReadyOffsetSeconds=(groups[0]['featureReadyMonotonicNs']-integration['measurementStartMonotonicNs'])/1e9,
            firstServiceSelectionOffsetSeconds=(min(r['selectedMonotonicNs'] for r in delivery if r['streamId']=='service_A' and r['status'] in ('queued','configured_drop'))-integration['measurementStartMonotonicNs'])/1e9)
        for file in path.rglob('*'):
            if file.is_file():hashes[file.relative_to(root).as_posix()]=sha(file)
    require(all(t==topologies[0] for t in topologies),'Physical topology changed across controlled cases')
    report=dict(status='PASS',trials=results,modelSha256=MODEL_SHA,independentLiveAggregateComparisons=sum(r['aggregateComparisons'] for r in results),
        sameRuntimePhysicalTopologyAcrossCases=True,impairmentIsolation='Runtime plans identical; configured delay/loss used exclusively by application DeliverySchedule. No qdisc dump or separate physical congestion experiment was performed.',
        totalTrialWallClockSeconds=sum(r['wallClockSeconds'] for r in results),input_sha256=hashes,command=sys.argv,
        limitations=['Four controlled checks, not final research results.','Synchronization phase and host resource contention affect realized timing.',
                     'Repeated inference retained.','A valid missed event is retained; no trial requires successful detection or service disruption.'])
    with output.open('x') as f:json.dump(report,f,indent=2)
    print(json.dumps(dict(status='PASS',cases=4,aggregateComparisons=report['independentLiveAggregateComparisons'],
                         totalTrialWallClockSeconds=report['totalTrialWallClockSeconds'])))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();audit(a.root,a.output)
