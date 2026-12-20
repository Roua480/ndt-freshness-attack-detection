#!/usr/bin/env python3
"""Independent fixed-model held-out replay: reaggregate raw rows, never fit."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from freeze_primary_detector import verify_selection,check_model,write_once
from evaluate_frozen_heldout import HeldoutGuard,frozen_unchanged,accepted_test_specs,matrix,forbid_fit
from reconstruct_prospective_windows import FEATURES,COUNT_KEYS,validate_source,load,sha,require
from verify_prospective_rf_windows import score,same_metrics,independent_events
from verify_lr_rf_comparison import independent_b


def independent_groups(observations,spec,truth):
    """Separate aggregation implementation, independent of aggregate()."""
    result=[];attack=truth if spec['mode']=='attack' else None
    i=0
    while i+6<=len(observations):
        chunk=observations[i:i+6];first,last=chunk[0],chunk[-1]
        start,end=first['observationStartMonotonicNs'],last['observationEndMonotonicNs']
        closure=bool(attack and start<attack['actualEndMonotonicNs']<end)
        row=dict(trial_id=spec['trialId'],split='test',category=spec['category'],nominal_window_s=6,
            sample_id=f'{spec["trialId"]}:w6:{first["sequenceId"]}-{last["sequenceId"]}',
            window_start_ns=start,window_end_ns=end,actual_window_duration_ns=end-start,
            feature_available_ns=max(o['featureReadyMonotonicNs'] for o in chunk),
            source_sequence_ids=[o['sequenceId'] for o in chunk],classification_eligible=not closure,
            label=int(bool(attack and start<attack['actualEndMonotonicNs'] and end>attack['actualStartMonotonicNs'])))
        row.update({feature:last['values'][feature] for feature in FEATURES[:3]})
        for feature,counter in COUNT_KEYS.items():
            endpoint_delta=last['cumulativeCountersEnd'][counter]-first['cumulativeCountersStart'][counter]
            require(endpoint_delta==sum(o['values'][feature] for o in chunk),'Independent counter aggregation mismatch')
            row[feature]=endpoint_delta
        result.append(row);i+=6
    return result,observations[i:]


def report_markdown(selection,seal,result,verification,ae,be):
    m=result['sample_metrics'];lines=['# Frozen RF W=6: independent held-out evaluation','',
        'This is independent offline held-out evaluation, not a live synchronization experiment. The approved RF, window, features and threshold were frozen before any held-out observation access. No fitting, tuning or reselection occurred.','',
        f"Selection SHA-256: `{seal['selection_sha256']}`; model SHA-256: `{selection['model_sha256']}`.",
        f"Source revision: `{selection['source_revisions']['selection_tool']}`. Original starting revision: `{selection['source_revisions']['start']}`.",
        f"Selection record: `{selection['created_utc']}`; verified seal time ns: {seal['verified_before_test_unix_ns']}; first evaluation held-out open request ns: {verification['first_evaluation_heldout_access_ns']}.",'',
        '## Fixed detector and reconstruction','',
        'Unchanged existing W=6 RF artifact: 200 trees, depth 4, minimum leaf 2, balanced weights, seed 499. Default sklearn binary threshold 0.5; exact tie selects normal. The model was originally fit on training trials only. Selection used training/validation evidence and the user’s explicit W=6 approval.',
        'Ordered features: '+', '.join('`'+x+'`' for x in FEATURES)+'. Gauges use the final source observation; the two count features sum validated deltas and equal cumulative endpoint differences. Six consecutive nominal-one-second observations per non-overlapping group; retain the shortened first observation, actual boundaries/durations, and discard incomplete tails. No interpolation, normalization or cross-trial mixing.',
        'Attack labels use independent actual start/end timestamps and strict temporal overlap; groups strictly straddling closure are excluded from classification A but retained for operational B. Ground truth, workload category and timestamps are not model features.','',
        '## Coverage and classification','',
        f"Trials: {result['test_trials']}; categories: {result['category_trial_counts']}; actual attacks: {result['actual_attack_events']}.",
        f"Source observations: {result['source_observations']}; completed W=6 groups: {result['all_completed_windows']}; eligible classification groups: {result['classification_eligible_windows']}; closure-straddling groups: {result['closure_straddling_windows']}; discarded tail source observations: {result['incomplete_tail_observations']}.",
        f"TP={m['TP']}, TN={m['TN']}, FP={m['FP']}, FN={m['FN']}; precision={m['precision']:.6f}, recall={m['recall']:.6f}, F1={m['f1']:.6f}, FPR={m['false_positive_rate']:.6f}, accuracy={m['accuracy']:.6f}.",
        f"Confusion matrix (true rows normal/attack; predicted columns normal/attack): `{m['confusion_matrix']}`. Eligible support: {m['positive_samples']} positive, {m['negative_samples']} negative.",'',
        '| Category | Samples | TP | TN | FP | FN | Precision | Recall | F1 | FPR |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for category,m in result['category_metrics'].items():
        vals=[category,*[m[k] for k in ('samples','TP','TN','FP','FN')],
              *[('undefined' if k=='recall' and not m['recall_defined'] or k=='precision' and not m['precision_defined'] else f'{m[k]:.6f}') for k in ('precision','recall','f1','false_positive_rate')]]
        lines.append('| '+' | '.join(str(x) for x in vals)+' |')
    lines+=['','Normal and legitimate-slow have no positive ground truth; their recall is undefined. Category denotes the entire trial, including benign pre/postattack windows.','',
        '## Event policies and results','',
        'A: unchanged eligible-positive source-window methodology. B: every completed W=6 group, with the same frozen attribution rule as validation: same trial; strict window/actual-attack overlap; a constituent service observation with source-status end in [attack start, attack end), incomplete requests >0, no future source/read; feature readiness at or before onset+60 s. Unrelated post-onset positives do not count. First qualifying positive ordered by feature-ready time, window end and sample ID; availability before closure is active, at/after closure is late. Every actual attack remains in the denominator; misses have null delay.',
        'Temporal witnesses establish attack-period service evidence in the contributing observations, not which connection or feature caused the prediction.','',
        '| Policy | Covered/total | Detected/total | Conditional recall | All-event recall | Active | Late | Missed | Median ready delay s | Detected n | Median window-end delay s |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for policy in ('A','B'):
        x=result['policy_'+policy]
        vals=[policy,f"{x['covered_attack_events']}/{x['total_attack_events']}",f"{x['detected_events']}/{x['total_attack_events']}",
            x['conditional_detector_event_recall'],x['end_to_end_offline_event_recall'],x['active_events'],x['late_events'],x['missed_events'],
            x['median_feature_available_delay_seconds'],x['delay_denominator_detected_events'],x['median_window_end_delay_seconds']]
        lines.append('| '+' | '.join(str(v) for v in vals)+' |')
    b=result['policy_B']
    lines+=['',f"Policy B incomplete horizons: measurement={b['incomplete_measurement_horizons']}, raw source={b['incomplete_source_horizons']}, completed windows={b['incomplete_completed_window_horizons']}. Discarded tails overlapping attacks={b['attacks_overlapping_discarded_tails']}. Per-trial actual durations, source coverage and discarded sequence IDs are retained in reconstruction-audit.json; per-event horizon flags and witnesses in policy-B-events.json.",'',
        '## Independent verification and limitations','',
        f"Independent replay: {verification['status']}; all 15 trials re-read, raw grouping independently implemented, endpoint gauges/cumulative deltas/labels/tails checked, predictions and probabilities replayed without fitting, metrics recomputed independently, and A/B event evidence independently reproduced. Selection predates held-out access; model, selection, frozen train/validation reconstruction, RF and LR artifacts and raw input hashes are unchanged.",
        'The train/validation LR scientific comparison remains unchanged at ../prospective-lr-rf-comparison-v1/comparison-report.md. Its results are not replaced by test-driven model selection. No LR test predictions were made.',
        'Only nine held-out attack trials and three trials per category limit generalization. Windows within a trial are correlated; offline feature-ready delay omits live aggregation, model inference, polling, Ditto and synchronization effects. Nominal W=6 is six source observations, not exactly six wall-clock seconds. A and B intentionally answer different coverage questions.',
        'Readiness: the selected artifact is verified for offline W=6 inference and can be taken forward for reviewed live integration work. It has not been deployed, and live W=6 aggregation/schema/timing equivalence and end-to-end operation must be validated before synchronization experiments. No live readiness claim follows from this held-out evaluation.',
        'Selection immutability uses exclusive creation, fsync, read-only file mode and verified SHA-256; it is not an administrator-proof filesystem immutable flag. Access timestamps are process audit evidence, not external trusted timestamping. Read-only guards plus before/after hashes cover all accessed raw evidence and complete frozen analysis directories; no claim is made about unrelated VM processes.',
        'All output, access logs, hashes, exact commands and event evidence are separate from the frozen source directories. No failed or missed valid event has been removed. Stop for review; do not change selection in response to these results.']
    return '\n'.join(lines)+'\n'


def verify(output):
    output=output.resolve();selection,seal=verify_selection(output);frozen_unchanged(selection)
    root=output/'evaluation';original=load(root/'provenance.json');result=load(root/'results.json')
    require(original['selection_sha256']==seal['selection_sha256'],'Selection provenance mismatch')
    require(original['first_heldout_access_request_unix_ns']>seal['verified_before_test_unix_ns'],'Selection not frozen before access')
    for name,h in original['output_sha256'].items():require(sha(root/name)==h,'Evaluation output hash mismatch')
    log=(output/'independent-replay-access.jsonl').open('x')
    raw=output.parent/'prospective-v1-raw';guard=HeldoutGuard(raw,selection,seal,output,log);sys.addaudithook(guard.hook)
    RandomForestClassifier.fit=forbid_fit
    hashes={};specs,accepted=accepted_test_specs(raw,guard,hashes)
    expected=[];sources={};events=[];tail_count=source_count=0
    saved=[json.loads(line) for line in (root/'all-windows.jsonl').read_text().splitlines()]
    audits=load(root/'reconstruction-audit.json')
    for spec in specs:
        identity=spec['trialId'];attempt=accepted[identity]['attemptId'];trial=raw/'prospective'/identity/attempt
        context=load(trial/'attempt.json');integration=load(trial/'run/integration-results.json')
        require(context['planned']==spec and context['provenance']['gitCommit']==selection['source_revisions']['collection'],'Replay context mismatch')
        journal=[json.loads(line) for line in (trial/'run/collector.jsonl').read_text().splitlines()]
        service=[o for o in journal if o['streamId']=='service_A'];obs=[o for o in service if o['kind']=='observation']
        baseline=[o for o in service if o['kind']=='initial_counter_baseline'];require(len(baseline)==1,'Replay baseline mismatch')
        validate_source(obs,baseline[0],context['runId'],integration['measurementStartMonotonicNs'],integration['measurementEndMonotonicNs'])
        truth=load(trial/'run/probe-ground-truth.json') if spec['mode']!='normal' else None
        rows,tail=independent_groups(obs,spec,truth)
        actual=[r for r in saved if r['trial_id']==identity];require(len(actual)==len(rows),'Replay group count mismatch')
        for new,old in zip(rows,actual):
            require(all(old[k]==v for k,v in new.items()),'Independent reconstruction mismatch')
            require(old['source_run_id']==context['runId'] and old['attempt_id']==attempt,'Replay group provenance mismatch')
        audit=next(a for a in audits if a['trial_id']==identity)
        require(audit['tail_sequence_ids']==[o['sequenceId'] for o in tail] and audit['source_observations']==len(obs) and
                audit['source_coverage_ns']==obs[-1]['observationEndMonotonicNs']-obs[0]['observationStartMonotonicNs'],'Tail/coverage mismatch')
        expected.extend(rows);tail_count+=len(tail);source_count+=len(obs)
        sources[identity]=dict(observations={o['sequenceId']:o for o in obs},measurement_end_ns=integration['measurementEndMonotonicNs'])
        events.append(dict(trial_id=identity,split='test',category=spec['category'],actual_attack_event=spec['mode']=='attack',ground_truth=truth))
    require(len({r['trial_id'] for r in expected})==15 and {r['split'] for r in expected}=={'test'},'Replay split membership mismatch')
    model=check_model(Path(selection['model_path']))['model'];pred=model.predict(matrix(expected));prob=model.predict_proba(matrix(expected))[:,1]
    require(np.array_equal(pred,[r['prediction'] for r in saved]),'Independent prediction mismatch')
    np.testing.assert_array_equal(prob,[r['attack_probability'] for r in saved])
    ix=[i for i,r in enumerate(expected) if r['classification_eligible']];eligible=[expected[i] for i in ix];ep=pred[ix]
    same_metrics(score(np.asarray([r['label'] for r in eligible]),ep),result['sample_metrics'])
    for category,m in result['category_metrics'].items():
        ind=[i for i,r in enumerate(eligible) if r['category']==category]
        same_metrics(score(np.asarray([eligible[i]['label'] for i in ind]),ep[ind]),m)
    ae,am=independent_events(events,eligible,ep,split='test')
    for e in ae:e['outcome']='missed' if not e['detected'] else 'active' if e['first_positive_feature_available_ns']<e['attack_end_ns'] else 'late'
    am.update(active_events=sum(e['outcome']=='active' for e in ae),late_events=sum(e['outcome']=='late' for e in ae),missed_events=sum(e['outcome']=='missed' for e in ae))
    be,bm=independent_b(events,expected,pred,sources,split='test')
    require(ae==load(root/'policy-A-events.json') and am==result['policy_A'],'Independent policy A mismatch')
    require(be==load(root/'policy-B-events.json') and bm==result['policy_B'],'Independent policy B mismatch')
    require(source_count==result['source_observations'] and tail_count==result['incomplete_tail_observations'],'Source/tail count mismatch')
    for name,h in original['raw_sha256'].items():require(sha(raw/name)==h,'Frozen raw hash mismatch')
    for name,h in hashes.items():require(original['raw_sha256'][name]==h,'Raw metadata mismatch')
    frozen_unchanged(selection);verify_selection(output)
    require(not guard.denied,'Verifier attempted forbidden access')
    verification=dict(status='PASS',selection_predates_heldout_access=True,selection_sha256=seal['selection_sha256'],
        first_evaluation_heldout_access_ns=original['first_heldout_access_request_unix_ns'],seal_unix_ns=seal['verified_before_test_unix_ns'],
        trials=15,category_counts=dict(Counter(s['category'] for s in specs)),attack_events=9,
        independently_reconstructed_groups=len(expected),source_observations=source_count,discarded_tail_observations=tail_count,
        exact_features=FEATURES,predictions_identical=True,probabilities_identical=True,independent_metrics_match=True,
        policy_A_independently_recomputed=True,policy_B_independently_recomputed=True,misses_retained=True,
        raw_and_frozen_artifacts_unchanged=True,selected_model_unchanged=True,fit_calls=0,other_models_evaluated=0,
        command=sys.argv,verifier_sha256=sha(Path(__file__)))
    log.close();write_once(output/'verification.json',verification)
    (output/'heldout-report.md').write_text(report_markdown(selection,seal,result,verification,ae,be))
    print(json.dumps(dict(verification=verification,results=result),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--selection-directory',type=Path,required=True)
    a=p.parse_args();verify(a.selection_directory)
