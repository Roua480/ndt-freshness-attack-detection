#!/usr/bin/env python3
"""Independent train-only deterministic replay; no comparison-module imports/test/raw I/O."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix,precision_score,recall_score,f1_score,accuracy_score

FEATURES=['active_http_connections','incomplete_http_requests','max_incomplete_age_seconds',
          'accepted_connections_per_window','completed_requests_per_window']
PARAMS=[dict(n_estimators=200,max_depth=4,min_samples_leaf=2),dict(n_estimators=200,max_depth=6,min_samples_leaf=3),
        dict(n_estimators=200,max_depth=None,min_samples_leaf=5)]


def ensure(ok,message):
    if not ok:raise ValueError(message)
def load(p):return json.loads(p.read_text())
def csv_rows(p):
    with p.open(newline='',encoding='utf-8') as h:return list(csv.DictReader(h))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def fingerprint(model):
    h=hashlib.sha256()
    for estimator in model.estimators_:
        for name in ['children_left','children_right','feature','threshold','value','n_node_samples','weighted_n_node_samples']:
            v=np.asarray(getattr(estimator.tree_,name))
            h.update(name.encode());h.update(str(v.dtype).encode());h.update(str(v.shape).encode());h.update(v.tobytes())
    return h.hexdigest()


def score(y,p):
    tn,fp,fn,tp=map(int,confusion_matrix(y,p,labels=[0,1]).ravel())
    return dict(TP=tp,TN=tn,FP=fp,FN=fn,precision=float(precision_score(y,p,zero_division=0)),
        recall=float(recall_score(y,p,zero_division=0)),f1=float(f1_score(y,p,zero_division=0)),
        false_positive_rate=fp/(fp+tn) if fp+tn else None,accuracy=float(accuracy_score(y,p)) if len(y) else None,
        samples=len(y),positive_samples=tp+fn,negative_samples=tn+fp,
        precision_defined=bool(tp+fp),recall_defined=bool(tp+fn),confusion_matrix=[[tn,fp],[fn,tp]])


def same_metrics(a,b):
    ensure(set(a)==set(b),'Metric keys differ')
    for k,v in a.items():
        if type(v) is float:ensure(math.isclose(v,b[k],abs_tol=1e-14,rel_tol=1e-14),'Metric mismatch: '+k)
        else:ensure(v==b[k],'Metric mismatch: '+k)


def independent_events(events,rows,pred,split='validation'):
    result=[]
    for event in [e for e in events if e['split']==split and e['actual_attack_event']]:
        a,b=event['ground_truth']['actualStartMonotonicNs'],event['ground_truth']['actualEndMonotonicNs']
        matched=[(r,int(p)) for r,p in zip(rows,pred) if r['trial_id']==event['trial_id'] and int(r['label'])==1]
        ensure(all(int(r['window_start_ns'])<b and int(r['window_end_ns'])>a for r,p in matched),'Event overlap mismatch')
        positives=[r for r,p in matched if p==1]
        earliest=sorted(positives,key=lambda r:(int(r['feature_available_ns']),int(r['window_end_ns']),r['sample_id']))
        first=earliest[0] if earliest else None
        result.append(dict(trial_id=event['trial_id'],category=event['category'],attack_start_ns=a,attack_end_ns=b,
            eligible_positive_windows=len(matched),covered=bool(matched),detected=bool(first),
            first_positive_sample_id=first['sample_id'] if first else None,
            first_positive_window_end_ns=int(first['window_end_ns']) if first else None,
            first_positive_feature_available_ns=int(first['feature_available_ns']) if first else None,
            window_end_delay_seconds=(int(first['window_end_ns'])-a)/1e9 if first else None,
            feature_available_delay_seconds=(int(first['feature_available_ns'])-a)/1e9 if first else None,
            miss_reason=None if first else 'source_window_coverage' if not matched else 'conditional_classifier_miss'))
    ensure(len(result)==9,'All nine actual validation events required')
    covered=sum(x['covered'] for x in result);found=sum(x['detected'] for x in result)
    delays=[x for x in result if x['detected']]
    summary=dict(total_attack_events=9,covered_attack_events=covered,zero_coverage_events=9-covered,detected_events=found,
        source_window_coverage=covered/9,conditional_detector_event_recall=found/covered if covered else None,
        end_to_end_offline_event_recall=found/9,
        median_window_end_delay_seconds=statistics.median(x['window_end_delay_seconds'] for x in delays) if delays else None,
        median_feature_available_delay_seconds=statistics.median(x['feature_available_delay_seconds'] for x in delays) if delays else None,
        delay_denominator_detected_events=len(delays))
    return result,summary


def verify(output):
    output=output.resolve();provenance=load(output/'provenance.json');inputs=Path(provenance['input_root'])
    raw=Path(load(inputs/'reconstruction-manifest.json').get('raw_root',inputs.parent/'prospective-v1-raw'));opened=Counter();denied=[]
    def hook(event,args):
        if event!='open' or not isinstance(args[0],(str,bytes,os.PathLike)):return
        p=Path(os.fsdecode(args[0])).resolve()
        if p.is_relative_to(raw) or (p.is_relative_to(inputs) and p.name=='test.csv'):
            denied.append(str(p));raise PermissionError('Independent verification forbids raw/held-out access')
        if p.is_relative_to(inputs):opened[str(p)]+=1
    sys.addaudithook(hook)
    for name,value in provenance['input_sha256'].items():ensure(sha(inputs/name)==value,'Input checksum changed')
    for name,value in provenance['output_sha256'].items():ensure(sha(output/name)==value,'Saved output checksum changed')
    report=load(output/'comparison.json')
    ensure(report['features']==FEATURES and report['candidates']==PARAMS and report['heldout_used'] is False and
           report['final_window_selected'] is False,'Comparison contract changed')
    ensure(not provenance['file_access_guard']['denied_attempts'],'Trainer attempted forbidden access')
    train_ids=set(provenance['training_trial_ids']);val_ids=set(provenance['validation_trial_ids'])
    ensure(len(train_ids)==30 and len(val_ids)==15 and not train_ids&val_ids,'Trial split leakage')
    events=[json.loads(x) for x in (inputs/'workload-events.jsonl').read_text().splitlines()]
    ensure(len(events)==45 and {x['split'] for x in events}=={'train','validation'},'Unexpected catalogue split')
    checks=[]
    for window in report['results']:
        w=window['nominal_window_s'];data={}
        for split in ('train','validation'):
            rows=csv_rows(inputs/f'window-{w}s/{split}.csv')
            X=pd.DataFrame({k:[float(r[k]) for r in rows] for k in FEATURES},columns=FEATURES,dtype=np.float64)
            y=np.array([int(r['label']) for r in rows],dtype=np.int64)
            ensure({r['trial_id'] for r in rows}==(train_ids if split=='train' else val_ids),'CSV trial mismatch')
            data[split]=(rows,X,y)
        ensure(not {x['sample_id'] for x in data['train'][0]}&{x['sample_id'] for x in data['validation'][0]},'Sample leakage')
        for candidate in window['candidates']:
            c=candidate['candidate_id'];dest=output/f'window-{w}s/candidate-{c}'
            bundle=joblib.load(dest/'model.joblib');model=bundle['model'];params=PARAMS[c-1]
            ensure(bundle['features']==FEATURES and bundle['window_seconds']==w and bundle['parameters']==params,'Model/window mismatch')
            ensure(list(model.feature_names_in_)==FEATURES and model.n_features_in_==5,'Model feature mismatch')
            ensure(all(model.get_params()[k]==v for k,v in dict(params,class_weight='balanced',random_state=499,n_jobs=-1).items()),
                   'RF configuration changed')
            fit=bundle['fit_provenance']
            ensure(fit['fit_split']=='train' and fit['fit_samples']==len(data['train'][0]) and
                   set(fit['fit_trial_ids'])==train_ids,'Fit provenance mismatch')
            ensure(fit['fit_sample_ids_sha256']==digest([x['sample_id'] for x in data['train'][0]]) and
                   fit['validation_sample_ids_sha256']==digest([x['sample_id'] for x in data['validation'][0]]),'Fit/validation row identity mismatch')
            replay=RandomForestClassifier(**params,class_weight='balanced',random_state=499,n_jobs=-1)
            replay.fit(data['train'][1],data['train'][2])
            ensure(fingerprint(model)==fingerprint(replay)==fit['forest_fingerprint'],'Train-only deterministic tree replay failed')
            for split,(rows,X,y) in data.items():
                predicted=model.predict(X);again=replay.predict(X)
                ensure(np.array_equal(predicted,again),'Deterministic predictions differ')
                saved=csv_rows(dest/(split+'-predictions.csv'))
                ensure(len(saved)==len(rows),'Prediction count mismatch')
                probabilities=model.predict_proba(X)[:,list(model.classes_).index(1)]
                for r,p,s,prob in zip(rows,predicted,saved,probabilities):
                    ensure(all(s[k]==r[k] for k in r if k in s and k not in ('prediction','attack_probability')),
                           'Prediction provenance/window mismatch')
                    ensure(int(s['prediction'])==int(p) and abs(float(s['attack_probability'])-float(prob))<=1e-12,
                           'Saved prediction/probability mismatch')
                same_metrics(score(y,predicted),candidate['splits'][split])
                for category,expected in candidate['categories'][split].items():
                    ix=[i for i,r in enumerate(rows) if r['category']==category]
                    same_metrics(score(y[ix],predicted[ix]),expected)
                if split=='validation':
                    event_records,event_summary=independent_events(events,rows,predicted)
                    ensure(event_records==load(dest/'events.json'),'Per-event detection/timing mismatch')
                    ensure(event_summary==candidate['validation_events'],'Event denominator/recall/delay mismatch')
            ensure(all(abs(candidate['feature_importances'][k]-v)<=1e-15 for k,v in zip(FEATURES,model.feature_importances_)),
                   'Feature importance mismatch')
            checks.append(dict(window_s=w,candidate_id=c,train_only_tree_replay_identical=True,
                               predictions_identical=True,sample_category_event_metrics_verified=True,
                               forest_fingerprint=fingerprint(model)))
        best=max(window['candidates'],key=lambda x:x['splits']['validation']['f1'])
        ensure(window['selection']['candidate_id']==best['candidate_id'],'Validation-F1 selection/tie mismatch')
    ensure(len(checks)==24,'Missing candidate/window replay')
    ensure(not any('test' in p.name.lower() for p in output.rglob('*') if p.is_file()),'Held-out-named output found')
    for filename,count in [('rf-window-validation-summary.csv',8),('candidate-metrics.csv',48),('category-metrics.csv',240),
                           ('event-metrics.csv',24),('per-event-detections.csv',216),('feature-importances.csv',120),
                           ('selected-category-metrics.csv',40),('selected-feature-importances.csv',40),
                           ('selected-per-event-detections.csv',72)]:
        ensure(len(csv_rows(output/filename))==count,'Incomplete output table: '+filename)
    for name,value in provenance['input_sha256'].items():ensure(sha(inputs/name)==value,'Input changed during verification')
    ensure(not denied,'Forbidden verification access attempted')
    verification=dict(status='PASS',candidate_models_verified=24,deterministic_train_only_replays=24,
        heldout_raw_files_opened=0,heldout_reconstruction_files_opened=0,heldout_prediction_outputs=0,
        validation_rows_used_for_fitting=0,feature_columns=FEATURES,train_trials=30,validation_trials=15,
        input_hashes_unchanged=True,metrics_predictions_and_trees_identical=True,checks=checks,
        event_denominator='All nine actual validation attack events, including zero-coverage events',
        delay_scope='Offline reconstructed opportunities only; not live inference/NDT synchronization',
        probability_comparison_absolute_tolerance=1e-12,verification_input_opens=dict(opened),
        verification_script_sha256=sha(Path(__file__)),command=sys.argv)
    with (output/'verification.json').open('x',encoding='utf-8') as h:h.write(json.dumps(verification,indent=2)+'\n')
    print(json.dumps({k:v for k,v in verification.items() if k not in ('checks','verification_input_opens')},indent=2))
    return verification


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path)
    verify(p.parse_args().output)
