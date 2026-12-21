"""Supplementary descriptive support diagnostics; no fit, prediction or tuning."""
import argparse,csv,json
from collections import defaultdict
from pathlib import Path


def support(rows,features,age_bin=None):
    groups=defaultdict(lambda:dict(labels=set(),trials=set(),rows=0))
    for r in rows:
        values=[]
        for f in features:
            x=float(r[f])
            # Fixed diagnostic bin only; original feature values are unchanged.
            if f=='max_incomplete_age_seconds' and age_bin:x=int(x/age_bin)
            values.append(x)
        item=groups[tuple(values)];item['labels'].add(int(r['label']));item['trials'].add(r['trialId']);item['rows']+=1
    shared=[v for v in groups.values() if len(v['labels'])>1]
    return dict(features=features,ageBinSeconds=age_bin,distinctSupportCells=len(groups),
        cellsWithBothLabels=len(shared),rowsInBothLabelCells=sum(v['rows'] for v in shared),
        trialsRepresentedInSharedCells=len(set().union(*(v['trials'] for v in shared))) if shared else 0,
        interpretation='Descriptive sample support only; no classifier or generalization claim')


def run(directory):
    policy=dict(schema='support-diagnostics-v1',candidateWindows=[1,6],
        populations='eligible foreground slow/attack observations; normal reference excluded',
        groups=[['active_http_connections','incomplete_http_requests'],
                ['active_http_connections','incomplete_http_requests','accepted_connections_per_window','completed_requests_per_window'],
                ['active_http_connections','incomplete_http_requests','max_incomplete_age_seconds']],
        fixedAgeBinsSeconds=[None,1.0],binPurpose='Descriptive resolution sensitivity, not model preprocessing')
    data=list(csv.DictReader((directory/'feature-evidence.csv').open()))
    results={}
    for w in (1,6):
        rows=[r for r in data if int(r['window'])==w and r['eligible']=='True' and r['foreground']=='True' and r['category']!='normal']
        results[str(w)]=[support(rows,f,bin) for f in policy['groups'] for bin in
            ([None,1.0] if 'max_incomplete_age_seconds' in f else [None])]
    with (directory/'joint-support-diagnostics.json').open('x') as f:json.dump(dict(policy=policy,results=results),f,indent=2);f.write('\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);run(p.parse_args().directory)
