"""Write-once corrected selection and controlled, no-fit held-out evaluation."""
import argparse,json,os,shutil,sys,time
from collections import Counter
from pathlib import Path
import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestClassifier
from corrected_detector_analysis import ROOT,RAW,OUTPUT
from reconstruct_prospective_windows import FEATURES,POLICY,POLICY_SHA,aggregate,load_source,require,load,sha,digest
from freeze_primary_detector import write_once,snapshot,UNITS
from compare_prospective_rf_windows import metrics,event_analysis,write_csv
from lr_operational_policy import operational_events,augment_policy_a,POLICY as EVENT_POLICY
from verify_lr_rf_comparison import independent_b
from revised_workload_contract import git_as_owner
from evaluate_frozen_heldout import HeldoutGuard,matrix,forbid_fit

DEST=ROOT.parent/'corrected-frozen-detector-v1'

def ranked(report):
    rows=[]
    for w in report['windows']:
        for name,d in w['detectors'].items():
            b=d['policy_B'];m=d['classification_eligible_sample_metrics'];c=d['categories']
            rank=(-b['detected_events'],c['slow']['false_positive_rate'],c['normal']['false_positive_rate'],
                  -m['f1'],b['median_feature_available_delay_seconds'] if b['detected_events'] else float('inf'),
                  w['window_s'],0 if name=='LR' else 1)
            rows.append((rank,w['window_s'],name,d))
    return sorted(rows,key=lambda r:r[0])

def check_bundle(record):
    require(sha(Path(record['model_path']))==record['model_sha256'],'Model hash changed')
    b=joblib.load(record['model_path']);m=b['model']
    require(b['features']==FEATURES and b['window_s']==record['nominal_window_s'],'Feature/window mismatch')
    require(list(m.feature_names_in_)==FEATURES and list(m.classes_)==[0,1],'Feature order/classes mismatch')
    require(isinstance(m,Pipeline) and isinstance(m[-1],LogisticRegression) and isinstance(m[0],StandardScaler),
            'Expected selected LR pipeline')
    require(m[-1].get_params()==record['parameters'],'LR parameter mismatch')
    require(b['fit_provenance']['fit_split']=='train','Non-training model fit')
    return m

def verify_selection():
    r=load(DEST/'selection.json');seal=load(DEST/'selection-seal.json')
    require(sha(DEST/'selection.json')==seal['selection_sha256'],'Selection changed')
    require(r['features']==FEATURES and r['aggregation_policy_sha256']==POLICY_SHA and r['event_policy']==EVENT_POLICY,
            'Frozen semantics changed')
    for name,h in r['code_sha256'].items():require(sha(ROOT/name)==h,'Frozen evaluation code changed')
    for directory,hashes in r['frozen_snapshots'].items():require(snapshot(Path(directory))==hashes,'Frozen input changed')
    require(all(not (DEST/n).stat().st_mode&0o222 for n in ('selection.json','selection-seal.json','model.joblib')),
            'Selection artifacts must remain read-only')
    check_bundle(r)
    return r,seal

