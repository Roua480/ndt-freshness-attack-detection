"""Read-only extension replay and descriptive synthesis of 200 original + 40 extension trials.

No experimental execution, fitting, exclusions or source/evidence edits.
The extension was designed after the original results; campaign identity is retained.
"""
import os,sys,json,csv,hashlib,time,math,statistics,subprocess
from pathlib import Path
from collections import Counter
ROOT=Path('/home/roua-hc/EECE499/eece499-rf-comparison')
HOME=ROOT.parent
BASE=HOME/'sync-interval-extension-v1'
ORIGINAL=HOME/'final-synchronization-analysis-v2'
OUT=HOME/'combined-synchronization-240-v1-a02'
sys.path.insert(0,str(HOME/'interval-extension-tooling-v1'))
import interval_extension_recovery as extension
extension.bind()
import shared_analysis as shared
shared.OUT=OUT
from shared_analysis import require,load,sha,records,write,table,stats,score,summarize,div
from sync_campaign_main_audit import analyse_main_attempt
from evaluate_live_w6 import evaluate
from reconstruct_prospective_windows import digest
from live_rf_w6 import load_model,contract,FEATURES
from extension_recovery_contract import recovery_state
MODEL=extension.MODEL

def run():
    require(not OUT.exists(),'Fresh output directory required; never overwrite an analysis')
    OUT.mkdir()
    def guard(event,args):
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0])).resolve();mode=args[1];flags=args[2]
            writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
            if writing and not p.is_relative_to(OUT):raise PermissionError('Write outside new analysis: '+str(p))
    sys.addaudithook(guard)
    started=time.monotonic();m,seal,plan=extension.verify()
    old=load(ORIGINAL/'consolidated-results.json');old_manifest=load(ORIGINAL/'artifact-manifest.json')
    for n,h in old_manifest['artifact_sha256'].items():require(sha(ORIGINAL/n)==h,'Original published output changed: '+n)
    previous=Path(m['originalCampaign']['path']);old_ref=load(previous/'campaign-audit-04.json')
    require(old_ref['status']=='PASS' and old['audit']['status']=='PASS','Original audit verdict')
    for n,h in old_ref['inputSha256'].items():require(sha(previous/n)==h,'Original raw evidence changed: '+n)
    for n,h in old['audit']['pipeline_hashes'].items():require(m['sourceSha256'][n]==h,'Pipeline differs between campaigns: '+n)
    require(len(old['trial_results'])==200 and old['audit']['model_sha256']==MODEL,'Original population/model')
    require(len(plan)==40 and Counter(r['category'] for r in plan)=={c:8 for c in ('normal','slow','low','medium','high')},'Extension population')
    require({r['conditionId'] for r in plan}=={'I10','I20'},'Extension conditions')
    for cid in ('I10','I20'):
        for cat in ('normal','slow','low','medium','high'):
            cell=[r for r in plan if r['conditionId']==cid and r['category']==cat]
            require(len(cell)==4 and {r['phaseFraction'] for r in cell}=={.125,.375,.625,.875},'Extension cell/phase balance')
            require(all(r['measuredDurationSeconds']==180 and r['horizonSeconds']==60 for r in cell),'Evaluation horizon mismatch')
            if cat in ('low','medium','high'):require(Counter(r['holdSeconds'] for r in cell)=={6:2,15:2},'Extension duration balance')
    model=load_model();require(model[-1].get_params()['C']==.1 and contract()['sourceObservationCount']==1,'Frozen LR/W1/C contract')
    ledger=[];previous_hash=None;session=None;attempt_sources={}
    for i,p in enumerate(sorted((BASE/'execution-ledger').glob('*.json')),1):
        env=load(p);event=env['event'];require(p.name==f'{i:06}.json' and event['previousSha256']==previous_hash and digest(event)==env['sha256'],'Extension ledger chain')
        previous_hash=env['sha256'];ledger.append(event)
        if event['kind']=='session_started':session=event['sourceRevision']
        if event['kind']=='trial_started':attempt_sources[event['trialId'],event['attemptId']]=session
    state=recovery_state(ledger,plan)
    require(len(state['valid'])==40 and not state['invalid'] and not state['incomplete'] and state['totalAttempts']==41,'Extension completion')
    require([e for e in ledger if e['kind']=='campaign_finished'][-1]['status']=='COMPLETE','Extension terminal status')
    audited={e['trialId']:e for e in ledger if e['kind']=='trial_audited'}
    require(len(audited)==40 and len([e for e in ledger if e['kind']=='trial_audited'])==40,'Extension audit uniqueness')
    reference=load(BASE/'campaign-audit-02.json');require(reference['status']=='PASS','Final extension audit verdict')
    for n,h in reference['inputSha256'].items():require(sha(BASE/n)==h,'Extension evidence hash mismatch: '+n)
    recorded={Path(e['evidencePath']).resolve() for e in ledger if e['kind']=='trial_started'}
    require(recorded=={p.resolve() for p in (BASE/'main-attempts').glob('*/*') if p.is_dir()} and len(recorded)==41,'Unrecorded extension attempt')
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
            if rec.get('replacementTrialId',rec.get('trialId'))==tid:amendment=p.name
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
        if i%10==0:print('EXTENSION REPLAY',i,'/40',flush=True)
    extension_results=results
    for r in extension_results:r['campaign']='interval-extension-40'
    original_results=[dict(r,campaign='original-200') for r in old['trial_results']]
    require({r['trial_id'] for r in original_results}.isdisjoint(r['trial_id'] for r in extension_results),'Overlapping trial identities')
    results=original_results+extension_results
    event_rows=[dict(r,campaign='original-200') for r in old['event_results']]+[dict(r,campaign='interval-extension-40') for r in event_rows]
    require(len(results)==240 and sum(r['mode']=='attack' for r in results)==144,'Combined population')
    require(Counter(r['duration_s'] for r in results if r['mode']=='attack')=={6:72,15:72},'Combined duration balance')
    for n,h in reference['inputSha256'].items():require(sha(BASE/n)==h,'Extension evidence changed during replay')
    audit=dict(status='PASS',planned_trials=240,valid_final_attempts=240,total_attempts=244,historical_invalid_attempts=4,
        original_trials=200,extension_trials=40,attack_events=144,benign_trials=96,conditions=12,repetitions_per_cell=4,
        source_revision=extension.git('rev-parse','HEAD'),model_sha256=MODEL,
        original_analysis_sha256=sha(ORIGINAL/'consolidated-results.json'),original_manifest_sha256=sha(previous/'manifest.json'),
        original_final_audit_sha256=sha(previous/'campaign-audit-04.json'),extension_manifest_sha256=sha(BASE/'manifest.json'),
        extension_final_audit_sha256=sha(BASE/'campaign-audit-02.json'),extension_ledger_head_sha256=previous_hash,
        extension_replacement_mapping=state['replacements'],original_replacement_mapping=old['audit']['replacement_mapping'],
        original_evidence_hashes_verified=len(old_ref['inputSha256']),extension_evidence_hashes_verified=len(reference['inputSha256']),
        independent_extension_replays=40,independent_extension_evaluator_replays=40,original_prior_replays=200,
        original_outputs_preserved=True,experimental_semantics_unchanged=True,
        analysis_script_sha256=sha(Path(__file__)),shared_analysis_sha256=sha(Path(shared.__file__)),
        inference_scope='Descriptive synthesis: extension planned after original results, not an originally sealed 240-trial design',
        elapsed_seconds=time.monotonic()-started)
    write('final-audit.json',audit)
    write('extension-independently-replayed-trials.json',full)
    table('extension-per-trial-results',extension_results)
    table('per-trial-results',results);table('per-event-results',event_rows);table('extension-phase-audit',phase_rows)
    order=['B0','I2','I3','I4','I10','I20','D1','D2','D5','L10','L20','L30'];summaries={c:summarize([r for r in results if r['condition']==c]) for c in order}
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
    print('COMBINED 240 ANALYSIS PASS',flush=True)

if __name__=='__main__':run()
