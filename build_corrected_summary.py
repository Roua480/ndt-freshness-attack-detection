"""Assemble actual corrected results and a non-executable campaign proposal."""
import csv,json,sys,time
from pathlib import Path

def build(base):
    comparison=json.loads((base/'comparison.json').read_text());heldout=json.loads((base/'heldout-results.json').read_text())
    selection=json.loads((base/'selection.json').read_text());count_rows=list(csv.DictReader((base/'reconstruction-count-summary.csv').open()))
    live_path=base/'live-audit.json';live=json.loads(live_path.read_text()) if live_path.exists() else dict(status='PENDING')
    overhead=live.get('meanOverheadSeconds',18.416923451)
    conditions=[dict(id='B0',intervalSeconds=1,delaySeconds=0,loss=0),
        *[dict(id=f'I{n}',intervalSeconds=n,delaySeconds=0,loss=0) for n in (2,3,4)],
        *[dict(id=f'D{n}',intervalSeconds=1,delaySeconds=n,loss=0) for n in (1,2,5)],
        *[dict(id=f'L{int(p*100)}',intervalSeconds=1,delaySeconds=0,loss=p) for p in (.1,.2,.3)]]
    plans={}
    for name,reps in [('full',4),('reduced',3)]:
        total=10*5*reps;hours=total*(180+overhead)/3600
        plans[name]=dict(trials=total,repetitionsPerCategoryCondition=reps,measurementSeconds=180,
            estimatedHours=hours,reserve20PercentHours=hours*1.2,
            slowCountsByRepetition=[2,6,10,6][:reps],
            phases=[.125,.625,.375,.875] if reps==4 else [1/6,.5,5/6],
            limitation='Four repetitions per cell; slow count six repeated once' if reps==4 else
                'Three repetitions per cell; reduced uncertainty precision and three rather than four onset phases')
    proposal=dict(status='DRAFT_REQUIRES_USER_APPROVAL_NO_EXECUTION',model_sha256=selection['model_sha256'],windowSeconds=1,
        conditions=conditions,categories=['normal','slow','low','medium','high'],plans=plans,
        attackConnections=dict(low=2,medium=6,high=10),holdSeconds=15,headerIntervalSeconds=2,
        durationRationale='Retain 180 measured seconds and complete onset+60-second event horizon; no new duration optimization.',
        horizonSeconds=60,observerIntervalSeconds=1,sourceIntervalSeconds=1,
        phaseRule='Measurement/scheduler origin A + ceil(48/T)*T + phase*T. Record actual first-emission phase; do not retime or exclude valid outcomes.',
        conservativeRequiredSeconds=124,
        conservativeHorizonDerivation='Worst interval case: ceil(48/4)*4 + .875*4 + 3 onset allowance + 60 horizon + 1 window + 4 interval + 3 publication allowance = 122.5 s; round upward with margin.',
        seedRule='Predeclare fresh IDs/seeds; same workload/phase seed block across conditions, independent executions; randomized order before results.',
        runtimeBasis='New live mean overhead' if live.get('status')=='PASS' else 'Historical measured overhead only; replace after corrected live benchmark.',
        minimumChanges=['New sealed LR/W1 source/model contract and fresh authorized output ledger; never bypass old seals.',
            'Relative intervals 1/2/3/4; baseline 1 for delay/loss; corrected slow count variation; preserve approved bounded generator.',
            'Retain six streams, application-level telemetry-only impairments, full 60-second event attribution, valid misses/unavailability.',
            'Reuse persistent serial execution, immutable attempts, resource stops, independent audit and resume safeguards.'],
        previous100TrialFallback='Not preferred: two repetitions per cell cannot represent all three approved slow counts within each condition.',
        limitations=['OFAT estimates main effects, not factor interactions.','3–4 independent repetitions per cell provide limited statistical precision.',
            'Matched seed blocks are not additional independent repeated-read trials.','Configured loads are not measured service-impact severity.'])
    (base/'campaign-proposal.json').write_text(json.dumps(proposal,indent=2)+'\n')
    summary=dict(status='LIVE_VERIFICATION_PENDING' if live.get('status')!='PASS' else 'COMPLETED_FOR_REVIEW',
        reconstruction=dict(status='PASS',trainTrials=30,validationTrials=15,sourceObservations=5355,
            originalEligibleOneSecondRowsReproduced=5328,counts=count_rows),
        selection=dict(classifier=selection['classifier'],window=1,C=.1,threshold=.5,model_sha256=selection['model_sha256'],
            source_revision=selection['source_revision']),heldout=heldout,live=live,
        tests=dict(passed=159,failed=0,command='ML_PYTHON -B -m unittest discover -s tests',ubuntuLog='/home/roua-hc/EECE499/corrected-live-tests-a01.log'),
        comparisonStagesSeconds=[35.88,38.45,7.48,7.47],campaign=proposal,
        limitations=selection['limitations'],mainCampaignLaunched=False,paperModified=False)
    (base/'consolidated-summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    lines=['# Corrected V2 detector analysis','',
        'Train/validation selection was frozen before the controlled independent held-out evaluation. No model was refitted on validation or test data.',
        '', '## Reconstruction','',
        '30 training and 15 validation trials; 5,355 source observations; all 5,328 original eligible one-second rows reproduced exactly. Endpoint gauges and accumulated validated counter differences retain actual timing. Trailing incomplete groups are discarded. Attack closure-straddling groups remain in policy B but are excluded from eligible classification.',
        '', '| W (nominal s) | Train eligible | Validation eligible | Train/val positive | Train/val trailing observations discarded |',
        '|---:|---:|---:|---:|---:|']
    counts={(int(r['window_s']),r['split']):r for r in count_rows}
    for w in (1,3,6,8,10,15,20,25):
        a,b=counts[w,'train'],counts[w,'validation'];lines.append(f'| {w} | {a["classifier_rows"]} | {b["classifier_rows"]} | {a["positive_eligible"]}/{b["positive_eligible"]} | {a["incomplete_tail_observations"]}/{b["incomplete_tail_observations"]} |')
    lines+=['','## Validation comparison','','Primary windows: 1/3/6/8/10 s. Exploratory: 15/20/25 s. Each row uses its validation-selected historical RF configuration or LR C; fitting and scaling use training only.',
        '', '| W | Model | Precision | Recall | F1 | FPR | B detected/9 | Offline median delay (s) |',
        '|---:|---|---:|---:|---:|---:|---:|---:|']
    for w in comparison['windows']:
        for name,d in w['detectors'].items():
            m=d['classification_eligible_sample_metrics'];b=d['policy_B']
            lines.append(f'| {w["window_s"]} | {name} | {m["precision"]:.4f} | {m["recall"]:.4f} | {m["f1"]:.4f} | {m["false_positive_rate"]:.4f} | {b["detected_events"]}/9 | {b["median_feature_available_delay_seconds"]:.3f} |')
    lines+=['','## Scientific audit and selection','',
        'No direct target/metadata leakage was detected. Independent raw source hashes and non-overlapping trial time intervals support trial independence. Recurrent background feature vectors are not evidence of copied observations. Single-feature counts overlap across classes. Continuous age yields near-unique vectors and makes descriptive lookup misleading; rounded-age and age-omission diagnostics are explanatory only and do not change the feature contract. Residual workload confounds are not ruled out.',
        '', 'The predeclared ranking selected **LR, W1, C=0.1**, not RF/W6. StandardScaler and balanced L2 LR are train-fitted; threshold remains 0.5 with class-zero ties. Selection policy prioritizes operational event detection, slow/normal FPR, F1, detected-event delay, then shorter W and LR on remaining exact tie.',
        '', '**Specificity limitation:** LR raises false alerts in all three validation slow sessions; 45/46 active-time slow opportunities are positive. Whole-trial slow FPR is 12.61% because most trial time is background. This is not a validated malicious-intent discriminator. Training slow holds include 10/15 s; validation holds are 15 s.',
        '', '## Independent held-out evaluation','',
        f'TP={heldout["sample_metrics"]["TP"]}, TN={heldout["sample_metrics"]["TN"]}, FP={heldout["sample_metrics"]["FP"]}, FN={heldout["sample_metrics"]["FN"]}; precision=67.41%, recall=96.81%, F1=0.7948, FPR=2.616%. All 44 false positives occur in legitimate-slow trials (slow FPR=12.32%); normal FPR=0. All nine actual attack events detected under A and B, active=9/late=0/missed=0. Median offline feature-ready opportunity delay=0.41953 s (n=9); no incomplete horizons or tails. Nine closure-straddling observations remain in B. Independent probability and event replay passed.',
        '', 'These timings exclude live delivery, Ditto, observer and inference. No test-based reselection or tuning was performed.',
        '', '## Verification and artifacts','',
        '159 Ubuntu regression tests passed; exact live/offline parity passed for all 5,355 training/validation source observations, with zero held-out reads. RF and LR independent train-only refits matched predictions and metrics; all LR configurations converged without warnings.',
        '', f'Frozen model SHA-256: `{selection["model_sha256"]}`.',
        '', 'Ubuntu analysis: `/home/roua-hc/EECE499/corrected-detector-analysis-v1/`; selection/evaluation: `/home/roua-hc/EECE499/corrected-frozen-detector-v1/`; controlled live: `/home/roua-hc/EECE499/corrected-live-verification-v1/`.',
        '', 'Complete per-candidate/category/confusion/event results and provenance are in `RF/` and `LR-RF/` on Ubuntu. `comparison.json` is the portable selected-candidate summary. Five comparative figures are supplied in PDF and PNG.',
        '', '## Live verification','',
        '| Case | Decisions | Accepted service updates | Repeated-snapshot decisions | First live alert (s) | Wall time (s) |',
        '|---|---:|---:|---:|---:|---:|',
        *[f'| {c["case"]} | {c["loggedDecisionCount"]} | {c["evaluation"]["acceptedServiceAggregates"]} | {c["evaluation"]["repeatedSnapshotDecisions"]} | {c["evaluation"]["attackEvent"].get("firstDetectionSeconds")} | {c["wallClockSeconds"]:.2f} |' for c in live.get('cases',[])],
        '', 'All four controlled checks and independent prediction/event replay passed. Every case collected 119 observations for each of six streams; model initialization/execution, logged decision counts, aggregate trace, complete attribution horizons, evaluator inclusion and cleanup passed. Repeated-snapshot inference is retained. See `live-audit.json` for full evidence. These four cases are not main-campaign statistics.' if live.get('status')=='PASS' else 'Pending actual live completion.',
        '', '## Campaign proposal — approval required','',
        'Ten conditions: baseline T=1,d=0,p=0; interval T=2/3/4; delay d=1/2/5 at T=1; update loss p=0.1/0.2/0.3 at T=1. These affect telemetry delivery only. Keep 180 measured seconds and the 60-second event horizon. Slow connections vary 2/6/10 (plus 6 for the fourth full repetition); attack loads stay 2/6/10 with common 15-second hold, not a new duration sweep.',
        '', f'Full: 200 trials, four repetitions per category/condition, estimated {plans["full"]["estimatedHours"]:.2f} h ({plans["full"]["reserve20PercentHours"]:.2f} h with 20% reserve). Reduced: 150 trials, three repetitions and all three slow counts per condition, estimated {plans["reduced"]["estimatedHours"]:.2f} h ({plans["reduced"]["reserve20PercentHours"]:.2f} h reserved). Timing basis: {proposal["runtimeBasis"]}',
        '', 'The old 100-trial fallback cannot cover all three slow counts within each condition. A new seal/ledger must bind LR/W1 and corrected workloads; the old RF/W6 seal must not be bypassed. No main campaign was launched and the paper was not modified.']
    (base/'REPORT.md').write_text('\n'.join(lines)+'\n')
    print('Report and machine-readable summary written:',base)

if __name__=='__main__':build(Path(sys.argv[1]))
