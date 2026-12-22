"""Milestone 29: read-only final-campaign replay and trial-level descriptive analysis."""
import os,sys,json,csv,hashlib,math,time,subprocess,statistics
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime
import numpy as np
ROOT=Path('/home/roua-hc/EECE499/eece499-rf-comparison')
BASE=ROOT.parent/'sync-campaign-lr-w1-final-v2'
OUT=ROOT.parent/'final-synchronization-analysis-v2'
sys.path.insert(0,str(ROOT))
os.environ['EECE499_CORRECTED_SELECTION']=str(ROOT.parent/'corrected-frozen-detector-v1/selection.json')
from final_sync_campaign import use_revised_200,verify,MODEL
from sync_campaign_main_audit import analyse_main_attempt
from evaluate_live_w6 import evaluate
from reconstruct_prospective_windows import digest
from live_rf_w6 import load_model,FEATURES,contract

def require(ok,msg):
    if not ok:raise ValueError(msg)
def load(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def records(p):
    raw=p.read_bytes();require(not raw or raw.endswith(b'\n'),'Truncated JSONL: '+str(p))
    return [json.loads(x) for x in raw.splitlines() if x.strip()]
def write(name,value):
    with (OUT/name).open('x') as f:json.dump(value,f,indent=2,allow_nan=False);f.write('\n')
def table(name,rows):
    if not rows:return
    keys=list(dict.fromkeys(k for row in rows for k in row))
    with (OUT/(name+'.csv')).open('x',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)
def div(a,b):return a/b if b else None
def stats(v):
    v=[float(x) for x in v if x is not None]
    if not v:return dict(n=0,mean=None,median=None,q1=None,q3=None,min=None,max=None,p95=None)
    return dict(n=len(v),mean=statistics.mean(v),median=statistics.median(v),q1=float(np.quantile(v,.25)),
        q3=float(np.quantile(v,.75)),min=min(v),max=max(v),p95=sorted(v)[math.ceil(.95*len(v))-1])
def score(counts):
    tp,tn,fp,fn=[int(counts.get(k,0)) for k in ('TP','TN','FP','FN')]
    return dict(TP=tp,TN=tn,FP=fp,FN=fn,precision=div(tp,tp+fp),recall=div(tp,tp+fn),
        F1=div(2*tp,2*tp+fp+fn),FPR=div(fp,fp+tn),accuracy=div(tp+tn,tp+tn+fp+fn))
def summarize(group):
    attacks=[r for r in group if r['mode']=='attack'];det=[r for r in attacks if r['event_outcome']!='missed']
    pooled=score({k:sum(r[k] for r in group) for k in ('TP','TN','FP','FN')})
    source=score({k:sum(r['source_'+k] for r in group) for k in ('TP','TN','FP','FN')})
    s=dict(trials=len(group),attack_events=len(attacks),detected=len(det),active=sum(r['event_outcome']=='active' for r in attacks),
        late=sum(r['event_outcome']=='late' for r in attacks),missed=len(attacks)-len(det),event_recall=div(len(det),len(attacks)),
        pooled_decision_metrics=pooled,source_window_pooled_metrics=source,
        delay_seconds=stats([r['live_latency_s'] for r in det]),age_mean_seconds=stats([r['age_mean_s'] for r in group]),
        age_p95_seconds=stats([r['age_p95_s'] for r in group]),availability=stats([r['decision_availability'] for r in group]),
        valid_twin_availability=stats([r['valid_twin_availability'] for r in group]),
        realized_loss=div(sum(r['configured_drops'] for r in group),sum(r['selected'] for r in group)),
        accepted_per_selected=div(sum(r['accepted'] for r in group),sum(r['selected'] for r in group)),
        holding_seconds=stats([r['selection_release_mean_s'] for r in group]),
        publication_interval_seconds=stats([r['publication_interval_mean_s'] for r in group]))
    from sync_campaign_analysis import wilson
    s['descriptive_event_recall_wilson']=wilson(len(det),len(attacks))
    s['trial_level_metrics']={k:stats([r[k] for r in group]) for k in ('precision','recall','F1','FPR')}
    return s

def run():
    require(not (OUT/'final-audit.json').exists(),'New final-analysis output required')
    # Deny writes to experimental evidence, deployed code, models and historical artifacts.
    def guard(event,args):
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0])).resolve();mode=args[1];flags=args[2]
            writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
            if writing and p.is_relative_to(ROOT.parent) and not p.is_relative_to(OUT):raise PermissionError('Analysis write outside new output')
    sys.addaudithook(guard)
    started=time.monotonic();use_revised_200();m,seal,plan=verify();model=load_model()
    require(model[-1].get_params()['C']==.1 and list(model.feature_names_in_)==FEATURES,'Frozen LR contract')
    require(contract()['sourceObservationCount']==1 and contract()['threshold']==.5,'Window/threshold')
    require(len(plan)==200 and Counter(r['category'] for r in plan)=={c:40 for c in ('normal','slow','low','medium','high')},'Plan counts')
    require(sum(r['mode']=='attack' for r in plan)==120,'Attack count')
    for condition in {r['conditionId'] for r in plan}:
        for cat in ('normal','slow','low','medium','high'):
            cell=[r for r in plan if r['conditionId']==condition and r['category']==cat]
            require(len(cell)==4,'Cell repetitions')
            require({r['phaseFraction'] for r in cell}=={.125,.375,.625,.875},'Phase levels')
            if cat in ('low','medium','high'):require(Counter(r['holdSeconds'] for r in cell)=={6:2,15:2},'Duration balance')
    ledger=[];previous=None;session=None;attempt_sources={}
    for i,p in enumerate(sorted((BASE/'execution-ledger').glob('*.json')),1):
        env=load(p);e=env['event'];require(p.name==f'{i:06}.json' and e['previousSha256']==previous and digest(e)==env['sha256'],'Ledger chain')
        previous=env['sha256'];ledger.append(e)
        if e['kind']=='session_started':session=e['sourceRevision']
        if e['kind']=='trial_started':attempt_sources[e['trialId'],e['attemptId']]=session
    from campaign_recovery import recovery_state
    state=recovery_state(ledger,plan)
    require(len(state['valid'])==200 and not state['invalid'] and not state['incomplete'],'Campaign not complete')
    require(state['totalAttempts']==203 and state['historicalInvalidAttempts']==3,'Attempt totals')
    require([e for e in ledger if e['kind']=='campaign_finished'][-1]['status']=='COMPLETE','Terminal status')
    audited={e['trialId']:e for e in ledger if e['kind']=='trial_audited'}
    require(len(audited)==200 and set(audited)=={r['trialId'] for r in plan},'Final population')
    require(len([e for e in ledger if e['kind']=='trial_audited'])==200,'Duplicate accepted trial audit')
    reference=load(BASE/'campaign-audit-04.json');require(reference['status']=='PASS','Final campaign audit failed')
    for n,h in reference['inputSha256'].items():require(sha(BASE/n)==h,'Changed evidence '+n)
    failed=[e for e in ledger if e['kind']=='trial_finished' and not e['valid']]
    for e in failed:require(sha(Path(e['evidencePath'])/'trial-result.json')==e['resultSha256'],'Failed evidence changed')
    directories={p.resolve() for p in (BASE/'main-attempts').glob('*/*') if p.is_dir()}
    recorded={Path(e['evidencePath']).resolve() for e in ledger if e['kind']=='trial_started'}
    require(directories==recorded and len(directories)==203,'Unrecorded attempt directories')
    ref={r['trialId']:r for r in reference['trials']};results=[];full=[];event_rows=[];phase_rows=[]
    for i,row in enumerate(plan,1):
        tid=row['trialId'];a=audited[tid];path=BASE/'main-attempts'/tid/a['attemptId'];runpath=path/'run'
        require(a['attemptId']==state['replacements'].get(tid,'a01'),'Replacement mapping')
        require(sha(path/'independent-trial-audit.json')==a['auditSha256'],'Trial audit hash')
        context=load(path/'attempt.json');require(context['planned']==row and context['sourceRevision']==attempt_sources[tid,a['attemptId']],'Attempt provenance')
        actual=analyse_main_attempt(path,row)
        require(actual==load(path/'independent-trial-audit.json')==ref[tid],'Independent audit replay mismatch '+tid)
        evaluated=evaluate(runpath);require(evaluated==actual['evaluation'],'Independent evaluator mismatch')
        truth=load(runpath/'probe-ground-truth.json') if row['mode']!='normal' else None
        reads=[r for r in records(runpath/'twin-reads.jsonl') if r['streamId']=='service_A' and r['readStartMonotonicNs']<=load(runpath/'integration-results.json')['measurementEndMonotonicNs']]
        decisions=[r for r in reads if r['kind']=='twin_model_decision'];ages=[r['decisionObservationAgeNs']/1e9 for r in decisions]
        require(len(decisions)==evaluated['decisions'],'Decision denominator')
        counts=Counter((int(bool(row['mode']=='attack' and truth['actualStartMonotonicNs']<=d['decisionEndMonotonicNs']<truth['actualEndMonotonicNs'])),d['prediction']) for d in decisions)
        independent=score(dict(TN=counts[0,0],FP=counts[0,1],FN=counts[1,0],TP=counts[1,1]))
        for k in ('TN','FP','FN','TP','precision','recall','F1','FPR'):require(independent[k]==evaluated['currentState'][k],'Independent confusion mismatch')
        age=stats(ages)
        for key in ('mean','max','p95'):require(math.isclose(age[key],evaluated['decisionAgeSeconds'][key],abs_tol=1e-9),'Age recomputation')
        source=[r for r in records(runpath/'collector.jsonl') if r.get('kind')=='observation' and r['streamId']=='service_A']
        d=evaluated['serviceDelivery'];event=evaluated['attackEvent'];amendment=None
        for p in BASE.glob('recovery-amendment-*.json'):
            rec=load(p)
            if rec['replacementTrialId']==tid:amendment=p.name
        flat=dict(trial_id=tid,attempt_id=a['attemptId'],condition=row['conditionId'],category=row['category'],mode=row['mode'],
            repetition=row['repetition'],duration_s=row['holdSeconds'],interval_s=row['intervalSeconds'],delay_s=row['delaySeconds'],loss=row['loss'],
            planned_phase=row['phaseFraction'],actual_phase=actual['phase'].get('actualPhaseFraction'),
            actual_duration_s=(truth['actualEndMonotonicNs']-truth['actualStartMonotonicNs'])/1e9 if truth else None,
            requested_connections=row['connections'],opened_connections=truth.get('opened') if truth else None,
            phase_lateness_s=actual['phase'].get('onsetLatenessSeconds'),event_outcome=event['outcome'],
            detected=event.get('detectedAttackEvents',0),live_latency_s=event.get('firstDetectionSeconds'),
            source_feature_ready_delay_s=event.get('sourceFeatureReadyOpportunitySeconds'),
            source_covered=event.get('sourceCovered'),miss_reason=event.get('missReason'),
            age_mean_s=age['mean'],age_median_s=age['median'],age_p95_s=age['p95'],age_max_s=age['max'],
            read_age_mean_s=evaluated['readAgeSeconds']['mean'],decisions=len(decisions),read_attempts=evaluated['serviceReadAttempts'],
            decision_availability=evaluated['availability'],valid_twin_availability=div(sum(r.get('initialized') is True for r in reads),len(reads)),
            repeated_decisions=evaluated['repeatedSnapshotDecisions'],unavailable_decisions=len(reads)-len(decisions),
            completed=evaluated['completedServiceAggregates'],selected=evaluated['selectedServiceAggregates'],accepted=evaluated['acceptedServiceAggregates'],
            configured_drops=d.get('configured_drop',0),queued=d.get('queued',0),superseded=d.get('scheduling_superseded',0),
            unscheduled=d.get('unscheduled_at_horizon',0),cancelled=d.get('cancelled_at_horizon',0),
            realized_loss=evaluated['realizedConfiguredLoss'],accepted_per_selected=evaluated['acceptedPerSelectedAggregate'],
            selection_release_mean_s=actual['realizedSelectionToReleaseSeconds']['mean'],
            publication_interval_mean_s=actual['confirmedPublicationIntervalsSeconds']['mean'],
            observer_interval_mean_s=actual['observerIntervalsSeconds']['mean'],
            source_duration_mean_s=statistics.mean(r['windowDurationNs']/1e9 for r in source),
            source_duration_max_s=max(r['windowDurationNs']/1e9 for r in source),
            accepted_all_stream_json_bytes=evaluated['acceptedAllStreamPayloadBytes'],
            stale_attack_window_false_positives=actual['staleAttackWindowFalsePositives'],
            wall_seconds=actual['wallClockSeconds'],evidence_path=str(path),execution_revision=context['sourceRevision'],amendment=amendment,
            **independent,**{'source_'+k:v for k,v in evaluated['sourceWindow'].items()})
        if row['mode']=='legitimate-slow':
            slow=actual['legitimateSlowFalseAlerts'];flat.update(slow_active_decisions=slow['activeSlowSession']['decisions'],
                slow_active_false_alerts=slow['activeSlowSession']['falseAlerts'],slow_active_FPR=slow['activeSlowSession']['falseAlertRate'])
        results.append(flat);full.append(actual)
        if row['mode']=='attack':event_rows.append(dict(trial_id=tid,condition=row['conditionId'],category=row['category'],duration_s=row['holdSeconds'],**event))
        phase_rows.append(dict(trial_id=tid,condition=row['conditionId'],category=row['category'],planned_phase=row['phaseFraction'],
            actual_phase=flat['actual_phase'],onset_lateness_s=flat['phase_lateness_s']))
        if i%20==0:print('AUDITED',i,'/200',flush=True)
    require(len(results)==200 and sum(r['mode']=='attack' for r in results)==120,'Population')
    for n,h in reference['inputSha256'].items():require(sha(BASE/n)==h,'Evidence changed during analysis')
    audit=dict(status='PASS',planned_trials=200,valid_final_attempts=200,total_attempts=203,historical_invalid_attempts=3,
        independent_replays=200,evaluator_replays=200,attack_events=120,benign_trials=80,category_counts=dict(Counter(r['category'] for r in results)),
        conditions=10,repetitions_per_cell=4,attack_duration_counts=dict(Counter(r['duration_s'] for r in results if r['mode']=='attack')),
        replacement_mapping=state['replacements'],source_revision=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip(),
        manifest_sha256=sha(BASE/'manifest.json'),plan_ledger_sha256=sha(BASE/'main-full-ledger.jsonl'),model_sha256=MODEL,
        reference_final_audit_sha256=sha(BASE/'campaign-audit-04.json'),evidence_hashes_verified=len(reference['inputSha256']),
        evidence_unchanged=True,experimental_semantics_unchanged=True,independent_unit='trial',elapsed_seconds=time.monotonic()-started,
        failed_attempts=[dict(trial_id=e['trialId'],attempt_id=e['attemptId'],reason=e['reason']) for e in failed],
        pipeline_hashes={n:h for n,h in m['sourceSha256'].items() if n!='final_sync_campaign.py'})
    write('final-audit.json',audit);write('independently-replayed-trials.json',full);table('per-trial-results',results);table('per-event-results',event_rows);table('phase-audit',phase_rows)
    order=['B0','I2','I3','I4','D1','D2','D5','L10','L20','L30'];summaries={c:summarize([r for r in results if r['condition']==c]) for c in order}
    cond=[];fresh=[];events=[];latency=[];matrix=[]
    for c in order:
        s=summaries[c];r=next(r for r in results if r['condition']==c)
        matrix.append(dict(condition=c,interval_s=r['interval_s'],added_delay_s=r['delay_s'],configured_loss=r['loss'],trials=20,attack_events=12,normal_trials=4,slow_trials=4))
        cond.append(dict(condition=c,trials=20,**s['pooled_decision_metrics']))
        fresh.append(dict(condition=c,trials=20,age_mean_s=s['age_mean_seconds']['mean'],age_mean_q1=s['age_mean_seconds']['q1'],age_mean_q3=s['age_mean_seconds']['q3'],
            mean_trial_p95_s=s['age_p95_seconds']['mean'],decision_availability=s['availability']['mean'],valid_twin_availability=s['valid_twin_availability']['mean'],
            realized_loss=s['realized_loss'],accepted_per_selected=s['accepted_per_selected'],selection_release_mean_s=s['holding_seconds']['mean'],
            publication_interval_mean_s=s['publication_interval_seconds']['mean']))
        events.append(dict(condition=c,events=12,detected=s['detected'],active=s['active'],late=s['late'],missed=s['missed'],
            event_recall=s['event_recall'],wilson_low=s['descriptive_event_recall_wilson'][0],wilson_high=s['descriptive_event_recall_wilson'][1]))
        latency.append(dict(condition=c,detected_events=s['detected'],missed=s['missed'],**{k+'_s':v for k,v in s['delay_seconds'].items() if k!='n'}))
    table('condition-summary',cond);table('freshness-summary',fresh);table('event-detection-summary',events);table('latency-summary',latency);table('experimental-conditions',matrix)
    subgroups={}
    for name,key,values in [('attack-load-summary','category',['low','medium','high']),('attack-duration-summary','duration_s',[6,15])]:
        data=[]
        for c in order:
            for value in values:
                s=summarize([r for r in results if r['condition']==c and r['mode']=='attack' and r[key]==value])
                data.append(dict(condition=c,group=value,events=s['attack_events'],detected=s['detected'],active=s['active'],late=s['late'],missed=s['missed'],event_recall=s['event_recall'],
                    median_latency_s=s['delay_seconds']['median'],latency_q1_s=s['delay_seconds']['q1'],latency_q3_s=s['delay_seconds']['q3'],detected_latency_n=s['delay_seconds']['n'],**s['pooled_decision_metrics']))
        table(name,data);subgroups[name]=data
    benign=[]
    for c in order:
        for cat in ('normal','slow'):
            g=[r for r in results if r['condition']==c and r['category']==cat]
            active_n=sum(r.get('slow_active_decisions',0) for r in g);active_fp=sum(r.get('slow_active_false_alerts',0) for r in g)
            benign.append(dict(condition=c,category=cat,trials=4,trials_with_false_alert=sum(r['FP']>0 for r in g),
                decisions=sum(r['decisions'] for r in g),false_alerts=sum(r['FP'] for r in g),full_trial_FPR=div(sum(r['FP'] for r in g),sum(r['TN']+r['FP'] for r in g)),
                active_session_decisions=active_n if cat=='slow' else None,active_session_false_alerts=active_fp if cat=='slow' else None,
                active_session_FPR=div(active_fp,active_n) if cat=='slow' else None,active_sessions_with_false_alert=sum(r.get('slow_active_false_alerts',0)>0 for r in g) if cat=='slow' else None))
    table('benign-false-alert-summary',benign)
    baseline=[]
    for c in order[1:]:
        s=summaries[c];b=summaries['B0'];d=dict(condition=c,age_mean_change_s=s['age_mean_seconds']['mean']-b['age_mean_seconds']['mean'],
            decision_availability_change_pp=100*(s['availability']['mean']-b['availability']['mean']),event_recall_change_pp=100*(s['event_recall']-b['event_recall']),
            median_conditional_latency_change_s=s['delay_seconds']['median']-b['delay_seconds']['median'] if s['detected'] and b['detected'] else None)
        d.update({k+'_change_pp':100*(s['pooled_decision_metrics'][k]-b['pooled_decision_metrics'][k]) for k in ('precision','recall','F1','FPR')})
        baseline.append(d)
    table('baseline-relative-summary',baseline)
    from scipy.stats import spearmanr
    attack=[r for r in results if r['mode']=='attack'];hit=[r for r in attack if r['live_latency_s'] is not None]
    rho=float(spearmanr([r['age_mean_s'] for r in hit],[r['live_latency_s'] for r in hit]).statistic)
    write('consolidated-results.json',dict(audit=audit,condition_order=order,conditions=summaries,
        attack_load=subgroups['attack-load-summary'],attack_duration=subgroups['attack-duration-summary'],benign_false_alerts=benign,
        baseline_relative=baseline,trial_results=results,event_results=event_rows,association=dict(metric='Spearman between trial mean service decision age and detected-event live latency',
            rho=rho if math.isfinite(rho) else None,n=len(hit),interpretation='Exploratory association; conditions/load/duration confound this relationship; misses excluded from latency only'),
        classification_unit='Completed valid service_A decision at decision completion, including unchanged snapshots; unavailable decisions excluded from confusion but retained in availability/events',
        latency_unit='Seconds from independent attack onset to first attributable positive decision completion within 60 s; misses null',
        aggregation='Pooled confusion recomputed from counts; trial summaries and uncertainty use independent trials, not reads'))
    print('AUDIT AND ANALYSIS PASS',round(time.monotonic()-started,2),'s',flush=True)

if __name__=='__main__':
    try:run()
    except Exception as exc:
        if not (OUT/'final-audit.json').exists():write('final-audit.json',dict(status='FAIL',error=type(exc).__name__+': '+str(exc)))
        raise