def freeze():
    def deny_raw(event,args):
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            require(not Path(os.fsdecode(args[0])).resolve().is_relative_to(RAW),'Raw reads forbidden during freeze')
    sys.addaudithook(deny_raw)
    require(not git_as_owner(ROOT,'status','--porcelain'),'Clean source checkout required')
    r=load(OUTPUT/'LR-RF/comparison.json');audit=load(OUTPUT/'leakage-shortcut-audit.json')
    require(not r['heldout_used'] and audit['heldoutObservationsOpened']==0,'Test influenced comparison')
    require(load(OUTPUT/'LR-RF/verification.json')['status']=='PASS','Independent replay required')
    best=ranked(r)[0];_,width,name,d=best
    require(name=='LR' and width==1 and d['selected_C']==.1,'Unexpected selection: review required')
    require(d['policy_B']['detected_events']>0,'No useful event detections')
    source=OUTPUT/'LR-RF'/f'window-{width}s'/f'lr-C-{d["selected_C"]:g}'/'model.joblib'
    provenance=load(OUTPUT/'LR-RF/provenance.json')
    DEST.mkdir(exist_ok=False);shutil.copyfile(source,DEST/'model.joblib');(DEST/'model.joblib').chmod(0o444)
    bundle=joblib.load(source)
    record=dict(schema='corrected-frozen-detector-v1',classifier='LogisticRegression',nominal_window_s=width,
        model_path=str(DEST/'model.joblib'),model_sha256=sha(source),original_model_path=str(source),
        features=FEATURES,units=UNITS,parameters=bundle['model'][-1].get_params(),
        preprocessing='StandardScaler fitted on training only; existing artifact, no refit',
        threshold=dict(attack_probability=.5,tie='class 0',implementation='unchanged sklearn Pipeline.predict'),
        aggregation_policy=POLICY,aggregation_policy_sha256=POLICY_SHA,event_policy=EVENT_POLICY,
        training_trial_ids=provenance['training_trial_ids'],validation_trial_ids=provenance['validation_trial_ids'],
        selection_policy=load(OUTPUT/'selection-policy.json'),selection_policy_sha256=sha(OUTPUT/'selection-policy.json'),
        rationale='First in predeclared lexicographic validation ranking; no held-out access or final refit',
        limitations=['All three legitimate-slow validation sessions raise false alerts.',
            '45 of 46 active slow decision opportunities are positive; background dilutes whole-trial FPR.',
            'Features primarily identify incomplete HTTP state, not malicious intent.',
            'Training slow holds 10/15 seconds; validation holds 15 seconds.',
            'Nine independent validation attacks; offline delay is not live NDT latency.'],
        leakage_audit_sha256=sha(OUTPUT/'leakage-shortcut-audit.json'),
        foreground_specificity_audit_sha256=sha(OUTPUT/'foreground-specificity-audit.json'),
        frozen_snapshots={str(OUTPUT/'reconstruction'):snapshot(OUTPUT/'reconstruction'),
                          str(OUTPUT/'RF'):snapshot(OUTPUT/'RF'),str(OUTPUT/'LR-RF'):snapshot(OUTPUT/'LR-RF')},
        source_revision=git_as_owner(ROOT,'rev-parse','HEAD'),collection_revision='d18006908f4a64678afbb34c2853d4431db3ede4',
        manifest_sha256='d5616c22a609794d121971459eb454868d19ff78e39521466742cf736a5d7113',
        code_sha256={n:sha(ROOT/n) for n in ('corrected_frozen_detector.py','reconstruct_prospective_windows.py',
            'lr_operational_policy.py','verify_lr_rf_comparison.py')},frozen_unix_ns=time.time_ns(),
        validation_selected_metrics=d,heldout_model_data_access_before_freeze=False)
    write_once(DEST/'selection.json',record,readonly=True)
    write_once(DEST/'selection-seal.json',dict(selection_sha256=sha(DEST/'selection.json'),
        verified_before_test_unix_ns=time.time_ns()),readonly=True)
    verify_selection();print(json.dumps(dict(status='FROZEN',model_sha256=record['model_sha256'],directory=str(DEST))))

