#!/usr/bin/env python3
"""Write-once RF W=6 selection. This command forbids all raw-dataset reads."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import joblib
from reconstruct_prospective_windows import FEATURES,POLICY,POLICY_SHA,require,sha,load
from lr_operational_policy import POLICY as EVENT_POLICY

START='0a029c6f0b9c136be14aaba749a2efa7cfe687cb'
PARAMETERS=dict(n_estimators=200,max_depth=4,min_samples_leaf=2,class_weight='balanced',random_state=499)
UNITS=['connections','requests','seconds','count/actual window','count/actual window']


def write_once(path,value,readonly=False):
    data=(json.dumps(value,indent=2,allow_nan=False)+'\n').encode()
    with path.open('xb') as handle:
        handle.write(data);handle.flush();os.fsync(handle.fileno())
    if readonly:path.chmod(0o444)
    return hashlib.sha256(data).hexdigest()


def snapshot(root):
    return {p.relative_to(root).as_posix():sha(p) for p in sorted(root.rglob('*')) if p.is_file()}


def check_model(path):
    bundle=joblib.load(path);model=bundle['model']
    require(bundle['features']==FEATURES and bundle['window_seconds']==6,'Selected model/schema incompatible')
    require(list(model.feature_names_in_)==FEATURES and list(model.classes_)==[0,1],'Model feature/classes incompatible')
    require(all(model.get_params()[k]==v for k,v in PARAMETERS.items()),'Selected RF parameters incompatible')
    fit=bundle['fit_provenance']
    require(fit['fit_split']=='train','Selected RF was not training-only')
    return bundle


def verify_selection(output):
    record=load(output/'selection.json');seal=load(output/'selection-seal.json')
    require(sha(output/'selection.json')==seal['selection_sha256'],'Selection record changed')
    require(record['classifier']=='RandomForestClassifier' and record['nominal_window_s']==6 and
            record['features']==FEATURES and record['parameters']==PARAMETERS,'Selection contract mismatch')
    require(record['threshold']==dict(attack_probability=0.5,tie='class 0',implementation='unchanged sklearn RandomForestClassifier.predict'),
            'Selection threshold mismatch')
    require(sha(Path(record['model_path']))==record['model_sha256'],'Selected artifact changed: stop, never retrain')
    require(record['aggregation_policy_sha256']==POLICY_SHA and record['event_policy']==EVENT_POLICY,'Frozen policies changed')
    require(not ((output/'selection.json').stat().st_mode&0o222) and not ((output/'selection-seal.json').stat().st_mode&0o222),
            'Selection/seal must remain read-only')
    for name,h in record['evaluation_code_sha256'].items():
        require(sha(Path(__file__).parent/name)==h,'Evaluation tooling changed since selection freeze')
    return record,seal


def freeze(base,output):
    base=base.resolve();output=output.absolute();code=Path(__file__).parent.resolve()
    raw=base/'prospective-v1-raw';rf=base/'prospective-rf-window-comparison-v1'
    reconstruction=base/'prospective-window-reconstruction-v1';comparison=base/'prospective-lr-rf-comparison-v1'
    require(not output.exists() and output.parent.resolve()==base,'Use new versioned sibling output')
    def hook(event,args):
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0])).resolve()
            if p.is_relative_to(raw):raise PermissionError('No raw access before selection freeze')
    sys.addaudithook(hook)
    revision=subprocess.check_output(['git','-C',str(code),'rev-parse','HEAD'],text=True).strip()
    require(not subprocess.check_output(['git','-C',str(code),'status','--porcelain'],text=True),'Clean code checkout required')
    subprocess.run(['git','-C',str(code),'merge-base','--is-ancestor',START,revision],check=True)
    require(load(comparison/'verification.json')['status']=='PASS','Verified train/validation comparison required')
    summary=load(comparison/'comparison.json')
    require(summary['heldout_used'] is False and summary['features']==FEATURES,'Validation comparison contract mismatch')
    window=next(w for w in summary['windows'] if w['window_s']==6)
    model_path=rf/'window-6s/candidate-1/model.joblib';bundle=check_model(model_path)
    require(window['detectors']['RF']['selected_rf_candidate']==1,'Selected RF artifact mismatch')
    manifest=load(reconstruction/'reconstruction-manifest.json')
    require(manifest['policy']==POLICY,'Reconstruction contract mismatch')
    paths=['freeze_primary_detector.py','evaluate_frozen_heldout.py','verify_frozen_heldout.py',
           'reconstruct_prospective_windows.py','compare_prospective_rf_windows.py','lr_operational_policy.py',
           'verify_prospective_rf_windows.py','verify_lr_rf_comparison.py']
    created=time.time_ns()
    record=dict(schema='eece499-primary-selection-v1',created_utc=datetime.now(timezone.utc).isoformat(),created_unix_ns=created,
        approved_by='User explicitly approved RF, nominal W=6 and fixed parameters before held-out access',
        classifier='RandomForestClassifier',nominal_window_s=6,model_path=str(model_path),model_sha256=sha(model_path),
        features=FEATURES,feature_units=UNITS,parameters=PARAMETERS,full_parameters=bundle['model'].get_params(),
        threshold=dict(attack_probability=0.5,tie='class 0',implementation='unchanged sklearn RandomForestClassifier.predict'),
        aggregation_policy=POLICY,aggregation_policy_sha256=POLICY_SHA,
        scope_override='Apply the same frozen W=6 grouping/features/labels to test only; original train/validation-only tool defaults stay unchanged.',
        event_policy=EVENT_POLICY,event_scope_override='Same A/B algorithms and 60-second B horizon, split=test; all nine actual events retained.',
        validation_only_justification=dict(metrics=window['detectors']['RF'],
            rationale='User chose six seconds within primary 6–10 s range: validated F1=1, FPR=0, 9/9 active events; no test evidence considered.',
            LR_validation_retained=True,comparison_path=str(comparison),comparison_sha256=sha(comparison/'comparison.json')),
        fit_provenance=bundle['fit_provenance'],source_revisions=dict(start=START,selection_tool=revision,
            collection=manifest['source_collection_revision'],reconstruction=manifest['reconstruction_source_revision'],
            RF=load(rf/'provenance.json')['code_revision'],LR_comparison=load(comparison/'provenance.json')['source_revision']),
        frozen_snapshots={str(root):snapshot(root) for root in (reconstruction,rf,comparison)},
        evaluation_code_sha256={name:sha(code/name) for name in paths},heldout_observation_files_opened=0,
        no_refit=True,no_reselection_after_test=True)
    output.mkdir(exist_ok=False)
    h=write_once(output/'selection.json',record,True)
    seal=dict(selection_sha256=h,verified_before_test_unix_ns=time.time_ns(),created_unix_ns=created,
              no_raw_reads_in_freeze_process=True,immutability='Exclusive creation, mode 0444, content SHA-256. Not an OS administrator-proof immutable flag.')
    write_once(output/'selection-seal.json',seal,True)
    fd=os.open(output,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
    verify_selection(output)
    print(json.dumps(dict(status='FROZEN',output=str(output),model_sha256=record['model_sha256'],selection_sha256=h,
                          heldout_observation_files_opened=0),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();freeze(a.base,a.output)
