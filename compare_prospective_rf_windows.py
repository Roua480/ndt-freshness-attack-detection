#!/usr/bin/env python3
"""Prospective TRAIN/VALIDATION RF comparison only. No raw/test data access."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sys

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier

FEATURES=['active_http_connections','incomplete_http_requests','max_incomplete_age_seconds',
          'accepted_connections_per_window','completed_requests_per_window']
WINDOWS=(1,3,6,8,10,15,20,25)
CANDIDATES=[dict(n_estimators=200,max_depth=4,min_samples_leaf=2),
            dict(n_estimators=200,max_depth=6,min_samples_leaf=3),
            dict(n_estimators=200,max_depth=None,min_samples_leaf=5)]
COMMON=dict(class_weight='balanced',random_state=499,n_jobs=-1)
CATEGORIES=('normal','slow','low','medium','high')


def require(ok,message):
    if not ok:raise ValueError(message)


def canonical(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):return json.loads(path.read_text(encoding='utf-8'))
def records(path):return [json.loads(x) for x in path.read_text().splitlines()]


def write_json(path,value):
    with path.open('x',encoding='utf-8') as handle:handle.write(json.dumps(value,indent=2,allow_nan=False)+'\n')


def write_csv(path,rows,fields=None):
    with path.open('x',newline='',encoding='utf-8') as handle:
        writer=csv.DictWriter(handle,fieldnames=fields or list(rows[0]));writer.writeheader();writer.writerows(rows)


class FileAccessGuard:
    """Audit-hook enforcement plus explicit data-path manifest, not merely a claim."""
    def __init__(self,inputs,output):
        self.inputs=inputs.resolve();self.output=output.resolve()
        metadata=self.inputs/'reconstruction-manifest.json'
        self.forbidden=Path(load(metadata).get('raw_root',self.inputs.parent/'prospective-v1-raw')) if metadata.exists() else self.inputs.parent/'prospective-v1-raw'
        self.allowed={str((self.inputs/f'window-{w}s/{s}.csv').resolve()) for w in WINDOWS for s in ('train','validation')}
        self.reads=Counter();self.denied=[]

    def check(self,path,mode='r'):
        if not isinstance(path,(str,bytes,os.PathLike)):return
        p=Path(os.fsdecode(path)).resolve()
        forbidden=(p.is_relative_to(self.forbidden) or
            (p.is_relative_to(self.inputs) and ('test' in p.parts or p.name=='test.csv')) or
            any(__import__('re').fullmatch(r'prospective-v1-(normal|slow|low|medium|high)-(10|11|12)',part) for part in p.parts))
        if forbidden:
            self.denied.append(str(p));raise PermissionError('Prospective raw/test access forbidden')
        if p.is_relative_to(self.inputs):
            if isinstance(mode,str) and any(x in mode for x in ('w','a','+','x')):
                raise PermissionError('Reconstruction inputs are read-only')
            self.reads[str(p)]+=1

    def hook(self,event,args):
        if event=='open':self.check(args[0],args[1])


def metrics(labels,predictions):
    counts=Counter(zip(map(int,labels),map(int,predictions)))
    tn,fp,fn,tp=[counts[x] for x in ((0,0),(0,1),(1,0),(1,1))]
    n=tn+fp+fn+tp
    return dict(TP=tp,TN=tn,FP=fp,FN=fn,precision=tp/(tp+fp) if tp+fp else 0.0,
        recall=tp/(tp+fn) if tp+fn else 0.0,f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0.0,
        false_positive_rate=fp/(fp+tn) if fp+tn else None,accuracy=(tp+tn)/n if n else None,
        samples=n,positive_samples=tp+fn,negative_samples=tn+fp,
        precision_defined=bool(tp+fp),recall_defined=bool(tp+fn),
        confusion_matrix=[[tn,fp],[fn,tp]])


def load_split(root,width,split):
    require(split in ('train','validation'),'Only train/validation data permitted')
    path=root/f'window-{width}s/{split}.csv'
    with path.open(newline='',encoding='utf-8') as handle:
        reader=csv.DictReader(handle);rows=list(reader)
        require(set(FEATURES)<=set(reader.fieldnames),'Frozen feature columns missing')
    require(rows and all(r['split']==split and int(r['nominal_window_s'])==width for r in rows),'Mixed split/window')
    require(all(r['classification_eligible']=='True' for r in rows),'Ineligible classification row')
    require(len({r['sample_id'] for r in rows})==len(rows),'Duplicate sample ID')
    require(all(r['category'] in CATEGORIES and int(r['label']) in (0,1) for r in rows),'Category/label schema')
    matrix=pd.DataFrame([[float(r[k]) for k in FEATURES] for r in rows],columns=FEATURES,dtype=np.float64)
    require(np.isfinite(matrix.to_numpy()).all() and (matrix.to_numpy()>=0).all(),'Invalid feature values')
    require(all(float(r[k]).is_integer() for r in rows for k in FEATURES[3:]),'Noninteger counter feature')
    return rows,matrix,np.asarray([int(r['label']) for r in rows],dtype=np.int64)


def forest_fingerprint(model):
    h=hashlib.sha256()
    for tree in model.estimators_:
        state=tree.tree_
        for key in ('children_left','children_right','feature','threshold','value','n_node_samples','weighted_n_node_samples'):
            value=np.asarray(getattr(state,key))
            h.update(key.encode()+str(value.dtype).encode()+str(value.shape).encode()+value.tobytes())
    return h.hexdigest()


def event_analysis(events,rows,predictions,split='validation'):
    actual=[e for e in events if e['split']==split and e['actual_attack_event']]
    require(len(actual)==9 and len({e['trial_id'] for e in actual})==9,'Validation attack event count mismatch')
    output=[]
    for event in actual:
        truth=event['ground_truth'];a,b=truth['actualStartMonotonicNs'],truth['actualEndMonotonicNs']
        eligible=[]
        for row,prediction in zip(rows,predictions):
            if row['trial_id']!=event['trial_id']:continue
            start,end=int(row['window_start_ns']),int(row['window_end_ns'])
            positive=int(row['label'])==1
            require(positive==bool(start<b and end>a),'Event/source label mismatch')
            require(not(start<b<end),'Closure-excluded group entered classification')
            if positive:eligible.append((row,int(prediction)))
        detected=[r for r,p in eligible if p==1]
        first=min(detected,key=lambda r:(int(r['feature_available_ns']),int(r['window_end_ns']),r['sample_id'])) if detected else None
        if first:
            require(int(first['feature_available_ns'])>=int(first['window_end_ns'])>a,'Invalid offline availability timing')
        output.append(dict(trial_id=event['trial_id'],category=event['category'],attack_start_ns=a,attack_end_ns=b,
            eligible_positive_windows=len(eligible),covered=bool(eligible),detected=bool(first),
            first_positive_sample_id=first['sample_id'] if first else None,
            first_positive_window_end_ns=int(first['window_end_ns']) if first else None,
            first_positive_feature_available_ns=int(first['feature_available_ns']) if first else None,
            window_end_delay_seconds=(int(first['window_end_ns'])-a)/1e9 if first else None,
            feature_available_delay_seconds=(int(first['feature_available_ns'])-a)/1e9 if first else None,
            miss_reason=None if first else 'source_window_coverage' if not eligible else 'conditional_classifier_miss'))
    covered=sum(r['covered'] for r in output);detected=sum(r['detected'] for r in output)
    delays=[r for r in output if r['detected']]
    return output,dict(total_attack_events=len(output),covered_attack_events=covered,
        zero_coverage_events=len(output)-covered,detected_events=detected,
        source_window_coverage=covered/len(output),conditional_detector_event_recall=detected/covered if covered else None,
        end_to_end_offline_event_recall=detected/len(output),
        median_window_end_delay_seconds=float(np.median([r['window_end_delay_seconds'] for r in delays])) if delays else None,
        median_feature_available_delay_seconds=float(np.median([r['feature_available_delay_seconds'] for r in delays])) if delays else None,
        delay_denominator_detected_events=len(delays))


def prediction_records(rows,predictions,probabilities):
    keys=('sample_id','trial_id','split','category','scenario_mode','nominal_window_s','window_start_ns','window_end_ns',
          'feature_available_ns','label','first_source_sequence_id','last_source_sequence_id')
    return [dict({k:r[k] for k in keys},prediction=int(p),attack_probability=float(s)) for r,p,s in zip(rows,predictions,probabilities)]


def select_candidate(candidates):
    return max(candidates,key=lambda c:c['splits']['validation']['f1'])


def compare(inputs,output):
    inputs=inputs.resolve();output=output.absolute()
    require(not output.exists() and not output.resolve().is_relative_to(inputs)
            and not output.resolve().is_relative_to(inputs.parent/'prospective-v1-raw'),'Output must be new and separate')
    guard=FileAccessGuard(inputs,output);sys.addaudithook(guard.hook)
    before={str(p.relative_to(inputs)):sha(p) for p in sorted(inputs.rglob('*')) if p.is_file()}
    audit=load(inputs/'reconstruction-audit.json');manifest=load(inputs/'reconstruction-manifest.json')
    require(audit['status']=='PASS' and audit['heldout_raw_files_read']==0 and audit['heldout_output_samples']==0,'Reconstruction audit required')
    require(audit['classifier_features']==FEATURES and manifest['policy']['features']==FEATURES,'Frozen feature contract mismatch')
    require(manifest['policy']['windows']==list(WINDOWS),'Window contract mismatch')
    for name,h in manifest['output_sha256'].items():require(sha(inputs/name)==h,'Reconstruction output checksum mismatch')
    events=records(inputs/'workload-events.jsonl')
    require(len(events)==45 and all(e['split'] in ('train','validation') for e in events),'Unintended event catalogue data')
    trial_ids={s:{e['trial_id'] for e in events if e['split']==s} for s in ('train','validation')}
    require(len(trial_ids['train'])==30 and len(trial_ids['validation'])==15 and not trial_ids['train']&trial_ids['validation'],
            'Trial-level leakage')
    output.mkdir(parents=True,exist_ok=False)
    all_results=[];summary_rows=[];candidate_rows=[];category_rows=[];event_rows=[];event_summary_rows=[];importance_rows=[];fits=[]
    for width in WINDOWS:
        split_data={s:load_split(inputs,width,s) for s in ('train','validation')}
        for split,(rows,matrix,labels) in split_data.items():
            require({r['trial_id'] for r in rows}==trial_ids[split],'Missing/cross-split trial in CSV')
        train_rows,X_train,y_train=split_data['train'];val_rows,X_val,y_val=split_data['validation']
        require(not {r['sample_id'] for r in train_rows}&{r['sample_id'] for r in val_rows},'Sample leakage')
        folder=output/f'window-{width}s';folder.mkdir()
        candidates=[]
        for candidate_id,params in enumerate(CANDIDATES,1):
            model=RandomForestClassifier(**params,**COMMON)
            # The only fit call: X_train contains exactly the five frozen columns.
            model.fit(X_train,y_train)
            require(list(model.feature_names_in_)==FEATURES and model.n_features_in_==5,'Model feature mismatch')
            fingerprint=forest_fingerprint(model)
            fit=dict(nominal_window_s=width,candidate_id=candidate_id,fit_split='train',fit_samples=len(train_rows),
                fit_trial_ids=sorted(trial_ids['train']),fit_sample_ids_sha256=canonical([r['sample_id'] for r in train_rows]),
                validation_sample_ids_sha256=canonical([r['sample_id'] for r in val_rows]),feature_columns=FEATURES,
                preprocessing='none; finite numeric float64 in source CSV order',forest_fingerprint=fingerprint)
            fits.append(fit)
            dest=folder/f'candidate-{candidate_id}';dest.mkdir()
            result=dict(candidate_id=candidate_id,parameters=params,full_parameters=model.get_params(),splits={},categories={})
            predictions={}
            for split,(rows,matrix,labels) in split_data.items():
                pred=model.predict(matrix);prob=model.predict_proba(matrix)[:,list(model.classes_).index(1)]
                predictions[split]=pred
                score=metrics(labels,pred);result['splits'][split]=score
                candidate_rows.append(dict(nominal_window_s=width,candidate_id=candidate_id,split=split,
                    **{k:v for k,v in score.items() if k!='confusion_matrix'}))
                result['categories'][split]={}
                for category in CATEGORIES:
                    indices=[i for i,r in enumerate(rows) if r['category']==category]
                    detail=metrics(labels[indices],pred[indices]);result['categories'][split][category]=detail
                    category_rows.append(dict(nominal_window_s=width,candidate_id=candidate_id,split=split,category=category,
                                             **{k:v for k,v in detail.items() if k!='confusion_matrix'}))
                write_csv(dest/(split+'-predictions.csv'),prediction_records(rows,pred,prob))
            per_event,event_score=event_analysis(events,val_rows,predictions['validation'])
            result['validation_events']=event_score
            event_rows.extend(dict(nominal_window_s=width,candidate_id=candidate_id,**r) for r in per_event)
            event_summary_rows.append(dict(nominal_window_s=width,candidate_id=candidate_id,**event_score))
            result['feature_importances']=dict(zip(FEATURES,map(float,model.feature_importances_)))
            importance_rows.extend(dict(nominal_window_s=width,candidate_id=candidate_id,feature=k,importance=v)
                                   for k,v in result['feature_importances'].items())
            joblib.dump(dict(model=model,features=FEATURES,window_seconds=width,parameters=params,
                             policy_sha256=manifest['policy_sha256'],fit_provenance=fit,
                             purpose='train-validation comparison only; not final deployment'),dest/'model.joblib',compress=3)
            write_json(dest/'metrics.json',result);write_json(dest/'events.json',per_event)
            candidates.append(result)
        selected=select_candidate(candidates)  # Stable first-in-list tie.
        selection=dict(candidate_id=selected['candidate_id'],hyperparameters=selected['parameters'],
                       rule='maximum validation F1; earliest historical candidate on exact tie',
                       selects_window=False)
        write_json(folder/'selection.json',selection)
        score=selected['splits']['validation'];ev=selected['validation_events']
        summary_rows.append(dict(nominal_window_s=width,comparison_group='primary' if width<=10 else 'exploratory',
            selected_candidate=selected['candidate_id'],n_estimators=selected['parameters']['n_estimators'],
            max_depth=selected['parameters']['max_depth'],min_samples_leaf=selected['parameters']['min_samples_leaf'],
            **{k:v for k,v in score.items() if k!='confusion_matrix'},**ev))
        all_results.append(dict(nominal_window_s=width,comparison_group='primary' if width<=10 else 'exploratory',
                                selection=selection,candidates=candidates))
        print(json.dumps(dict(window_s=width,selected_candidate=selected['candidate_id'],validation=score,events=ev)),flush=True)
    after={str(p.relative_to(inputs)):sha(p) for p in sorted(inputs.rglob('*')) if p.is_file()}
    require(before==after,'Reconstruction inputs changed')
    require(not guard.denied,'Forbidden access attempted')
    selected_ids={r['nominal_window_s']:r['selection']['candidate_id'] for r in all_results}
    for rows in (candidate_rows,category_rows,event_rows,event_summary_rows,importance_rows):
        for row in rows:row['selected_at_window']=row['candidate_id']==selected_ids[row['nominal_window_s']]
    for name,rows in [('rf-window-validation-summary.csv',summary_rows),('candidate-metrics.csv',candidate_rows),
                      ('category-metrics.csv',category_rows),('event-metrics.csv',event_summary_rows),
                      ('per-event-detections.csv',event_rows),('feature-importances.csv',importance_rows)]:write_csv(output/name,rows)
    write_csv(output/'selected-category-metrics.csv',[r for r in category_rows if r['split']=='validation' and r['selected_at_window']])
    write_csv(output/'selected-feature-importances.csv',[r for r in importance_rows if r['selected_at_window']])
    write_csv(output/'selected-per-event-detections.csv',[r for r in event_rows if r['selected_at_window']])
    report=dict(schema='prospective-rf-validation-comparison-v1',features=FEATURES,windows=list(WINDOWS),candidates=CANDIDATES,
        common_parameters=COMMON,preprocessing='none; source CSV order; float64',selection_rule='validation F1; first candidate on tie',
        final_window_selected=False,heldout_used=False,results=all_results,
        event_definition='positive prediction on an eligible source-positive window from the same validation event/trial',
        delay_definition='earliest detected group by feature_available_ns; report window_end and availability minus attack start',
        limitations=['Offline reconstructed source timing only; not live NDT synchronization latency.',
                     'Validation is used for RF candidate selection, so selected validation scores are descriptive and optimistic.',
                     'Only nine independent validation attack events; zero-coverage events remain in the all-event denominator.',
                     'Undefined zero-denominator precision/recall use historical zero_division=0 with explicit defined flags.',
                     'Per-category recall with no positive examples is not meaningful.'])
    write_json(output/'comparison.json',report)
    provenance=dict(input_root=str(inputs),input_sha256=before,input_hashes_unchanged=True,
        policy_sha256=manifest['policy_sha256'],training_trial_ids=sorted(trial_ids['train']),
        validation_trial_ids=sorted(trial_ids['validation']),fits=fits,features=FEATURES,
        file_access_guard=dict(forbidden_raw_root=str(guard.forbidden),denied_attempts=guard.denied,
                               reconstruction_file_opens=dict(guard.reads)),
        python=sys.version,platform=platform.platform(),versions=dict(sklearn=sklearn.__version__,numpy=np.__version__,
            pandas=pd.__version__,joblib=joblib.__version__),script_sha256=sha(Path(__file__)),command=sys.argv,
        code_revision=__import__('subprocess').check_output(['git','-C',str(Path(__file__).parent),'rev-parse','HEAD'],text=True).strip(),
        output_sha256={str(p.relative_to(output)):sha(p) for p in output.rglob('*') if p.is_file()})
    write_json(output/'provenance.json',provenance)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--inputs',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path);a=p.parse_args();compare(a.inputs,a.output)
