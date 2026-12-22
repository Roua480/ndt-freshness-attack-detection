"""Verify exported trial aggregation and render the 240-trial descriptive synthesis.

Usage: python report_combined.py <combined-package-directory>
Requires Matplotlib and NumPy; does not access VM raw evidence or fit a model.
"""
import csv,json,hashlib,math,statistics,sys
from collections import Counter
from pathlib import Path

def build(base):
    data=json.loads((base/'consolidated-results.json').read_text());a=data['audit'];trials=data['trial_results'];order=data['condition_order'];conditions=data['conditions'];checks=[]
    def check(ok,msg):
        if not ok:raise AssertionError(msg)
        checks.append(msg)
    def close(a,b):return a is None and b is None or a is not None and b is not None and math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)
    def ratio(n,d):return n/d if d else None
    check(a['status']=='PASS','Read-only raw replay passed')
    check(len(trials)==len({r['trial_id'] for r in trials})==240,'240 unique accepted trial identities')
    check(Counter(r['campaign'] for r in trials)=={'original-200':200,'interval-extension-40':40},'Campaign identities retained')
    original=base.parent/'final-synchronization-v2/consolidated-results.json'
    old=json.loads(original.read_text());old_by={r['trial_id']:r for r in old['trial_results']}
    check(hashlib.sha256(original.read_bytes()).hexdigest()==a['original_analysis_sha256'],'Original analysis hash preserved')
    for r in trials:
        if r['campaign']=='original-200':check({k:v for k,v in r.items() if k!='campaign'}==old_by[r['trial_id']],r['trial_id']+' unchanged')
        check(r['mode']!='attack' or ((r['event_outcome']=='missed')==(r['live_latency_s'] is None)),r['trial_id']+' misses have null latency')
    check(Counter(r['category'] for r in trials)=={c:48 for c in ('normal','slow','low','medium','high')},'48 trials per category')
    attack=[r for r in trials if r['mode']=='attack']
    check(len(attack)==144 and Counter(r['duration_s'] for r in attack)=={6:72,15:72},'144 attacks, balanced duration')
    check(len(order)==len(set(order))==12,'12 distinct conditions')
    export=list(csv.DictReader((base/'per-trial-results.csv').open(newline='')))
    check(len(export)==240 and [r['trial_id'] for r in export]==[r['trial_id'] for r in trials],'CSV and JSON trial identity/order')
    for c in order:
        rows=[r for r in trials if r['condition']==c];s=conditions[c]
        check(len(rows)==20 and Counter(r['category'] for r in rows)=={k:4 for k in ('normal','slow','low','medium','high')},c+' balanced cell counts')
        ct={k:sum(r[k] for r in rows) for k in ('TP','TN','FP','FN')};tp,tn,fp,fn=[ct[k] for k in ('TP','TN','FP','FN')]
        expected=dict(**ct,precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),F1=ratio(2*tp,2*tp+fp+fn),FPR=ratio(fp,fp+tn),accuracy=ratio(tp+tn,tp+tn+fp+fn))
        for k,v in expected.items():check(close(v,s['pooled_decision_metrics'][k]),c+' independently pooled '+k)
        ev=[r for r in rows if r['mode']=='attack'];counts=Counter(r['event_outcome'] for r in ev)
        for k in ('active','late','missed'):check(s[k]==counts[k],c+' event '+k)
        check(s['detected']==12-counts['missed'] and close(s['event_recall'],(12-counts['missed'])/12),c+' event denominator')
        delays=[r['live_latency_s'] for r in ev if r['live_latency_s'] is not None]
        check(s['delay_seconds']['n']==len(delays) and close(s['delay_seconds']['median'],statistics.median(delays) if delays else None),c+' conditional latency')
        check(close(s['age_mean_seconds']['mean'],statistics.mean(r['age_mean_s'] for r in rows)),c+' mean service age')
    check(a['independent_extension_replays']==a['independent_extension_evaluator_replays']==40,'40 raw audits and 40 evaluator replays match')
    check(a['total_attempts']==244 and a['historical_invalid_attempts']==4,'244 attempts and four preserved invalid originals')
    summary=[]
    for c in order:
        s=conditions[c];summary.append(dict(condition=c,campaign='interval-extension-40' if c in ('I10','I20') else 'original-200',trials=20,attacks=12,
            active=s['active'],late=s['late'],missed=s['missed'],event_recall=s['event_recall'],median_detected_latency_s=s['delay_seconds']['median'],
            mean_service_age_s=s['age_mean_seconds']['mean'],decision_availability=s['availability']['mean'],**s['pooled_decision_metrics']))
    with (base/'paper-condition-summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
    missed=sum(r['event_outcome']=='missed' for r in attack);ext=[r for r in attack if r['campaign']=='interval-extension-40'];ext_missed=sum(r['event_outcome']=='missed' for r in ext)
    lines=['# Combined synchronization results: 200 original + 40 extension trials','',
        '**Descriptive synthesis; both original populations are preserved.** The original 200-trial campaign and the subsequent 40-trial I10/I20 extension contribute 240 distinct accepted trials across 12 conditions. Four technically invalid originals remain preserved outside scientific aggregation; 244 attempts were executed.',
        '',f'Across all 144 attack events, {144-missed} were detected within the 60-second horizon and {missed} were missed. The extension contributes 24 attacks: {24-ext_missed} detected and {ext_missed} missed. These counts include valid misses and do not alter the original 120/120 eventual-detection result.',
        '', '| Condition | Stage | Active | Late | Missed | Event recall | Median detected latency (s) | Mean service age (s) | Decision F1 |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for r in summary:
        latency='—' if r['median_detected_latency_s'] is None else f"{r['median_detected_latency_s']:.3f}"
        lines.append(f"| {r['condition']} | {'extension' if r['campaign']=='interval-extension-40' else 'original'} | {r['active']} | {r['late']} | {r['missed']} | {100*r['event_recall']:.1f}% | {latency} | {r['mean_service_age_s']:.3f} | {r['F1']:.4f} |")
    lines+=['','Each condition has 20 independent trials: four normal, four legitimate-slow and four for each of three attack loads. Each condition has 12 attacks, equally split between nominal 6-second and 15-second durations. Trial measurement is 180 seconds; event horizon is 60 seconds. Detector: frozen LR/W1/C=0.1 with unchanged scaler, feature order, threshold and model hash.',
        '', '## Interpretation and limits','',
        'The I10/I20 extension was planned after inspection of the original results. It is not an originally preregistered 240-trial campaign. Preserve campaign identity in every pooled analysis. Conditions were run in different campaign periods on one shared VM; temporal/system differences can confound between-stage comparisons. The combined tables are descriptive and do not establish a universal synchronization threshold or detector generalization.',
        '', 'Misses remain in event-recall denominators and have null latency. Latency summaries condition on detection and must be read alongside missed-event counts. Current-state confusion uses actual attack status at decision completion, including repeated snapshots and stale false positives. Confusion counts are pooled directly; precision/F1 percentages are not averaged across conditions. Repeated decisions are not independent experimental repetitions.',
        '', 'See [original metric definitions](../final-synchronization-v2/METRIC-DEFINITIONS.md), [reproduction and provenance](REPRODUCIBILITY.md), subgroup CSVs, and `final-audit.json`. Original reports remain unchanged in `../final-synchronization-v2/`.',
        '', '## Validation','',
        f"The new VM analysis matched 40 independent raw-evidence audits and 40 separate live-evaluator replays to the final extension audit. It verified {a['extension_evidence_hashes_verified']} extension evidence hashes and {a['original_evidence_hashes_verified']} original evidence hashes. The original 200-trial exported results were retained byte-for-byte and trace to their prior 200 independent replays. This package does not claim a new replay of all original 200 trials.",
        '', f"Execution revision: `{a['source_revision']}`. Model SHA-256: `{a['model_sha256']}`. The analysis script hashes and both campaign audit/manifest hashes are recorded in `final-audit.json`."]
    (base/'COMBINED-RESULTS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    # Render scientific figures using established local Matplotlib, without accessing raw evidence.
    try:import matplotlib
    except ModuleNotFoundError:
        sys.path.append('C:/Users/Lenovo/Documents/ChatGPT/499/output/architecture-tools');import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'pdf.fonttype':42,'svg.fonttype':'none'})
    fig,axes=plt.subplots(2,2,figsize=(11,7.2),layout='constrained');xs=np.arange(len(order));colors=['#b65d15' if c in ('I10','I20') else '#176b91' for c in order]
    s=[conditions[c] for c in order]
    axes[0,0].bar(xs,[x['age_mean_seconds']['mean'] for x in s],color=colors);axes[0,0].set_ylabel('Mean service information age (s)')
    axes[0,1].bar(xs,[x['event_recall']*100 for x in s],color=colors);axes[0,1].set(ylabel='Event recall (%)',ylim=(0,110))
    for i,x in enumerate(s):axes[0,1].text(i,x['event_recall']*100+1,f"{x['detected']}/12",ha='center',fontsize=7)
    d=[x['delay_seconds'] for x in s];med=np.array([x['median'] if x['median'] is not None else np.nan for x in d]);lo=np.array([x['q1'] if x['q1'] is not None else np.nan for x in d]);hi=np.array([x['q3'] if x['q3'] is not None else np.nan for x in d])
    axes[1,0].errorbar(xs,med,yerr=[med-lo,hi-med],fmt='o',capsize=3,color='#176b91');axes[1,0].set_ylabel('Detected-event latency: median/IQR (s)')
    axes[1,1].bar(xs,[x['pooled_decision_metrics']['F1'] for x in s],color=colors);axes[1,1].set(ylabel='Pooled current-state F1',ylim=(0,1.05))
    for ax in axes.flat:
        ax.set_xticks(xs,order,rotation=45);ax.grid(axis='y',alpha=.2);ax.spines[['top','right']].set_visible(False)
    fig.suptitle('240 trials: 200 original + 40 post-original-results extension\nOrange = extension conditions; latency excludes misses; 20 trials per condition',fontsize=11)
    figs=base/'figures';figs.mkdir(exist_ok=True)
    for extn in ('png','pdf','svg'):fig.savefig(figs/('combined-240-overview.'+extn),dpi=350)
    plt.close(fig)
    (base/'verification.json').write_text(json.dumps(dict(status='PASS',checks=len(checks),check_descriptions=checks,valid_trials=240,attack_events=144,detected=144-missed,missed=missed),indent=2)+'\n')
    print(json.dumps(dict(status='PASS',checks=len(checks),attack_events=144,detected=144-missed,missed=missed,extension_detected=24-ext_missed,extension_missed=ext_missed)))

if __name__=='__main__':build(Path(sys.argv[1]))
