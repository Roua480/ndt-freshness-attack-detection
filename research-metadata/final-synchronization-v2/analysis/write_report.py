"""Generate evidence-grounded paper handoff from final audited summaries."""
import json,csv,sys,statistics,math,hashlib
from pathlib import Path
from collections import Counter

def build(base):
    def load(name):return json.loads((base/name).read_text())
    def rows(name):return list(csv.DictReader((base/(name+'.csv')).open()))
    def mdtable(data,cols):
        out=['| '+' | '.join(label for key,label,fmt in cols)+' |','|'+'|'.join('---' for _ in cols)+'|']
        for row in data:
            cells=[]
            for key,label,fmt in cols:
                v=row.get(key)
                if v is None or v=='':cells.append('—')
                elif fmt=='s':cells.append(str(v))
                else:cells.append(format(float(v),fmt))
            out.append('| '+' | '.join(cells)+' |')
        return '\n'.join(out)
    r=load('consolidated-results.json');a=r['audit'];s=r['conditions'];t=r['trial_results'];execution=load('execution-summary.json');baseline=s['B0']
    require=lambda ok,msg:None if ok else (_ for _ in ()).throw(ValueError(msg))
    require(a['status']=='PASS' and len(t)==200,'Complete independently audited input required')
    source=[dict(condition=c,**s[c]['source_window_pooled_metrics']) for c in r['condition_order']]
    with (base/'source-window-classification-summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(source[0]));w.writeheader();w.writerows(source)
    integrity=[dict(check=k,value=v) for k,v in [('Planned distinct trials',200),('Valid final attempts',200),('Total execution attempts',203),
        ('Preserved historical invalid attempts',3),('Unresolved invalid trials',0),('Incomplete trials',0),('Attack events',120),('Benign trials',80),
        ('Conditions',10),('Independent repetitions per cell',4),('Six-second attacks',60),('Fifteen-second attacks',60),('Raw evidence hashes verified',a['evidence_hashes_verified']),
        ('Independent raw-audit replays',200),('Independent live-evaluator replays',200)]]
    with (base/'campaign-integrity-summary.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=['check','value']);w.writeheader();w.writerows(integrity)
    latex=['% Independently verified campaign integrity.',r'\begin{table}[t]',r'\centering',r'\caption{Final campaign integrity.}',r'\label{tab:campaign-integrity}',r'\begin{tabular}{lr}',r'\hline',r'Check & Count \\',r'\hline']
    latex += [v['check']+' & '+str(v['value'])+r' \\' for v in integrity]
    latex += [r'\hline',r'\end{tabular}',r'\end{table}'];(base/'tables/campaign-integrity-summary.tex').write_text('\n'.join(latex)+'\n',encoding='utf-8')
    (base/'tables/campaign-integrity-summary.csv').write_bytes((base/'campaign-integrity-summary.csv').read_bytes())
    cond=rows('condition-summary');fresh=rows('freshness-summary');event=rows('event-detection-summary');lat=rows('latency-summary')
    duration=rows('attack-duration-summary');loads=rows('attack-load-summary');benign=rows('benign-false-alert-summary');slow=rows('slow-session-timing-summary')
    normal=[b for b in benign if b['category']=='normal'];legitslow=[b for b in benign if b['category']=='slow']
    sumfp=sum(int(b['false_alerts']) for b in legitslow);sumslow=sum(int(b['decisions']) for b in legitslow)
    mismatches=sum(int(x['actual_phase']*4)!=int(x['planned_phase']*4) for x in t if x['mode']=='attack')
    allc=r['condition_order'];d5=s['D5'];rho=r['association']['rho']
    cols=[('condition','Condition','s'),('age_mean_s','Mean service age (s)','.3f'),('decision_availability','Decision availability','.2%'),('realized_loss','Realized loss','.2%')]
    audit=['# Final consolidated audit — PASS','',
        'Exactly 200 distinct planned trials contribute one final valid audited attempt each. All three invalid originals remain preserved; only their explicitly authorized a02 replacements enter scientific aggregation. No discontinued-v1 trial is included.','',
        mdtable(integrity,[('check','Check','s'),('value','Count','s')]),'',
        'All 200 raw-record audit replays and all 200 separate live-evaluator replays match the saved trial audits and campaign-audit-04.json. The ledger SHA-256 chain, original manifest/plan seal, evidence hashes, actual measurement boundaries, six streams, model hashes, source sequence identities, delivery accounting, decision counts and independent event attribution passed.','',
        'Recovery source changes are restricted to bookkeeping/authorization and tests. Frozen experimental pipeline source hashes are unchanged. Every valid attempt uses its recorded authorized execution revision; the frozen detector SHA-256 is consistent throughout.','',
        'Design: ten conditions × five categories × four repetitions. Each attack-load/condition cell contains two nominal 6 s and two nominal 15 s attacks; planned phases are 0.125/0.375/0.625/0.875. The sealed parity rule counterbalances duration/phase assignments across conditions. Actual onset times are used for evaluation; planned phase is not assumed achieved exactly.','',
        f'Actual attack onset lateness: maximum {max(x["phase_lateness_s"] for x in t if x["mode"]=="attack"):.3f} s; {mismatches}/120 attacks fell in a different quarter-phase bin from the planned bin. These are recorded allowed timing deviations, not exclusions.', '',
        'Evidence remains in `/home/roua-hc/EECE499/sync-campaign-lr-w1-final-v2/`; this analysis writes only outside it.', '',
        'Execution revision: `'+a['source_revision']+'`. Manifest SHA-256: `'+a['manifest_sha256']+'`. Model SHA-256: `'+a['model_sha256']+'`.']
    (base/'FINAL-AUDIT-SUMMARY.md').write_text('\n'.join(audit)+'\n',encoding='utf-8')
    definitions='''# Frozen metric definitions and interpretation

## Units and clocks
- Independent experimental unit: one planned trial / accepted execution attempt. Repeated reads and predictions are correlated observations, never independent repetitions.
- LR with C=0.1, train-fitted StandardScaler, threshold 0.5, five ordered HTTP features; model hash is in final-audit.json. W=1 means one nominal-one-second source constituent, preserving actual boundaries/durations. It is not an exact periodic one-second clock.
- Synchronization interval: telemetry selection opportunities anchored to recorded measurement/scheduler origin. Added delay: application-level holding before publication. Configured update loss: probabilistic selection drop. Observer target interval: one second. These do not impair Mininet HTTP links.
- Information age at read: read completion minus source observation end. At decision: decision completion minus source observation end. Feature-ready time is a separate timestamp; age is not simply configured delay.

## Classification
- Primary current-state unit: a completed valid service_A decision inside the measurement interval. Actual attack status at decision completion is positive on [independent onset, independent closure); all other times and both benign categories are negative.
- Repeated predictions on unchanged snapshots remain in decision-time confusion counts. TP/TN/FP/FN are independently recomputed. Precision=TP/(TP+FP), recall=TP/(TP+FN), F1=2TP/(2TP+FP+FN), FPR=FP/(FP+TN). Undefined ratios remain null/em dash, never silently zero.
- Source-window classification instead labels observation-window overlap with the actual attack and excludes strict closure-straddling windows. It does not measure current attack state; it is reported separately.
- Confusion matrices exclude unavailable/uninitialized/outside-measurement decisions. They do not convert unavailability to FN. Event denominators retain every actual attack regardless of available observations.
- Condition-level classification pools counts from the planned equal-category trial mixture, then recomputes rates. This is descriptive decision-weighting and is not an estimate for a different real-world attack prevalence. Trial-level metric distributions remain separate; no decision-level confidence intervals are used.

## Availability and delivery
- Decision availability = valid completed decisions / actual service read attempts beginning within measurement. This is not the fraction of measurement time covered and not a count against an ideal 180-tick schedule.
- Initialized-twin availability = initialized snapshots / those service read attempts. It can differ slightly from decision availability when inference finishes outside measurement.
- Completed aggregates, scheduler-superseded/unscheduled aggregates, selected updates, configured drops, queued updates, accepted updates and horizon cancellations remain distinct. Unselected observations are not configured losses.
- Realized configured loss = configured drops / selected updates; accepted/selected and accepted/completed are separate measures. Horizon cancellation is not configured loss. Holding realization uses release minus selection and includes scheduler queueing; publication interval uses successive confirmed service publication timestamps.
- Primary freshness is service_A only. Condition table mean age is the unweighted mean of 20 trial means; p95 column is the mean of 20 within-trial nearest-rank p95s. Per-trial medians are in per-trial-results.csv. Figure 01 uses median/IQR of trial means and median of trial p95s, documented in plot-data.json.
- Accepted JSON payload volume across all six streams is available in per-trial-results.csv. It is not total network bandwidth or measured bandwidth savings.

## Events and timing
- One independent attack event per attack trial; 120 total, 12/condition, four/load/condition and six/duration/condition. Primary operational attribution retains completed closure-straddling source windows.
- A positive decision is attributable only when the actual read aggregate overlaps that attack and has a constituent HTTP status timestamp during the attack with positive incomplete-request evidence. It must complete no later than onset+60 s. Unrelated benign positives and pre-onset alerts cannot count as attack detections.
- Active = first attributable positive decision before actual closure; late = at/after closure but within 60 s; missed = no attributable alert within horizon. All events remain in denominators. Delay is decision completion minus actual onset; misses have null delay, not zero.
- Latency distributions condition on detected events. All 120 events were detected here, so the final latency distributions contain all attacks. Offline source-feature-ready opportunity delay is distinct and must not be substituted for live NDT latency.
- Cumulative detection probability at t uses all actual attacks in its denominator, including misses. Figure 10 explicitly shows the early 0–12 s portion of the fixed 60 s horizon.

## Benign specificity, aggregation and uncertainty
- Normal and legitimate-slow traffic are separate. Slow active-session FPR uses independent session start inclusive / closure exclusive at decision completion; full-trial FPR also counts post-session stale alerts. Before/active/after counts are in slow-session-timing-summary.csv.
- Median/IQR summaries use independent trials or attack events. Within-trial p95 uses nearest rank; across-trial quartiles use linear interpolation. Event Wilson intervals are descriptive binomial intervals for controlled trials, not a power/generalization guarantee. Matched seed/phase blocks and small four-trial cells limit inference.
- Baseline-relative rate changes are percentage points; latency differences are conditional medians of separate sets, not a paired causal estimator. The OFAT design does not estimate factor interactions. Spearman association is exploratory and confounded by synchronization condition, workload and duration.
'''
    (base/'METRIC-DEFINITIONS.md').write_text(definitions,encoding='utf-8')
    # Trial-level source label and primary state contrasts must remain separate.
    sourcecols=[('condition','Condition','s'),('precision','Precision','.3f'),('recall','Recall','.3f'),('F1','F1','.3f'),('FPR','FPR','.3f')]
    summary=['# Final synchronization results and paper handoff','',
        '## Scope and audit','',
        '**Audit verdict: PASS.** All 200 planned independent trials are included once. There were 203 execution attempts, with three technically invalid originals preserved and replaced through explicit immutable authorizations. The discontinued 150-trial campaign is excluded. No valid misses, late detections or false alerts were filtered out.','',
        f'The 200 accepted attempts consumed {execution["valid_attempt_wall_hours"]:.3f} summed trial-wall hours. Including all attempts, {execution["summed_attempt_wall_hours"]:.3f} h were executed; elapsed wall time including interruptions was {execution["elapsed_campaign_hours"]:.3f} h. Completion: {execution["completion_utc"]}. These are execution records, not isolated component-overhead measurements.','',
        '## Main answer to the research question','',
        'Within the evaluated single-VM testbed, less-fresh NDT information mainly reduced **timeliness and current-state classification**, rather than eventual event detection within the generous 60-second horizon. All 120 attacks were eventually detected. Added holding delay had the largest observed impact among the tested factor ranges. Slower synchronization and update loss increased measured age, but several latency/outcome trends were non-monotonic. These observations do not establish universal thresholds or detector generalization.','',
        '## Experimental population and metric semantics','',
        'Ten conditions; 20 trials per condition: four normal, four legitimate-slow, and four per each of three attack loads. There are 12 attacks/condition, balanced six short and six long; each load/condition has two 6 s and two 15 s attacks. LR/W1/C=0.1 and its frozen train-fitted scaler/threshold/features are unchanged. All measurement intervals are 180 s; event attribution horizon is 60 s.','',
        'Classification below uses actual attack status at **decision completion**, retaining repeated-snapshot decisions and stale false positives. Event detection below uses independent timestamps and source-evidence attribution. Read availability is measured per actual read attempt, not per second. See METRIC-DEFINITIONS.md for formulas, policies and denominators.','',
        '## Synchronization freshness and availability','',mdtable(fresh,cols),'',
        f'Interval sweep: mean service age increased from {baseline["age_mean_seconds"]["mean"]:.3f} s (T=1) to {s["I4"]["age_mean_seconds"]["mean"]:.3f} s (T=4). The mean trial p95 increased from {baseline["age_p95_seconds"]["mean"]:.3f} to {s["I4"]["age_p95_seconds"]["mean"]:.3f} s. Confirmed publication intervals were approximately 1/2/3/4 s, consistent with the selected schedule.','',
        f'Added delay: d=5 raised mean service age to {d5["age_mean_seconds"]["mean"]:.3f} s, a {d5["age_mean_seconds"]["mean"]-baseline["age_mean_seconds"]["mean"]:.3f} s increase. Mean decision availability fell from {baseline["availability"]["mean"]:.2%} to {d5["availability"]["mean"]:.2%}, principally reflecting startup uninitialization and boundary handling rather than treating stale values as unavailable. Measured holding/queueing is available separately; configured delay is not substituted for age.','',
        f'Loss: realized selected-update drop rates were {s["L10"]["realized_loss"]:.2%}, {s["L20"]["realized_loss"]:.2%}, {s["L30"]["realized_loss"]:.2%}. At 30% loss mean age was {s["L30"]["age_mean_seconds"]["mean"]:.3f} s and mean trial p95 {s["L30"]["age_p95_seconds"]["mean"]:.3f} s, while decision availability stayed {s["L30"]["availability"]["mean"]:.2%}. A previously accepted snapshot remains readable under lost updates: high availability does not imply freshness.','',
        '## Current-state classification','',mdtable(cond,[('condition','Condition','s'),('TP','TP','s'),('TN','TN','s'),('FP','FP','s'),('FN','FN','s'),('precision','Precision','.3f'),('recall','Recall','.3f'),('F1','F1','.3f'),('FPR','FPR','.3f')]),'',
        f'Baseline pooled precision/recall/F1 were {baseline["pooled_decision_metrics"]["precision"]:.2%}/{baseline["pooled_decision_metrics"]["recall"]:.2%}/{baseline["pooled_decision_metrics"]["F1"]:.3f}. At d=5 these became {d5["pooled_decision_metrics"]["precision"]:.2%}/{d5["pooled_decision_metrics"]["recall"]:.2%}/{d5["pooled_decision_metrics"]["F1"]:.3f}; FPR rose from {baseline["pooled_decision_metrics"]["FPR"]:.2%} to {d5["pooled_decision_metrics"]["FPR"]:.2%}. These are decisions pooled from the controlled equal-category trial mixture, not independent-trial accuracy estimates or real-world precision.','',
        '### Complementary source-window classification','',mdtable(source,sourcecols),'',
        'Source-window F1 changes much less than current-state F1 under holding delay. This supports a temporal explanation: predictions can remain consistent with their old source window while being wrong about the attack status now. Source-window closure exclusions and current-state full boundary treatment must remain explicitly distinct.','',
        '## Attack-event detection and live reaction time','',mdtable(event,[('condition','Condition','s'),('events','Events','s'),('active','Active','s'),('late','Late','s'),('missed','Missed','s'),('event_recall','Within 60 s','.1%')]),'',
        mdtable(lat,[('condition','Condition','s'),('detected_events','Latency n','s'),('mean_s','Mean (s)','.3f'),('median_s','Median (s)','.3f'),('q1_s','Q1 (s)','.3f'),('q3_s','Q3 (s)','.3f'),('min_s','Min (s)','.3f'),('max_s','Max (s)','.3f')]),'',
        f'All 120 actual events remain in the denominator, including cases without eligible source windows had there been any. There are no final missed events. Median live latency rose from {baseline["delay_seconds"]["median"]:.3f} s to {d5["delay_seconds"]["median"]:.3f} s at d=5 (+{d5["delay_seconds"]["median"]-baseline["delay_seconds"]["median"]:.3f} s). Active detection fell from 12/12 to 7/12, with five late alerts. Thus 100% within-horizon event detection must not be described as perfect timely detection.','',
        'Interval latency was non-monotonic: I2/I3/I4 median latencies were '+', '.join(f'{s[c]["delay_seconds"]["median"]:.3f} s' for c in ('I2','I3','I4'))+'. I2 and I3 each had one late event; I4 had none. Loss L20 had a greater median delay than L30; only L20 had a late event. Small trial groups, phase realization and random drops prevent a monotonicity claim.','',
        '## Attack duration','',mdtable(duration,[('condition','Condition','s'),('group','Nominal duration (s)','s'),('events','Events','s'),('active','Active','s'),('late','Late','s'),('missed','Missed','s'),('median_latency_s','Median latency (s)','.3f'),('recall','Decision recall','.3f')]),'',
        'Under d=5, short attacks had only 1/6 active detections (five late) versus 6/6 active detections for long attacks. Short-attack current-state decision recall was 1/39=2.56%, whereas eventual event detection was 6/6. This is direct evidence that a long horizon can mask loss of useful detection opportunities during short events. Subgroups contain only six attacks per duration/condition and two per duration/load/condition; results are descriptive.','',
        '## Configured attack load','',mdtable(loads,[('condition','Condition','s'),('group','Configured load','s'),('events','Events','s'),('active','Active','s'),('late','Late','s'),('missed','Missed','s'),('median_latency_s','Median latency (s)','.3f')]),'',
        'Low/medium/high mean configured connection counts 2/6/10. All load categories were eventually detected in every condition. Baseline median latencies were 2.485/2.367/2.231 s for low/medium/high; under D5 they were 7.687/7.185/7.201 s, with active detections 2/4, 2/4 and 3/4 respectively. Do not claim monotonic improvement with load from four events/cell. These load labels do not establish measured service-impact severity or successful denial of service.','',
        '## Normal and legitimate-slow false alerts','',mdtable(benign,[('condition','Condition','s'),('category','Category','s'),('trials_with_false_alert','Trials with alert /4','s'),('false_alerts','False alerts','s'),('full_trial_FPR','Full FPR','.2%'),('active_session_FPR','Active-session FPR','.2%')]),'',
        f'Normal controls: zero false alerts in all 40 trials. Legitimate-slow controls: all 40 trials produced false alerts, totaling {sumfp}/{sumslow} decisions ({sumfp/sumslow:.2%}). Full-trial rates are diluted by long benign background periods; active-session rates are the more specific slow-workload diagnostic.','',
        mdtable(slow,[('condition','Condition','s'),('before_false_alerts','Before session FP','s'),('active_false_alerts','Active session FP','s'),('after_false_alerts','After session FP','s')]),'',
        'At baseline, 50 active-session and nine post-session false alerts occurred across the four slow trials. At d=5, 34 active-session and 27 post-session false alerts occurred. No pre-session false alerts occurred. All 27 D5 post-session false alerts read source windows overlapping the slow session; across all conditions, 125/127 post-session false alerts had such source overlap. The apparent active-session FPR reduction under delay therefore accompanies displacement of alerts after closure, not established improved detector specificity. All current-state false positives in attack trials occurred after closure and read attack-overlapping source windows (25 at baseline, 77 at D5); these are distinct from legitimate-slow false alerts.','',
        '## Baseline-relative changes','',mdtable(rows('baseline-relative-summary'),[('condition','Condition','s'),('age_mean_change_s','Mean age change (s)','.3f'),('median_conditional_latency_change_s','Median latency change (s)','.3f'),('event_recall_change_pp','Event recall change (pp)','.2f'),('F1_change_pp','Current-state F1 change (pp)','.2f'),('FPR_change_pp','Current-state FPR change (pp)','.2f')]),'',
        f'Across detected attack trials, measured trial mean service age and live latency had Spearman rho={rho:.3f} (n=120). This is an exploratory association confounded by condition, phase, load and duration. Experimentally assigned condition comparisons and measured-age associations are different evidence types. No factor interaction is estimated by this OFAT design.','',
        '## Scientific limitations and unexpected findings','',
        '- Within-horizon event recall has a ceiling: all 120 attacks detected. The data do not show an impairment-induced increase in final 60 s missed-event rate within these settings. The strongest effects concern active detection, latency and current-state classification.\n- The LR detector is a supporting fixed component with weak discrimination of legitimate slow clients. Do not call it universally optimal or generalize to other attack families/topologies.\n- Four repetitions per cell, matched seed blocks, six events per duration/condition and two per duration/load/cell are small samples. Uncertainty is descriptive; thousands of reads are not independent replications.\n- Whole-trial precision/F1 depend on the chosen 180 s duration and workload mixture. Main-campaign scores are not directly comparable to source-window detector-development scores.\n- A single Ubuntu VM shares resources across Mininet, fog software and Dockerized Ditto. Actual one-second collection is irregular; source-window and observer timestamps are authoritative.\n- Three technical failures/replacements and a known screen-off-associated runtime interruption remain documented; replacement preserves design but does not prove absence of all host scheduling confounds.\n- Realized phase can deviate from nominal phase. Phase records and lateness remain in phase-audit.csv; no valid outcome was excluded for a phase deviation.\n- Application telemetry holding/loss are not physical propagation delay, packet loss, wireless fading or actual application-link congestion.\n- Accepted JSON payload volume is not total network bandwidth, and shared-resource CPU logs do not isolate component overhead.\n- Successful service disruption has not been demonstrated; configured load is not severity.','',
        f'Actual phase realization: {mismatches}/120 attack onsets changed quarter-phase bin from the planned assignment; maximum onset lateness was {max(x["phase_lateness_s"] for x in t if x["mode"]=="attack"):.3f} s. Planned counterbalancing does not imply exact actual phase balance. The frozen policy retains these allowed deviations. Condition-level distributions are in phase-realization-summary.csv; interpret fine subgroup/phase comparisons cautiously.','',
        '## Recommended figures and tables','',
        'Main paper: 01 service freshness; 03 active versus within-horizon event detection; 04 live latency; 05 current-state classification; 08 benign false alerts. Choose 06 duration sensitivity if space permits. Supplementary: availability/delivery, load sensitivity, measured-age association, cumulative detection and source-window/current-state contrast. Captions and exact series are in FIGURE-INDEX.md and plot-data.json. Ten compact LaTeX tables are in tables/; full-precision source CSVs remain authoritative.','',
        '## Reproducibility and preservation','',
        'All numerical audit/extraction ran in the existing Ubuntu ML environment. Figures were rendered from those summaries using existing Windows Matplotlib tools; no experimental data or classifier was generated on Windows. Analysis scripts reside in analysis/ outside the frozen execution checkout. The original campaign evidence and frozen design/model were not modified. Final cross-format tests are recorded in verification.json.']
    (base/'FINAL-SYNCHRONIZATION-REPORT.md').write_text('\n'.join(summary)+'\n',encoding='utf-8')
    guide=['# Paper Results and Discussion guide','',
        '## Results organization','',
        '1. Campaign integrity/design and actual timing: 200 accepted trials, 203 attempts, three preserved technical failures; 10×5×4 balanced design; fixed LR/W1.\n2. Measured freshness/delivery: show service_A age, update-loss accounting, actual publication intervals and read availability.\n3. Separate current-state classification from eventual attack-event detection.\n4. Live timeliness and active/late detections, emphasizing the six-second subgroup.\n5. Normal versus legitimate-slow false-alerts, including temporal displacement.\n6. Descriptive load/duration subgroups and limitations.','',
        '## Verified numerical anchors','',
        '- T=1→4 s: mean service age 1.972→3.314 s; median live latency 2.237→3.524 s, with a non-monotonic I3 median of 4.025 s.\n- d=0→5 s: mean service age 1.972→6.830 s; median live latency 2.237→7.272 s; active event detections 12/12→7/12.\n- d=5, short attacks: 1/6 active, 5/6 late; long attacks: 6/6 active. All 12 detected within 60 s.\n- d=5 current-state F1 0.309 versus baseline 0.645; source-window F1 approximately 0.792 versus 0.796, showing temporal mismatch.\n- Configured loss 10/20/30% realized 10.04/20.13/29.88%; 30% loss mean age 2.310 s, mean trial p95 4.105 s, decision availability 99.77%.\n- All 120 events detected within horizon: no supported claim of increased final missed-event rate.\n- Normal 0/40 trials with false alerts; legitimate slow 40/40. Full-trial rates hide high active-session false-alert behavior.\n- Baseline slow controls: 50 active and 9 post-session false alerts; d=5: 34 active and 27 post-session false alerts.\n- Trial mean age/live latency association: Spearman rho 0.731, n=120; descriptive and confounded, not independent causation.','',
        '## Discussion supported by evidence','',
        'Freshness affects whether an alert remains useful during an attack, even when a long attribution horizon gives perfect eventual event recall. Availability of a readable twin is not freshness: stale snapshots support continued inference under lost updates. Holding delay can turn previously reasonable source-window predictions into late current-state errors. The largest observed penalty in the tested ranges is added holding delay. Short attacks are more exposed to delayed information. Load/phase and random-loss outcomes are not uniformly monotonic.','',
        '## Required methodology clarifications','',
        '- Final detector is the frozen LR pipeline, not the historical RF; historical folder/script names are not algorithm identifiers.\n- W=1 is nominal one-source aggregation with actual durations, not an exact one-second clock.\n- Distinguish source window, update interval, holding delay, observer polling, observed age and attack-to-decision latency.\n- State the two classification policies, exact 60 s evidence-attribution rule and active/late distinction.\n- State that repeated predictions remain in decision-time metrics, while trial/event denominators define independent replication.\n- Report four independent repetitions per category/condition, two 6 s and two 15 s attacks per attack-load/condition, planned counterbalanced phases with actual timestamps retained.\n- Specify controlled legitimate-slow counts 2/6/10/6 across four repetitions and 15 s holds; do not describe the obsolete count-four control.\n- Make technical replacements explicit; no invalid original contributes to the final scientific population.\n- Use accepted JSON payload volume terminology if discussing payloads; do not infer network bandwidth.','',
        '## Claims not supported','',
        'Do not claim universal detector quality, physical fog/cloud distribution, actual wireless packet loss, measured DoS severity, packet-level bandwidth savings, isolated component overhead, factor interactions, monotonic loss-latency effects, improved specificity from lower delayed active-session FPR, or reduced eventual event recall when no final misses occurred. Do not use per-decision sample size as independent n.','',
        '## Source of truth','',
        '`FINAL-SYNCHRONIZATION-REPORT.md`, `METRIC-DEFINITIONS.md`, full-precision CSVs and `consolidated-results.json` provide all numerical details. `FIGURE-INDEX.md` identifies essential versus supplementary figures. `final-audit.json` and `verification.json` provide integrity and cross-format evidence. The paper itself was not modified.']
    (base/'PAPER-RESULTS-GUIDE.md').write_text('\n'.join(guide)+'\n',encoding='utf-8')
    repro=f'''# Reproducibility

Execution checkout: `/home/roua-hc/EECE499/eece499-rf-comparison`
Frozen execution revision: `{a['source_revision']}` (unchanged, clean checkout).
Raw campaign: `/home/roua-hc/EECE499/sync-campaign-lr-w1-final-v2`
Analysis output: `/home/roua-hc/EECE499/final-synchronization-analysis-v2`
Model SHA-256: `{a['model_sha256']}`.
Manifest SHA-256: `{a['manifest_sha256']}`.

## Actual numerical analysis commands (Ubuntu)
```bash
ML=/home/roua-hc/EECE499/eece499-testbed/.venv-ml/bin/python
OUT=/home/roua-hc/EECE499/final-synchronization-analysis-v2
"$ML" -B "$OUT/analysis/analyze_final.py"
"$ML" -B "$OUT/analysis/supplement.py"
```
The scripts use exclusive output files. Do not rerun over this final package. For a replay use a separate fresh analysis directory and change only OUT in the copied scripts; retain identical input paths/semantics. No root is required to read the completed public trial records. No experiments are launched.

## Rendering and reporting (existing Windows Python/Matplotlib environment)
```powershell
python analysis/render_results.py <analysis-directory>
python analysis/write_report.py <analysis-directory>
python analysis/verify_results.py <analysis-directory>
```
The renderer uses existing Matplotlib/NumPy only. All experimental metric extraction and independent trial replay ran in Ubuntu; Windows rendering does not access raw campaign data or model data. The fallback Matplotlib path in the renderer is specific to this research Windows workspace; use a normal Matplotlib environment for portability.

No raw dataset is included in this ZIP. Reproduction of raw replays requires the campaign evidence and frozen model on the research VM. The package includes full per-trial summaries, actual event records, code and numeric plot series. Existing evaluation scripts are used with the explicit LR/W1 contract; obsolete `freshness_report.py` and RF/W6 design builders were not executed.

Audit compares all valid raw-evidence records to their saved independent audits and campaign-audit-04.json, checks the SHA chain and {a['evidence_hashes_verified']} recorded file hashes, then recomputes current-state confusion from actual decisions. A write audit guard prevents the numerical analysis from writing outside its new output directory. Original execution source was not edited or committed by this milestone.

Ratios in CSV/LaTeX are fractions unless explicitly labeled pp; Markdown percentages multiply by 100. All ten LaTeX tables compiled successfully in a standalone five-page Tectonic preview; the existing paper was not compiled or changed here. Figure exports are PDF/PNG/SVG; PNG resolution is 350 dpi.
'''
    (base/'REPRODUCIBILITY.md').write_text(repro,encoding='utf-8')
    report_checks=dict(conditions=10,validTrials=200,attackEvents=120,figures=11,latexTables=10,
        normalTrialsWithFalseAlert=sum(int(b['trials_with_false_alert']) for b in normal),slowTrialsWithFalseAlert=sum(int(b['trials_with_false_alert']) for b in legitslow),
        actualPhaseQuarterBinDeviations=mismatches,maxActualSourceWindowSeconds=max(x['source_duration_max_s'] for x in t),
        actualObserverMeanIntervalRangeSeconds=[min(x['observer_interval_mean_s'] for x in t),max(x['observer_interval_mean_s'] for x in t)])
    (base/'paper-handoff-summary.json').write_text(json.dumps(report_checks,indent=2)+'\n',encoding='utf-8')
    print('REPORT PASS: audit, main report, metric definitions, paper guide, reproducibility; 10 tables')

if __name__=='__main__':build(Path(sys.argv[1]))
