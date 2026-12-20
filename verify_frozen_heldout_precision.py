#!/usr/bin/env python3
"""Supplemental independent replay after a preserved floating-point equality failure.

The original frozen verifier remains unmodified and hash-verified. No fitting,
model selection, artifact change, or evaluation rerun occurs here.
"""
from verify_frozen_heldout import (
    argparse,Counter,json,Path,sys,np,RandomForestClassifier,
    verify_selection,check_model,write_once,HeldoutGuard,frozen_unchanged,
    accepted_test_specs,matrix,forbid_fit,FEATURES,validate_source,load,sha,require,
    score,same_metrics,independent_events,independent_b,independent_groups,report_markdown)


def check_probability_roundoff(actual,saved):
    actual=np.asarray(actual,dtype=float);saved=np.asarray(saved,dtype=float)
    require(actual.shape==saved.shape and np.isfinite(actual).all() and np.isfinite(saved).all(),'Invalid probabilities')
    require(((0<=actual)&(actual<=1)&(0<=saved)&(saved<=1)).all(),'Out-of-range probabilities')
    np.testing.assert_allclose(actual,saved,rtol=0,atol=1e-14)
    require(np.array_equal(actual>0.5,saved>0.5),'Roundoff changed operating-threshold decisions')
    return dict(absolute_tolerance=1e-14,relative_tolerance=0,
        maximum_absolute_difference=float(np.max(np.abs(actual-saved))) if len(actual) else 0,
        nonidentical_probability_count=int(np.count_nonzero(actual!=saved)),
        bitwise_identical=bool(np.array_equal(actual,saved)),threshold_decisions_identical=True)


def verify(output):
    output=output.resolve();selection,seal=verify_selection(output);frozen_unchanged(selection)
    amendment=load(output/'replay-amendment-v1.json')
    require(amendment['selection_sha256']==seal['selection_sha256'] and amendment['verifier_sha256']==sha(Path(__file__)), 'Replay amendment mismatch')
    root=output/'evaluation';original=load(root/'provenance.json');result=load(root/'results.json')
    require(original['selection_sha256']==seal['selection_sha256'],'Selection provenance mismatch')
    require(original['first_heldout_access_request_unix_ns']>seal['verified_before_test_unix_ns'],'Selection not frozen before access')
    for name,h in original['output_sha256'].items():require(sha(root/name)==h,'Evaluation output hash mismatch')
    log=(output/'independent-replay-access-a02.jsonl').open('x')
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
    probability_check=check_probability_roundoff(prob,[r['attack_probability'] for r in saved])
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
        exact_features=FEATURES,predictions_identical=True,probability_replay=probability_check,independent_metrics_match=True,
        policy_A_independently_recomputed=True,policy_B_independently_recomputed=True,misses_retained=True,
        raw_and_frozen_artifacts_unchanged=True,selected_model_unchanged=True,fit_calls=0,other_models_evaluated=0,
        command=sys.argv,verifier_sha256=sha(Path(__file__)))
    log.close();write_once(output/'verification.json',verification)
    (output/'heldout-report.md').write_text(report_markdown(selection,seal,result,verification,ae,be)+
        '\n## Preserved technical replay failure\n\nThe first replay stopped because three of 285 probability values differed by up to 1.11e-16 in parallel floating-point reduction. No class prediction differed. The original replay log and access journal remain unchanged. The supplemental replay uses absolute probability tolerance 1e-14 (zero relative tolerance), requires exact threshold decisions, class predictions, metrics and event records, and reports the actual differences. Selection/model/threshold were never amended. See replay-amendment-v1.json and verification.json.\n')
    print(json.dumps(dict(verification=verification,results=result),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--selection-directory',type=Path,required=True)
    a=p.parse_args();verify(a.selection_directory)
