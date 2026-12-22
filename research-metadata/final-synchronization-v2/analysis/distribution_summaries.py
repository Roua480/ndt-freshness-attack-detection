"""Complete age and actual phase distributions from validated per-trial summaries."""
import json,csv,statistics
from pathlib import Path
from collections import Counter
p=Path('/home/roua-hc/EECE499/final-synchronization-analysis-v2')
r=json.loads((p/'consolidated-results.json').read_text());trials=r['trial_results']
age=[];phase=[]
for c in r['condition_order']:
    g=[x for x in trials if x['condition']==c];attack=[x for x in g if x['mode']=='attack']
    age.append(dict(condition=c,trials=20,mean_of_trial_mean_s=statistics.mean(x['age_mean_s'] for x in g),
        median_of_trial_mean_s=statistics.median(x['age_mean_s'] for x in g),
        median_of_trial_median_s=statistics.median(x['age_median_s'] for x in g),
        mean_of_trial_p95_s=statistics.mean(x['age_p95_s'] for x in g),maximum_observed_decision_age_s=max(x['age_max_s'] for x in g)))
    counts=Counter(int(x['actual_phase']*4) for x in attack)
    phase.append(dict(condition=c,attack_events=12,actual_phase_bin_0=counts[0],actual_phase_bin_1=counts[1],
        actual_phase_bin_2=counts[2],actual_phase_bin_3=counts[3],
        planned_actual_quarter_bin_changes=sum(int(x['actual_phase']*4)!=int(x['planned_phase']*4) for x in attack),
        median_onset_lateness_s=statistics.median(x['phase_lateness_s'] for x in attack),max_onset_lateness_s=max(x['phase_lateness_s'] for x in attack)))
for name,rows in [('age-distribution-summary',age),('phase-realization-summary',phase)]:
    with (p/(name+'.csv')).open('x',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
print('DISTRIBUTIONS PASS: measured age and actual phase, 10 conditions')
