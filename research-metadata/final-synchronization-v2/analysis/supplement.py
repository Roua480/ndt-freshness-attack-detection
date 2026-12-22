"""Additional descriptive timing/accounting evidence; no model fitting or experiment changes."""
import sys,json,csv,statistics,hashlib
from pathlib import Path
from collections import Counter
OUT=Path('/home/roua-hc/EECE499/final-synchronization-analysis-v2')
sys.path.insert(0,str(OUT/'analysis'))
from analyze_final import records,stats,table,write,BASE,load,sha

r=load(OUT/'consolidated-results.json');slow=[];delivery=[]
for row in r['trial_results']:
    path=Path(row['evidence_path']);root=path/'run';truth=load(root/'probe-ground-truth.json') if row['mode']!='normal' else None
    if row['category']=='slow':
        ds=[d for d in records(root/'twin-reads.jsonl') if d.get('kind')=='twin_model_decision' and d['streamId']=='service_A']
        item=dict(trial_id=row['trial_id'],condition=row['condition'])
        for period,test in [('before',lambda t:t<truth['actualStartMonotonicNs']),
            ('active',lambda t:truth['actualStartMonotonicNs']<=t<truth['actualEndMonotonicNs']),('after',lambda t:t>=truth['actualEndMonotonicNs'])]:
            selected=[d for d in ds if test(d['decisionEndMonotonicNs'])]
            item[period+'_decisions']=len(selected);item[period+'_false_alerts']=sum(d['prediction']==1 for d in selected)
        assert sum(item[p+'_false_alerts'] for p in ('before','active','after'))==row['FP']
        slow.append(item)
    ev=row
    delivery.append(dict(trial_id=row['trial_id'],condition=row['condition'],**{k:ev[k] for k in ('completed','selected','accepted','configured_drops','queued','superseded','unscheduled','cancelled','repeated_decisions','decisions','unavailable_decisions')}))
table('slow-session-per-trial',slow);table('delivery-accounting-per-trial',delivery)
groups=[];accounting=[]
for c in r['condition_order']:
    g=[s for s in slow if s['condition']==c]
    groups.append(dict(condition=c,trials=4,**{k:sum(x[k] for x in g) for k in g[0] if k not in ('trial_id','condition')}))
    ds=[s for s in delivery if s['condition']==c];item=dict(condition=c,trials=20,**{k:sum(x[k] for x in ds) for k in ds[0] if k not in ('trial_id','condition')})
    item['repeated_decision_fraction']=item['repeated_decisions']/item['decisions'];accounting.append(item)
table('slow-session-timing-summary',groups);table('delivery-accounting-summary',accounting)
ledger=[load(p)['event'] for p in sorted((BASE/'execution-ledger').glob('*.json'))]
from datetime import datetime
first=next(e for e in ledger if e['kind']=='session_started');last=[e for e in ledger if e['kind']=='campaign_finished'][-1]
attempts=[e for e in ledger if e['kind']=='trial_finished']
write('execution-summary.json',dict(first_session_utc=first['utc'],completion_utc=last['utc'],
    elapsed_campaign_hours=(datetime.fromisoformat(last['utc'])-datetime.fromisoformat(first['utc'])).total_seconds()/3600,
    summed_attempt_wall_hours=sum(e['wallClockSeconds'] for e in attempts)/3600,
    valid_attempt_wall_hours=sum(e['wallClockSeconds'] for e in attempts if e['valid'])/3600,
    historical_failed_attempt_wall_seconds=sum(e['wallClockSeconds'] for e in attempts if not e['valid']),
    pauses_included_in_elapsed_not_trial_time=True))
print('SUPPLEMENT PASS',len(slow),'slow trials;',len(delivery),'delivery-accounting trials')
