"""Supplemental descriptive support audit; no fitting, tuning, or held-out access."""
import csv,json,math,sys,os
from collections import Counter,defaultdict
from pathlib import Path
from corrected_detector_analysis import OUTPUT,RAW,FEATURES
from compare_prospective_rf_windows import sha
from freeze_primary_detector import write_once

def audit():
    def guard(event,args):
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0])).resolve()
            if p.is_relative_to(RAW) or p.name=='test.csv':raise PermissionError('No raw or held-out access in support audit')
    sys.addaudithook(guard);results={};hashes={}
    for width in (1,3,6,8,10,15,20,25):
        splits={}
        for split in ('train','validation'):
            p=OUTPUT/'reconstruction'/f'window-{width}s'/(split+'.csv');hashes[str(p)]=sha(p)
            rows=list(csv.DictReader(p.open()))
            for r in rows:
                assert r['split']==split
                r['label']=int(r['label'])
                for f in FEATURES:r[f]=float(r[f])
            splits[split]=rows
        variants={}
        for variant in ('exact_five','without_age_diagnostic_only','age_floor_1s_diagnostic_only'):
            def key(r):
                fs=FEATURES if variant!='without_age_diagnostic_only' else [f for f in FEATURES if f!='max_incomplete_age_seconds']
                return tuple(math.floor(r[f]) if variant=='age_floor_1s_diagnostic_only' and f=='max_incomplete_age_seconds' else r[f] for f in fs)
            supports={}
            for split,rows in splits.items():
                for scope in ('all_eligible','foreground_slow_attack'):
                    selected=rows if scope=='all_eligible' else [r for r in rows if r['category']!='normal' and r['workload_start_ns'] and
                        int(r['window_start_ns'])<int(r['workload_end_ns']) and int(r['window_end_ns'])>int(r['workload_start_ns'])]
                    groups=defaultdict(Counter)
                    for r in selected:groups[key(r)][r['label']]+=1
                    supports[split+'_'+scope]=dict(samples=len(selected),distinct_vectors=len(groups),
                        vectors_with_both_labels=sum(len(v)>1 for v in groups.values()),
                        minimum_in_sample_errors_any_deterministic_exact_key_rule=sum(min(v.values()) for v in groups.values() if len(v)>1),
                        benign_connection_support=sorted({r['incomplete_http_requests'] for r in selected if r['label']==0}),
                        attack_connection_support=sorted({r['incomplete_http_requests'] for r in selected if r['label']==1}))
            trainkeys={key(r) for r in splits['train']}
            supports['validation_keys_absent_from_training']=sum(key(r) not in trainkeys for r in splits['validation'])
            variants[variant]=supports
        results[str(width)]=variants
    assert all(sha(Path(p))==h for p,h in hashes.items())
    write_once(OUTPUT/'joint-support-supplement.json',dict(status='PASS_DESCRIPTIVE_AUDIT',heldout_access=False,
        purpose='Supplemental explanation only; not used to revise frozen selection or five-feature contract',
        interpretation='Unique continuous age values permit descriptive lookup, not generalization. Recurrent feature vectors are not copied raw observations.',
        input_sha256=hashes,windows=results))
    print(json.dumps(results['1'],indent=2))

if __name__=='__main__':audit()
