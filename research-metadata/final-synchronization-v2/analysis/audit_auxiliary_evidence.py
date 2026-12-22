"""Read-only unavailable-outcome, stale-positive and preserved-failure accounting."""
import json,sys
from pathlib import Path
from collections import Counter
OUT=Path('/home/roua-hc/EECE499/final-synchronization-analysis-v2');sys.path.insert(0,str(OUT/'analysis'))
from analyze_final import load,records,table,write,sha,BASE
r=load(OUT/'consolidated-results.json');full=load(OUT/'independently-replayed-trials.json');unavailable=[];stale=[]
for c in r['condition_order']:
    g=[a for a in full if a['conditionId']==c];counts=Counter()
    for a in g:counts.update(a['evaluation']['unavailableReadOutcomes'])
    unavailable.append(dict(condition=c,read_attempts=sum(a['evaluation']['serviceReadAttempts'] for a in g),
        completed_decisions=sum(a['evaluation']['decisions'] for a in g),**dict(counts)))
    attacks=[a for a in g if a['planned']['mode']=='attack']
    stale.append(dict(condition=c,attack_trials=12,all_current_state_false_positives=sum(a['evaluation']['currentState']['FP'] for a in attacks),
        postclosure_positive_decisions_from_attack_overlapping_snapshots=sum(a['staleAttackWindowFalsePositives'] for a in attacks)))
table('unavailable-observation-summary',unavailable);table('stale-attack-positive-summary',stale)
slow=[]
for row in r['trial_results']:
    if row['category']!='slow':continue
    p=Path(row['evidence_path'])/'run';truth=load(p/'probe-ground-truth.json');a,b=truth['actualStartMonotonicNs'],truth['actualEndMonotonicNs']
    post=[d for d in records(p/'twin-reads.jsonl') if d['streamId']=='service_A' and d['kind']=='twin_model_decision' and
        d['prediction']==1 and d['decisionEndMonotonicNs']>=b]
    overlap=sum(d['observationStartMonotonicNs']<b and d['observationEndMonotonicNs']>a for d in post)
    slow.append(dict(trial_id=row['trial_id'],condition=row['condition'],post_session_false_alerts=len(post),
        post_session_false_alerts_from_session_overlapping_snapshots=overlap))
table('slow-stale-source-evidence',slow)
failed=[]
for e in r['audit']['failed_attempts']:
    path=BASE/'main-attempts'/e['trial_id']/e['attempt_id'];errors=[]
    for name in ('delivery.jsonl','twin-reads.jsonl'):
        p=path/'run'/name
        if p.exists():errors += [x['error'] for x in records(p) if x.get('error')]
    if not errors:
        console=(path/'console.log').read_text();errors=[line for line in console.splitlines() if 'connection failed' in line]
    failed.append(dict(**e,technical_errors=errors,preserved_file_sha256={f.relative_to(BASE).as_posix():sha(f) for f in path.rglob('*') if f.is_file()}))
write('historical-invalid-attempts.json',failed)
print('AUXILIARY PASS; post-session slow alerts',sum(x['post_session_false_alerts'] for x in slow),
    'with overlapping session source',sum(x['post_session_false_alerts_from_session_overlapping_snapshots'] for x in slow))
