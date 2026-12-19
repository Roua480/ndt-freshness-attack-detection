"""Fixed-configuration exploratory classification. Does not alter deployed detector."""
import argparse
import hashlib
import importlib.metadata
import json
import platform
import subprocess
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix

from reconstruct_windows import FEATURES, WINDOWS, POLICY_SHA, require

PARAMETERS=dict(n_estimators=200,max_depth=4,min_samples_leaf=2,class_weight='balanced',random_state=499,n_jobs=-1)


def metrics(frame,pred):
    tn,fp,fn,tp=map(int,confusion_matrix(frame['label'],pred,labels=[0,1]).ravel())
    ratio=lambda a,b:a/b if b else None
    return dict(samples=len(frame),benign=int((frame.label==0).sum()),malicious=int((frame.label==1).sum()),
                TN=tn,FP=fp,FN=fn,TP=tp,precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),
                f1=ratio(2*tp,2*tp+fp+fn),false_positive_rate=ratio(fp,fp+tn),
                independent_trials=int(frame.trial_id.nunique()),
                independent_attack_trials=int(frame.loc[frame['mode']=='attack','trial_id'].nunique()),
                attack_trials_with_positive_windows=int(frame.loc[frame.label==1,'trial_id'].nunique()))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--datasets',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--baseline-root',type=Path,required=True)
    args=parser.parse_args()
    require(not args.output.exists(),'Output already exists')
    manifest=json.loads((args.datasets/'reconstruction-manifest.json').read_text())
    require(manifest['policy_sha256']==POLICY_SHA,'Policy mismatch; do not train')
    for relative,sha in manifest['output_sha256'].items():
        require(hashlib.sha256((args.datasets/relative).read_bytes()).hexdigest()==sha,'Reconstructed dataset changed')
    args.output.mkdir(parents=True,exist_ok=False)
    previous=json.loads((args.baseline_root/'metrics.json').read_text())
    report=dict(exploratory=True,scope='Offline source-window classification; no live detection-delay claim',
                parameters=PARAMETERS,features=FEATURES,policy_sha256=POLICY_SHA,models={})
    for w in WINDOWS:
        splits={s:pd.read_csv(args.datasets/f'window-{w}s'/(s+'.csv')) for s in ('train','validation','test')}
        for split,frame in splits.items():
            require(set(frame['split'])=={split} and set(frame.nominal_window_s)=={w},'Split/window mismatch')
            require(set(frame.label).issubset({0,1}),'Invalid class label')
            require(np.isfinite(frame[FEATURES].to_numpy()).all() and (frame[FEATURES]>=0).all().all(),'Invalid features')
        trial_sets=[set(f.trial_id) for f in splits.values()]
        require(all(not trial_sets[i]&trial_sets[j] for i in range(3) for j in range(i)), 'Trial leakage')
        model=RandomForestClassifier(**PARAMETERS)
        model.fit(splits['train'][FEATURES],splits['train'].label)
        folder=args.output/f'window-{w}s';folder.mkdir()
        bundle=dict(model=model,features=FEATURES,nominal_window_s=w,policy_sha256=POLICY_SHA,parameters=PARAMETERS)
        joblib.dump(bundle,folder/'model.joblib')
        result=dict(splits={},by_scenario={},feature_importances=dict(zip(FEATURES,map(float,model.feature_importances_))))
        for split,frame in splits.items():
            pred=model.predict(frame[FEATURES])
            result['splits'][split]=metrics(frame,pred)
            result['by_scenario'][split]={mode:metrics(frame.loc[mask],pred[mask]) for mode in ('normal','legitimate-slow','attack')
                                          if (mask:=(frame['mode']==mode).to_numpy()).any()}
            output=frame.copy();output['prediction']=pred
            output.to_csv(folder/(split+'_predictions.csv'),index=False)
            print(json.dumps(dict(window_s=w,split=split,**result['splits'][split])),flush=True)
        if w==1:
            result['previous_baseline_comparison']={s:all(result['splits'][s][k]==v for k,v in previous['splits'][s].items()) for s in splits}
            identical={}
            for split in splits:
                old=pd.read_csv(args.baseline_root/(split+'_predictions.csv'))
                new=pd.read_csv(folder/(split+'_predictions.csv'))
                columns=['trial_id','sequence_id','label','prediction']
                identical[split]=old[columns].equals(new[columns])
            result['previous_prediction_rows_identical']=identical
        report['models'][str(w)]=result
        (folder/'metrics.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    report['provenance']=dict(python=platform.python_version(),packages={p:importlib.metadata.version(p) for p in ('numpy','pandas','scikit-learn','joblib')},
                              git_head=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                              source_sha256={n:hashlib.sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in ('reconstruct_windows.py','compare_window_forests.py')},
                              dataset_manifest_sha256=hashlib.sha256((args.datasets/'reconstruction-manifest.json').read_bytes()).hexdigest())
    (args.output/'comparison.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':main()
