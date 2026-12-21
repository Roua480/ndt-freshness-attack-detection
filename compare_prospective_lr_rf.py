#!/usr/bin/env python3
"""Train/validation LR and read-only selected RF comparison; no held-out use."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import warnings

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from compare_prospective_rf_windows import (FEATURES,WINDOWS,canonical,load,load_split,metrics,
    event_analysis,records,sha,write_csv,write_json,require)
from lr_operational_policy import POLICY,augment_policy_a,operational_events

CS=(0.1,1.0,10.0)
LR_PARAMS=dict(solver='lbfgs',l1_ratio=0.0,class_weight='balanced',random_state=499,max_iter=10000,tol=1e-8)


def write_comparative_summary(path, rows):
    write_csv(path,rows,sorted({key for row in rows for key in row}))


class ComparisonGuard:
    def __init__(self,reconstruction,rf,output):
        self.reconstruction=reconstruction.resolve();self.rf=rf.resolve();self.output=output.resolve()
        metadata=self.reconstruction/'reconstruction-manifest.json'
        self.raw=Path(load(metadata).get('raw_root',self.reconstruction.parent/'prospective-v1-raw')) if metadata.exists() else self.reconstruction.parent/'prospective-v1-raw'
        self.allowed_raw=set();self.opens=Counter();self.denied=[]

    def check(self,path,mode='r',flags=0):
        if not isinstance(path,(str,bytes,os.PathLike)):return
        p=Path(os.fsdecode(path)).resolve();s=str(p)
        writing=(isinstance(mode,str) and any(k in mode for k in ('w','a','x','+'))) or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        raw=p.is_relative_to(self.raw);protected=raw or p.is_relative_to(self.rf) or p.is_relative_to(self.reconstruction)
        if (raw and s not in self.allowed_raw) or (protected and writing) or (p.is_relative_to(self.reconstruction) and p.name=='test.csv'):
            self.denied.append(s);raise PermissionError('Forbidden raw/test read or frozen-artifact write')
        if protected:self.opens[s]+=1

    def hook(self,event,args):
        if event=='open':self.check(args[0],args[1],args[2])


def pipeline(c):
    # sklearn 1.9: l1_ratio=0 explicitly means pure L2; penalty= is deprecated.
    return Pipeline([('scaler',StandardScaler()),('logistic',LogisticRegression(C=c,**LR_PARAMS))])


def matrix(rows):
    return pd.DataFrame([[float(r[k]) for k in FEATURES] for r in rows],columns=FEATURES,dtype=np.float64)


def frozen_files(root):return {str(p.relative_to(root)):sha(p) for p in sorted(root.rglob('*')) if p.is_file()}


def validation_sources(inputs,events,manifest,guard):
    sources={};hashes={}
    actual=[e for e in events if e['split']=='validation' and e['actual_attack_event']]
    require(len(actual)==9,'Nine validation attack sources required')
    for event in actual:
        identity=event['trial_id'];require(identity.endswith(('-07','-08','-09')),'Unapproved validation identity')
        trial=guard.raw/'prospective'/identity/event['attempt_id']
        names=('run/collector.jsonl','run/probe-ground-truth.json','run/integration-results.json')
        for name in names:guard.allowed_raw.add(str((trial/name).resolve()))
        data={}
        for name in names:
            path=trial/name;relative=str(path.relative_to(guard.raw));h=sha(path)
            require(manifest['input_sha256'].get(relative)==h,'Validation raw evidence hash mismatch')
            hashes[relative]=h;data[name]=records(path) if name.endswith('.jsonl') else load(path)
        truth=data['run/probe-ground-truth.json'];require(truth==event['ground_truth'],'Independent ground truth mismatch')
        result=data['run/integration-results.json']
        obs={r['sequenceId']:r for r in data['run/collector.jsonl'] if r['kind']=='observation' and r['streamId']=='service_A'}
        require(sorted(obs)==list(range(len(obs))) and len(obs)>0,'Validation witness source sequence mismatch')
        sources[identity]=dict(observations=obs,measurement_start_ns=result['measurementStartMonotonicNs'],
                              measurement_end_ns=result['measurementEndMonotonicNs'])
    return sources,hashes


def prediction_table(rows,pred,prob):
    keys=('sample_id','trial_id','split','category','nominal_window_s','window_start_ns','window_end_ns','feature_available_ns','label',
          'classification_eligible','first_source_sequence_id','last_source_sequence_id','source_sequence_ids')
    return [dict({k:r[k] for k in keys},prediction=int(p),attack_probability=float(s)) for r,p,s in zip(rows,pred,prob)]


def compare(inputs,rf,output):
    inputs=inputs.resolve();rf=rf.resolve();output=output.absolute()
    require(not output.exists() and not any(output.resolve().is_relative_to(p) for p in (inputs,rf,inputs.parent/'prospective-v1-raw')),
            'Output must be new and separate')
    guard=ComparisonGuard(inputs,rf,output);sys.addaudithook(guard.hook)
    input_before=frozen_files(inputs);rf_before=frozen_files(rf)
    recon_audit=load(inputs/'reconstruction-audit.json');recon_manifest=load(inputs/'reconstruction-manifest.json')
    rf_report=load(rf/'comparison.json');rf_provenance=load(rf/'provenance.json')
    require(recon_audit['status']=='PASS' and load(rf/'verification.json')['status']=='PASS','Verified frozen inputs required')
    require(recon_audit['classifier_features']==FEATURES and rf_report['features']==FEATURES,'Feature contract mismatch')
    events=records(inputs/'workload-events.jsonl')
    require(len(events)==45 and {e['split'] for e in events}=={'train','validation'},'Unexpected event catalogue split')
    train_ids={e['trial_id'] for e in events if e['split']=='train'};val_ids={e['trial_id'] for e in events if e['split']=='validation'}
    require(len(train_ids)==30 and len(val_ids)==15 and not train_ids&val_ids,'Trial-level split leakage')
    require(train_ids==set(rf_provenance['training_trial_ids']) and val_ids==set(rf_provenance['validation_trial_ids']),
            'RF/LR cohort mismatch')
    sources,raw_hashes=validation_sources(inputs,events,recon_manifest,guard)
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/'event-attribution-policy.json',POLICY)  # Frozen before any fit/comparative prediction.
    policy_sha=canonical(POLICY)
    windows=[];candidate_rows=[];category_rows=[];summary_rows=[];event_rows=[];all_warnings=[];fits=[]
    for width in WINDOWS:
        folder=output/f'window-{width}s';folder.mkdir()
        splits={s:load_split(inputs,width,s) for s in ('train','validation')}
        train_rows,X_train,y_train=splits['train'];val_rows,X_val,y_val=splits['validation']
        require({r['trial_id'] for r in train_rows}==train_ids and {r['trial_id'] for r in val_rows}==val_ids,'CSV membership changed')
        lr_candidates=[]
        for c in CS:
            dest=folder/f'lr-C-{c:g}';dest.mkdir();model=pipeline(c)
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always');model.fit(X_train,y_train)
            warning_rows=[dict(category=w.category.__name__,message=str(w.message)) for w in caught]
            all_warnings.extend(dict(window_s=width,C=c,**w) for w in warning_rows)
            converged=not any(issubclass(w.category,ConvergenceWarning) for w in caught)
            lr=model.named_steps['logistic'];scaler=model.named_steps['scaler']
            require(converged and max(lr.n_iter_)<LR_PARAMS['max_iter'],'LR did not converge; stop without selection')
            require(list(model.feature_names_in_)==FEATURES,'LR feature order mismatch')
            fit=dict(window_s=width,C=c,fit_split='train',fit_sample_count=len(train_rows),training_trial_ids=sorted(train_ids),
                training_sample_ids_sha256=canonical([r['sample_id'] for r in train_rows]),
                validation_sample_ids_sha256=canonical([r['sample_id'] for r in val_rows]),feature_columns=FEATURES,
                scaler_mean=scaler.mean_.tolist(),scaler_variance=scaler.var_.tolist(),scaler_scale=scaler.scale_.tolist(),
                scaler_samples_seen=int(scaler.n_samples_seen_),iterations=lr.n_iter_.tolist(),converged=converged)
            fits.append(fit)
            result=dict(C=c,parameters=lr.get_params(),regularization='pure L2 via l1_ratio=0.0',warnings=warning_rows,
                        converged=converged,iterations=lr.n_iter_.tolist(),splits={},categories={})
            predictions={}
            for split,(rows,X,y) in splits.items():
                pred=model.predict(X);prob=model.predict_proba(X)[:,list(model.classes_).index(1)]
                predictions[split]=pred;score=metrics(y,pred);result['splits'][split]=score
                candidate_rows.append(dict(window_s=width,C=c,split=split,**{k:v for k,v in score.items() if k!='confusion_matrix'}))
                result['categories'][split]={}
                for category in ('normal','slow','low','medium','high'):
                    idx=[i for i,r in enumerate(rows) if r['category']==category]
                    detail=metrics(y[idx],pred[idx]);result['categories'][split][category]=detail
                write_csv(dest/(split+'-predictions.csv'),prediction_table(rows,pred,prob))
            per_event,score_a=event_analysis(events,val_rows,predictions['validation'])
            result['policy_A_events']=score_a
            result['standardized_coefficients']=dict(zip(FEATURES,map(float,lr.coef_[0])))
            result['standardized_intercept']=float(lr.intercept_[0])
            joblib.dump(dict(model=model,features=FEATURES,window_s=width,C=c,fit_provenance=fit,
                policy_sha256=recon_manifest['policy_sha256'],purpose='LR comparison only; not final deployment'),dest/'model.joblib',compress=3)
            write_json(dest/'metrics.json',result);write_json(dest/'policy-A-events.json',per_event)
            lr_candidates.append(result)
        selected=max(lr_candidates,key=lambda r:r['splits']['validation']['f1']) # CS ascending: smaller C wins exact ties.
        c=selected['C'];lr_bundle=joblib.load(folder/f'lr-C-{c:g}/model.joblib')
        write_json(folder/'LR-selection.json',dict(C=c,rule='validation F1; smaller C on exact tie',
            pipeline='training-only StandardScaler + L2 LogisticRegression',final_selection=False))
        rf_window=next(w for w in rf_report['results'] if w['nominal_window_s']==width)
        rf_candidate=next(x for x in rf_window['candidates'] if x['candidate_id']==rf_window['selection']['candidate_id'])
        rf_path=rf/f'window-{width}s/candidate-{rf_candidate["candidate_id"]}/model.joblib'
        rf_bundle=joblib.load(rf_path);require(rf_bundle['features']==FEATURES,'RF feature contract changed')
        all_rows=[r for r in records(inputs/f'window-{width}s/all-windows.jsonl') if r['split']=='validation']
        require({r['trial_id'] for r in all_rows}==val_ids,'Unexpected operational data membership')
        eligible=[r for r in all_rows if r['classification_eligible']]
        require([r['sample_id'] for r in eligible]==[r['sample_id'] for r in val_rows],'Operational/eligible ordering mismatch')
        X_all=matrix(all_rows);detectors={}
        for name,bundle,reference in [('RF',rf_bundle,rf_candidate),('LR',lr_bundle,selected)]:
            model=bundle['model'];pred=model.predict(X_all);prob=model.predict_proba(X_all)[:,list(model.classes_).index(1)]
            pred_map={r['sample_id']:int(p) for r,p in zip(all_rows,pred)}
            pred_a=np.array([pred_map[r['sample_id']] for r in val_rows])
            sample=metrics(y_val,pred_a)
            require(sample==reference['splits']['validation'],'Classification-eligible metrics changed')
            a_records,a_summary=event_analysis(events,val_rows,pred_a)
            if name=='RF':
                require(a_summary==rf_candidate['validation_events'] and
                        a_records==load(rf/f'window-{width}s/candidate-{rf_candidate["candidate_id"]}/events.json'),
                        'Original RF eligible event results changed')
            a_records,a_summary=augment_policy_a(a_records,a_summary)
            b_records,b_summary=operational_events(events,all_rows,pred,sources,POLICY['horizon_seconds'])
            categories={}
            for category in ('normal','slow','low','medium','high'):
                idx=[i for i,r in enumerate(val_rows) if r['category']==category]
                categories[category]=metrics(y_val[idx],pred_a[idx])
                category_rows.append(dict(window_s=width,detector=name,category=category,
                    **{k:v for k,v in categories[category].items() if k!='confusion_matrix'}))
            detectors[name]=dict(selected_C=c if name=='LR' else None,
                selected_rf_candidate=rf_candidate['candidate_id'] if name=='RF' else None,
                classification_eligible_sample_metrics=sample,categories=categories,policy_A=a_summary,policy_B=b_summary,
                all_completed_validation_windows=len(all_rows),classification_eligible_validation_windows=len(val_rows))
            write_csv(folder/f'{name}-all-window-predictions.csv',prediction_table(all_rows,pred,prob))
            for policy,rec in [('A',a_records),('B',b_records)]:
                write_json(folder/f'{name}-policy-{policy}-events.json',rec)
                event_rows.extend(dict(window_s=width,detector=name,policy=policy,**r) for r in rec)
                summ=a_summary if policy=='A' else b_summary
                summary_rows.append(dict(window_s=width,group='primary' if width<=10 else 'exploratory',detector=name,policy=policy,
                    selected_C=c if name=='LR' else None,classification_eligible_samples=len(val_rows),
                    **{k:v for k,v in sample.items() if k!='confusion_matrix'},**summ))
        windows.append(dict(window_s=width,group='primary' if width<=10 else 'exploratory',lr_candidates=lr_candidates,
                            selected_lr_C=c,detectors=detectors))
        print(json.dumps(dict(window_s=width,selected_C=c,detectors=detectors)),flush=True)
    for name,h in raw_hashes.items():require(sha(guard.raw/name)==h,'Validation raw evidence changed')
    require(input_before==frozen_files(inputs) and rf_before==frozen_files(rf),'Frozen reconstruction/RF artifacts changed')
    require(not guard.denied,'Forbidden file access attempted')
    write_csv(output/'lr-candidate-metrics.csv',candidate_rows)
    write_comparative_summary(output/'comparative-summary.csv',summary_rows)
    write_csv(output/'selected-category-metrics.csv',category_rows)
    # Nested witness evidence stays JSON; the flat event file carries first-detection fields.
    flat=[]
    keys=sorted(set(k for r in event_rows for k in r if k!='qualifying_window_evidence'))
    for r in event_rows:
        flat.append({k:json.dumps(r.get(k)) if isinstance(r.get(k),(list,dict)) else r.get(k) for k in keys})
    write_csv(output/'per-event-detections.csv',flat,keys)
    report=dict(schema='prospective-lr-rf-comparison-v1',features=FEATURES,raw_feature_units=['connections','requests','seconds','count/window','count/window'],
        LR_C_values=list(CS),LR_parameters=LR_PARAMS,LR_regularization='L2; sklearn 1.9 l1_ratio=0.0',
        threshold='sklearn default binary predict at probability 0.5; exact decision tie chooses class 0',
        LR_selection='Highest validation F1; smaller C on exact tie',event_policy=POLICY,event_policy_sha256=policy_sha,
        windows=windows,fit_warnings=all_warnings,RF_refitted=False,final_selection_made=False,heldout_used=False,
        limitations=['Nine independent validation attack events; validation also selects C.',
                    'Witness attribution is temporal/source association, not proof of causal model explanation.',
                    'Feature-ready delays omit live inference, polling, Ditto and network effects.',
                    'Longer-window medians condition on different detected subsets; misses are not zero delays.'])
    write_json(output/'comparison.json',report)
    write_json(output/'event-evidence.json',event_rows)
    provenance=dict(input_root=str(inputs),rf_root=str(rf),raw_root=str(guard.raw),reconstruction_sha256=input_before,
        rf_sha256=rf_before,validation_raw_sha256=raw_hashes,input_hashes_unchanged=True,
        allowed_validation_raw_paths=sorted(guard.allowed_raw),file_opens=dict(guard.opens),denied_attempts=guard.denied,
        training_trial_ids=sorted(train_ids),validation_trial_ids=sorted(val_ids),fits=fits,
        source_revision=subprocess.check_output(['git','-C',str(Path(__file__).parent),'rev-parse','HEAD'],text=True).strip(),
        python=sys.version,versions=dict(sklearn=sklearn.__version__,numpy=np.__version__,pandas=pd.__version__,joblib=joblib.__version__),
        script_sha256=sha(Path(__file__)),policy_code_sha256=sha(Path(__file__).with_name('lr_operational_policy.py')),command=sys.argv,
        output_sha256={str(p.relative_to(output)):sha(p) for p in output.rglob('*') if p.is_file()})
    write_json(output/'provenance.json',provenance)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--inputs',type=Path,required=True)
    p.add_argument('--rf',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();compare(a.inputs,a.rf,a.output)
