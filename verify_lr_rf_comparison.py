#!/usr/bin/env python3
"""Independent LR train-only replay and A/B event audit; never refits RF."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import sys
import warnings

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from compare_prospective_rf_windows import FEATURES,load_split
from verify_prospective_rf_windows import score,same_metrics,independent_events


def ensure(ok,message):
    if not ok:raise ValueError(message)
def load(p):return json.loads(p.read_text())
def rows(p):return [json.loads(x) for x in p.read_text().splitlines()]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def independent_b(events,groups,predictions,source,split='validation'):
    result=[]
    for event in events:
        if event['split']!=split or not event['actual_attack_event']:continue
        identity=event['trial_id'];truth=event['ground_truth'];a=truth['actualStartMonotonicNs'];b=truth['actualEndMonotonicNs'];deadline=a+60*10**9
        s=source[identity];obs=s['observations'];candidate=[];used=set();unrelated=unwitnessed=too_late=0
        trial=[g for g in groups if g['trial_id']==identity]
        for g,p in zip(groups,predictions):
            if g['trial_id']!=identity:continue
            used.update(g['source_sequence_ids']);left,right,available=g['window_start_ns'],g['window_end_ns'],g['feature_available_ns']
            if not(left<b and right>a):unrelated+=int(p==1);continue
            witness=[]
            for sequence in g['source_sequence_ids']:
                record=obs[sequence];when=record['sourceStatusEndMonotonicNs']
                if a<=when<b and when<=right and record['observationEndMonotonicNs']<=right and record['values']['incomplete_http_requests']>0:
                    witness.append(sequence)
            if not witness:unwitnessed+=int(p==1);continue
            if available>deadline:too_late+=1;continue
            candidate.append(dict(sample_id=g['sample_id'],window_start_ns=left,window_end_ns=right,
                feature_available_ns=available,prediction=int(p),classification_eligible=g['classification_eligible'],witness_sequence_ids=witness))
        hits=sorted([g for g in candidate if g['prediction']==1],key=lambda g:(g['feature_available_ns'],g['window_end_ns'],g['sample_id']))
        first=hits[0] if hits else None
        latest=max(g['feature_available_ns'] for g in trial)
        tail=[v for k,v in obs.items() if k not in used]
        result.append(dict(trial_id=identity,category=event['category'],attack_start_ns=a,attack_end_ns=b,horizon_end_ns=deadline,
            qualifying_windows=len(candidate),covered=bool(candidate),detected=bool(first),
            outcome='missed' if first is None else 'active' if first['feature_available_ns']<b else 'late',
            first_positive_sample_id=first['sample_id'] if first else None,
            first_positive_window_end_ns=first['window_end_ns'] if first else None,
            first_positive_feature_available_ns=first['feature_available_ns'] if first else None,
            first_positive_classification_eligible=first['classification_eligible'] if first else None,
            first_positive_witness_sequences=first['witness_sequence_ids'] if first else [],
            window_end_delay_seconds=(first['window_end_ns']-a)/1e9 if first else None,
            feature_available_delay_seconds=(first['feature_available_ns']-a)/1e9 if first else None,
            measurement_horizon_complete=s['measurement_end_ns']>=deadline,
            source_horizon_complete=max(o['observationEndMonotonicNs'] for o in obs.values())>=deadline,
            completed_window_horizon_complete=latest>=deadline,last_completed_feature_ready_ns=latest,
            discarded_tail_overlaps_attack=any(o['observationStartMonotonicNs']<b and o['observationEndMonotonicNs']>a for o in tail),
            unrelated_positive_groups_not_attributed=unrelated,overlapping_unwitnessed_positive_groups_not_attributed=unwitnessed,
            qualifying_overlap_groups_after_deadline=too_late,qualifying_window_evidence=candidate,
            miss_reason=None if first else 'no_attributable_completed_window' if not candidate else 'conditional_classifier_miss'))
    ensure(len(result)==9,'All nine policy-B events required')
    covered=sum(r['covered'] for r in result);detected=sum(r['detected'] for r in result);hits=[r for r in result if r['detected']]
    summary=dict(total_attack_events=9,covered_attack_events=covered,zero_coverage_events=9-covered,detected_events=detected,
        source_window_coverage=covered/9,conditional_detector_event_recall=detected/covered if covered else None,
        end_to_end_offline_event_recall=detected/9,active_events=sum(r['outcome']=='active' for r in result),
        late_events=sum(r['outcome']=='late' for r in result),missed_events=sum(r['outcome']=='missed' for r in result),
        median_window_end_delay_seconds=median(r['window_end_delay_seconds'] for r in hits) if hits else None,
        median_feature_available_delay_seconds=median(r['feature_available_delay_seconds'] for r in hits) if hits else None,
        delay_denominator_detected_events=len(hits),incomplete_measurement_horizons=sum(not r['measurement_horizon_complete'] for r in result),
        incomplete_source_horizons=sum(not r['source_horizon_complete'] for r in result),
        incomplete_completed_window_horizons=sum(not r['completed_window_horizon_complete'] for r in result),
        attacks_overlapping_discarded_tails=sum(r['discarded_tail_overlaps_attack'] for r in result))
    return result,summary


def verify(output):
    output=output.resolve();p=load(output/'provenance.json');r=load(output/'comparison.json')
    inputs=Path(p['input_root']);rf=Path(p['rf_root']);raw=Path(p['raw_root']);allowed=set(p['allowed_validation_raw_paths']);denied=[]
    def hook(event,args):
        if event!='open' or not isinstance(args[0],(str,bytes,os.PathLike)):return
        path=Path(os.fsdecode(args[0])).resolve();mode=args[1]
        protected=any(path.is_relative_to(root) for root in (inputs,rf,raw))
        if ((path.is_relative_to(raw) and str(path) not in allowed) or
            (protected and isinstance(mode,str) and any(k in mode for k in ('w','a','+','x'))) or
            (path.is_relative_to(inputs) and path.name=='test.csv')):
            denied.append(str(path));raise PermissionError('Verification forbids test/unapproved raw access or frozen writes')
    sys.addaudithook(hook)
    for root,key in ((inputs,'reconstruction_sha256'),(rf,'rf_sha256'),(raw,'validation_raw_sha256')):
        for name,h in p[key].items():ensure(sha(root/name)==h,'Frozen input hash mismatch')
    for name,h in p['output_sha256'].items():ensure(sha(output/name)==h,'New comparison hash mismatch')
    ensure(r['features']==FEATURES and r['LR_C_values']==[.1,1.,10.] and r['RF_refitted'] is False,'Comparison contract changed')
    ensure(not p['denied_attempts'],'Trainer attempted forbidden access')
    events=rows(inputs/'workload-events.jsonl');rf_report=load(rf/'comparison.json')
    expected_allowed=set();sources={}
    for e in events:
        if e['split']!='validation' or not e['actual_attack_event']:continue
        ensure(e['trial_id'] in p['validation_trial_ids'] and e['trial_id'].endswith(('-07','-08','-09')),'Unapproved witness split')
        path=raw/'prospective'/e['trial_id']/e['attempt_id']
        expected_allowed.update(str((path/n).resolve()) for n in ('run/collector.jsonl','run/probe-ground-truth.json','run/integration-results.json'))
        journal=rows(path/'run/collector.jsonl');truth=load(path/'run/probe-ground-truth.json');result=load(path/'run/integration-results.json')
        ensure(truth==e['ground_truth'],'Witness truth mismatch')
        sources[e['trial_id']]=dict(observations={x['sequenceId']:x for x in journal if x['kind']=='observation' and x['streamId']=='service_A'},
                                  measurement_end_ns=result['measurementEndMonotonicNs'])
    ensure(expected_allowed==allowed and len(allowed)==27,'Raw evidence access whitelist mismatch')
    train_ids=set(p['training_trial_ids']);val_ids=set(p['validation_trial_ids'])
    ensure(len(train_ids)==30 and len(val_ids)==15 and not train_ids&val_ids,'Split overlap')
    checks=[]
    for window in r['windows']:
        width=window['window_s'];data={s:load_split(inputs,width,s) for s in ('train','validation')}
        for candidate in window['lr_candidates']:
            c=candidate['C'];bundle=joblib.load(output/f'window-{width}s/lr-C-{c:g}/model.joblib');model=bundle['model'];scaler=model.named_steps['scaler']
            ensure(bundle['features']==FEATURES and bundle['window_s']==width and bundle['C']==c,'LR model/window mismatch')
            fit=bundle['fit_provenance'];train,X,y=data['train']
            ensure(fit['fit_split']=='train' and fit['fit_sample_count']==len(train) and set(fit['training_trial_ids'])==train_ids,'Fit split mismatch')
            ensure(fit['training_sample_ids_sha256']==digest([x['sample_id'] for x in train]),'Fit sample IDs mismatch')
            ensure(list(model.feature_names_in_)==FEATURES and scaler.n_samples_seen_==len(train),'Scaler feature/sample mismatch')
            np.testing.assert_allclose(scaler.mean_,X.to_numpy().mean(axis=0),rtol=1e-12,atol=1e-12)
            np.testing.assert_allclose(scaler.var_,X.to_numpy().var(axis=0),rtol=1e-12,atol=1e-12)
            replay=Pipeline([('scaler',StandardScaler()),('logistic',LogisticRegression(C=c,solver='lbfgs',l1_ratio=0.0,
                class_weight='balanced',random_state=499,max_iter=10000,tol=1e-8))])
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always');replay.fit(X,y)
            ensure(not caught and candidate['converged'] and not candidate['warnings'],'LR warning/convergence issue')
            for key in ('coef_','intercept_'):
                np.testing.assert_allclose(getattr(model.named_steps['logistic'],key),getattr(replay.named_steps['logistic'],key),rtol=1e-12,atol=1e-12)
            ensure(max(model.named_steps['logistic'].n_iter_)<10000,'Iteration limit reached')
            for split,(source,Xs,ys) in data.items():
                pred=model.predict(Xs);ensure(np.array_equal(pred,replay.predict(Xs)),'Non-deterministic LR predictions')
                same_metrics(score(ys,pred),candidate['splits'][split])
                for category,detail in candidate['categories'][split].items():
                    ix=[i for i,x in enumerate(source) if x['category']==category]
                    same_metrics(score(ys[ix],pred[ix]),detail)
            checks.append(dict(window_s=width,C=c,training_only_scaler_verified=True,deterministic_predictions=True,converged=True))
        selected=sorted(window['lr_candidates'],key=lambda c:(-c['splits']['validation']['f1'],c['C']))[0]
        ensure(window['selected_lr_C']==selected['C'],'C selection/tie rule mismatch')
        all_rows=[x for x in rows(inputs/f'window-{width}s/all-windows.jsonl') if x['split']=='validation']
        import pandas as pd
        Xall=pd.DataFrame([[float(x[k]) for k in FEATURES] for x in all_rows],columns=FEATURES,dtype=np.float64)
        rf_window=next(x for x in rf_report['results'] if x['nominal_window_s']==width)
        rid=rf_window['selection']['candidate_id'];rf_candidate=next(x for x in rf_window['candidates'] if x['candidate_id']==rid)
        models=dict(RF=joblib.load(rf/f'window-{width}s/candidate-{rid}/model.joblib')['model'],
                    LR=joblib.load(output/f'window-{width}s/lr-C-{selected["C"]:g}/model.joblib')['model'])
        for name,model in models.items():
            pred=model.predict(Xall);mp={x['sample_id']:int(q) for x,q in zip(all_rows,pred)}
            eligible=data['validation'][0];pa=np.asarray([mp[x['sample_id']] for x in eligible])
            result=window['detectors'][name]
            same_metrics(score(data['validation'][2],pa),result['classification_eligible_sample_metrics'])
            evidence,summary=independent_events(events,eligible,pa)
            if name=='RF':ensure(summary==rf_candidate['validation_events'],'Original RF policy A changed')
            for e in evidence:e['outcome']='missed' if not e['detected'] else 'active' if e['first_positive_feature_available_ns']<e['attack_end_ns'] else 'late'
            summary.update(active_events=sum(e['outcome']=='active' for e in evidence),late_events=sum(e['outcome']=='late' for e in evidence),
                           missed_events=sum(e['outcome']=='missed' for e in evidence))
            ensure(evidence==load(output/f'window-{width}s/{name}-policy-A-events.json') and summary==result['policy_A'],'Policy A event mismatch')
            be,bs=independent_b(events,all_rows,pred,sources)
            ensure(be==load(output/f'window-{width}s/{name}-policy-B-events.json') and bs==result['policy_B'],'Policy B attribution/timing mismatch')
        print('Verified LR replay and RF/LR A/B event records:',width,flush=True)
    ensure(len(checks)==24,'Missing LR configuration replay')
    for root,key in ((inputs,'reconstruction_sha256'),(rf,'rf_sha256'),(raw,'validation_raw_sha256')):
        for name,h in p[key].items():ensure(sha(root/name)==h,'Frozen input changed during verification')
    ensure(not denied,'Forbidden verification access attempted')
    report=dict(status='PASS',independent_LR_refits=24,training_only_scalers_verified=24,deterministic_LR_predictions=True,
        LR_convergence_verified=True,LR_fit_warnings=len(r['fit_warnings']),RF_refits=0,original_RF_policy_A_unchanged=True,
        validation_events_per_detector_window_policy=9,validation_raw_evidence_files_read=27,heldout_raw_files_read=0,
        input_hashes_unchanged=True,policy_B_independently_recomputed=True,features=FEATURES,checks=checks,
        verifier_sha256=sha(Path(__file__)),command=sys.argv)
    with (output/'verification.json').open('x') as h:h.write(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='checks'},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path)
    verify(p.parse_args().output)