def evaluate():
    r,seal=verify_selection();dest=DEST/'evaluation';dest.mkdir(exist_ok=False);dest.chmod(0o700)
    log=(dest/'heldout-access.jsonl').open('x');guard=HeldoutGuard(RAW,r,seal,DEST,log);sys.addaudithook(guard.hook)
    for cls in (RandomForestClassifier,LogisticRegression,Pipeline,StandardScaler):cls.fit=forbid_fit
    plan=load(RAW/'plan.json');require(plan['sourceRevision']==r['collection_revision'] and
        plan['manifestSha256']==r['manifest_sha256'],'Frozen plan mismatch')
    specs=[s for s in plan['manifest']['trials'] if s['split']=='test']
    require(len(specs)==15 and Counter(s['category'] for s in specs)=={c:3 for c in ('normal','slow','low','medium','high')},'Held-out identities mismatch')
    accepted={};previous=None
    for i,path in enumerate(sorted((RAW/'ledger').glob('*.json')),1):
        env=load(path);event=env['event']
        require(path.name==f'{i:06}.json' and event['previousSha256']==previous and digest(event)==env['sha256'],'Ledger integrity')
        previous=env['sha256']
        if event['kind']=='attempt_finished' and event['valid']:
            require(event['trialId'] not in accepted,'Duplicate valid attempt');accepted[event['trialId']]=event
    hashes={};accesses=set();groups=[];events=[];sources={};audits=[]
    import reconstruct_prospective_windows as reconstruction
    # Reuse unchanged source validator with the independently frozen V2 collection identity.
    reconstruction.COLLECTION_REVISION=r['collection_revision'];reconstruction.MANIFEST_SHA=r['manifest_sha256']
    for s in specs:
        e=accepted[s['trialId']];path=RAW/'prospective'/s['trialId']/e['attemptId']
        names=['attempt.json','run/integration-results.json','run/collector.jsonl','run/labeled-service-A.csv']
        if s['mode']!='normal':names+=['run/probe-ground-truth.json']
        guard.allowed.update((path/n).resolve() for n in names)
        obs,truth,ctx,original,ch=load_source(RAW,s,e,hashes,accesses,allowed_splits=('test',))
        rows,a=aggregate(obs,s,truth,ctx,r['nominal_window_s'],ch,allowed_splits=('test',));groups+=rows;audits.append(a)
        result=load(path/'run/integration-results.json')
        sources[s['trialId']]=dict(observations={o['sequenceId']:o for o in obs},measurement_end_ns=result['measurementEndMonotonicNs'])
        if truth:require(result['measurementStartMonotonicNs']<=truth['actualStartMonotonicNs']<truth['actualEndMonotonicNs']<=result['measurementEndMonotonicNs'],'Incomplete truth horizon')
        events.append(dict(trial_id=s['trialId'],split='test',category=s['category'],mode=s['mode'],actual_attack_event=s['mode']=='attack',ground_truth=truth))
    require(len({g['trial_id'] for g in groups})==15 and sum(e['actual_attack_event'] for e in events)==9,'Incomplete trials/events')
    model=check_bundle(r);X=matrix(groups);pred=model.predict(X);prob=model.predict_proba(X)[:,1]
    require(np.array_equal(pred,(prob>.5).astype(int)),'Threshold discrepancy')
    # Independent probability replay uses frozen scaler and coefficients; no sklearn predict calls.
    scaler=model[0];lr=model[-1];z=((X.to_numpy()-scaler.mean_)/scaler.scale_)@lr.coef_[0]+lr.intercept_[0]
    replay_prob=1/(1+np.exp(-z))
    require(np.allclose(prob,replay_prob,atol=1e-12,rtol=1e-12) and np.array_equal(pred,(z>0).astype(int)),'Independent prediction replay mismatch')
    eligible=[g for g in groups if g['classification_eligible']];ep=np.asarray([p for g,p in zip(groups,pred) if g['classification_eligible']])
    score=metrics(np.asarray([g['label'] for g in eligible]),ep)
    cats={c:metrics(np.asarray([g['label'] for g in eligible if g['category']==c]),np.asarray([p for g,p in zip(eligible,ep) if g['category']==c])) for c in ('normal','slow','low','medium','high')}
    ae,am=event_analysis(events,eligible,ep,split='test');ae,am=augment_policy_a(ae,am)
    be,bm=operational_events(events,groups,pred,sources,split='test');ib,im=independent_b(events,groups,pred,sources,split='test')
    require(be==ib and bm==im,'Independent event attribution replay mismatch')
    write_once(dest/'all-windows.json',[dict(g,prediction=int(p),attack_probability=float(q)) for g,p,q in zip(groups,pred,prob)])
    write_once(dest/'policy-A-events.json',ae);write_once(dest/'policy-B-events.json',be);write_once(dest/'reconstruction-audit.json',audits)
    report=dict(status='PASS',independent_heldout=True,no_fit=True,no_reselection=True,nominal_window_s=r['nominal_window_s'],
        classifier=r['classifier'],test_trials=15,actual_attack_events=9,model_sha256=r['model_sha256'],
        sample_metrics=score,category_metrics=cats,policy_A=am,policy_B=bm,source_observations=sum(a['source_observations'] for a in audits),
        all_completed_windows=len(groups),classification_eligible_windows=len(eligible),
        closure_excluded_windows=len(groups)-len(eligible),incomplete_tail_observations=sum(a['incomplete_tail_observations'] for a in audits),
        timing='Offline source feature-ready opportunity; not live NDT latency',independent_prediction_and_event_replay='PASS')
    for name,h in hashes.items():require(sha(RAW/name)==h,'Frozen raw changed')
    verify_selection();require(not guard.denied,'Forbidden access attempted')
    write_once(dest/'results.json',report)
    write_once(dest/'provenance.json',dict(selection_sha256=seal['selection_sha256'],selection_frozen_unix_ns=r['frozen_unix_ns'],
        first_heldout_access_unix_ns=min(a['requested_unix_ns'] for a in guard.accesses),raw_sha256=hashes,
        test_trial_ids=[s['trialId'] for s in specs],denied_accesses=guard.denied,source_revision=r['source_revision']))
    # Publish metrics only; reconstructed held-out observations remain root-protected.
    write_once(DEST/'heldout-results.json',report);print(json.dumps(report,indent=2));log.close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--freeze',action='store_true');p.add_argument('--evaluate',action='store_true');a=p.parse_args()
    if a.freeze:freeze()
    elif a.evaluate:evaluate()
