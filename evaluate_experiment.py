"""Evaluate logged current-state decisions and attack attribution; never modify run logs."""
import argparse
import hashlib
import json
import math
import statistics
from collections import Counter
from pathlib import Path

NS = 10**9
HORIZON_NS = 20 * NS
MODEL_SHA = 'b78a8b7cd6a2a935f0caf47198733857dc10fc5a5abdb4a65f80732fe217bc16'
FEATURES = ['active_http_connections', 'incomplete_http_requests',
            'max_incomplete_age_seconds', 'accepted_connections_per_window',
            'completed_requests_per_window']


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text())


def records(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def active(t, attack):
    return int(attack is not None and attack[0] <= t < attack[1])


def overlap(a, b, attack):
    return int(attack is not None and a < attack[1] and b > attack[0])


def ratio(a, b):
    return a / b if b else None


def metrics(pairs):
    c = Counter(pairs)
    tn, fp, fn, tp = (c[0, 0], c[0, 1], c[1, 0], c[1, 1])
    return dict(TN=tn, FP=fp, FN=fn, TP=tp,
                precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn),
                F1=ratio(2*tp, 2*tp+fp+fn), FPR=ratio(fp, fp+tn))


def event_result(attack, positives):
    if attack is None:
        return dict(outcome='not_applicable', firstDetectionSeconds=None)
    a, b = attack
    times = sorted(t for t, attributable in positives
                   if attributable and a <= t <= a+HORIZON_NS)
    if not times:
        return dict(outcome='missed', firstDetectionSeconds=None)
    return dict(outcome='active' if times[0] < b else 'late',
                firstDetectionSeconds=(times[0]-a)/NS)


def evaluate(root, model=None):
    manifest = load(root/'integration-manifest.json')
    if 'primaryDetectorContract' in manifest:
        from evaluate_live_w6 import evaluate as evaluate_primary
        return evaluate_primary(root,model)
    meta = load(root/'dataset-trial.json')
    result = load(root/'integration-results.json')
    run = manifest['runId']
    require(meta['trialId'] == run == result['runId'], 'Run metadata mismatch')
    require(not result.get('invalidTrialReasons'), str(result.get('invalidTrialReasons')))
    require(result['integrationPassed'], 'Integration failed')
    require(manifest.get('randomForestEnabled') is True, 'Detector intentionally disabled or enablement unrecorded')
    require(result.get('detectorInitialized') is True, 'Detector initialization unverified')
    require(result.get('modelExecuted') is True and result.get('modelDecisionCount', 0) > 0,
            'Detector executed no inference decisions')
    mode = meta['mode']
    require(mode in ('attack', 'normal', 'legitimate-slow'), 'Unknown mode')
    start = result.get('measurementStartMonotonicNs')
    end = result.get('measurementEndMonotonicNs')
    require(isinstance(start, int) and isinstance(end, int), 'Measured trial bounds unavailable')
    require(start < end, 'Invalid measured trial bounds')
    attack = None
    if mode == 'attack':
        truth = load(root/'probe-ground-truth.json')
        require(truth == meta['attackGroundTruth'], 'Ground truth mismatch')
        require(truth['mode'] == 'attack', 'Wrong ground truth mode')
        attack = (truth['actualStartMonotonicNs'], truth['actualEndMonotonicNs'])
        require(attack[0] < attack[1], 'Invalid attack timestamps')
        require(start <= attack[0] and max(attack[1], attack[0]+HORIZON_NS) <= end,
                'Incomplete attack attribution horizon within measured trial')
    obs = {}
    for r in records(root/'collector.jsonl'):
        if r.get('kind') != 'observation' or r.get('streamId') != 'service_A':
            continue
        require(r.get('runId', run) == run, 'Collector run mismatch')
        seq = r['sequenceId']
        require(seq not in obs, 'Duplicate collector sequence')
        require(r['observationStartMonotonicNs'] < r['observationEndMonotonicNs'],
                'Invalid observation window')
        obs[seq] = r
    delivery = records(root/'delivery.jsonl')
    service = [r for r in delivery if r.get('streamId') == 'service_A']
    require(all(r['runId'] == run for r in service), 'Delivery run mismatch')
    accepted = {r['sequenceId'] for r in service if r['status'] == 'accepted'}
    reads = [r for r in records(root/'twin-reads.jsonl') if r.get('streamId') == 'service_A']
    require(bool(reads), 'No logged service read attempts')
    pairs, positives, ages, inference, historical = [], [], [], [], []
    unavailable = Counter()
    unavailable_active_start = 0
    fp_sources = Counter()
    episodes = Counter()
    previous_fp = None
    staged = sorted(reads, key=lambda r: r['readStartMonotonicNs'])
    for r in staged:
        require(r['runId'] == run, 'Read run mismatch')
        if r['kind'] != 'twin_model_decision':
            status = r.get('detectorStatus', r['kind'])
            require(status != 'disabled', 'Detector was disabled')
            unavailable[status] += 1
            unavailable_active_start += active(r['readStartMonotonicNs'], attack)
            previous_fp = None  # episode continuity across unavailable reads is unknown
            continue
        seq = r['sequenceId']
        require(seq in obs and seq in accepted, 'Decision source not collected/accepted')
        s = obs[seq]
        a, b = s['observationStartMonotonicNs'], s['observationEndMonotonicNs']
        t = r['decisionEndMonotonicNs']
        require(start <= r['decisionStartMonotonicNs'] <= t <= end,
                'Detector decision outside measured trial bounds')
        require(r['values'] == s['values'], 'Decision values mismatch')
        require(r['detectorSource'] == 'ditto_service_A' and r['initialized'], 'Wrong detector source')
        require(r['readStartMonotonicNs'] <= r['readEndMonotonicNs'] <= r['decisionStartMonotonicNs'] <= t
                and b <= r['readEndMonotonicNs'],
                'Invalid ordered decision timestamps')
        require(t-b == r['decisionObservationAgeNs'], 'Decision age mismatch')
        require(r['readEndMonotonicNs']-b == r['observationAgeNs'], 'Read age mismatch')
        require(t-r['decisionStartMonotonicNs'] == r['inferenceDurationNs'], 'Inference duration mismatch')
        p = r['prediction']
        require(p in (0,1), 'Invalid prediction')
        y = active(t, attack)
        z = overlap(a, b, attack)
        pairs.append((y,p))
        if not (attack and a < attack[1] < b):
            historical.append((z,p))
        ages.append((t-b)/NS); inference.append(r['inferenceDurationNs']/NS)
        fp_type = None
        if p:
            positives.append((t,z))
            if not y:
                fp_type = ('late_attack_snapshot' if z else
                           'legitimate_slow_trial' if mode == 'legitimate-slow' else
                           'other_benign_time')
                fp_sources[fp_type] += 1
                if fp_type != previous_fp:
                    episodes[fp_type] += 1
        previous_fp = fp_type
    c = Counter(r['status'] for r in service)
    require(len(pairs) == result['modelDecisionCount'], 'Model decision count mismatch')
    age_sorted = sorted(ages)
    output = dict(runId=run, mode=mode, config=manifest['config'],
                  currentState=metrics(pairs), sourceWindow=metrics(historical),
                  sourceWindowExcludedClosureDecisions=len(pairs)-len(historical),
                  attackEvent=event_result(attack, positives),
                  falsePositiveTypes=dict(fp_sources), falsePositiveEpisodes=dict(episodes),
                  positiveAttackSnapshotsAfterHorizon=sum(bool(z and attack and t > attack[0]+HORIZON_NS) for t,z in positives),
                  serviceReadAttempts=len(reads), decisions=len(pairs),
                  unavailableReadOutcomes=dict(unavailable), unavailableAttackActiveAtReadStart=unavailable_active_start,
                  availability=ratio(len(pairs),len(reads)),
                  meanAgeSeconds=statistics.mean(ages) if ages else None, maxAgeSeconds=max(ages) if ages else None,
                  p95AgeSeconds=age_sorted[math.ceil(.95*len(ages))-1] if ages else None,
                  meanInferenceSeconds=statistics.mean(inference) if inference else None,
                  serviceDelivery=dict(c), realizedConfiguredLoss=ratio(c['configured_drop'], c['configured_drop']+c['queued']),
                  acceptedServicePayloadBytes=sum(r.get('jsonPayloadBytes',0) for r in service if r['status']=='accepted'),
                  acceptedAllStreamPayloadBytes=sum(r.get('jsonPayloadBytes',0) for r in delivery if r['status']=='accepted'),
                  parentProcessCpuSeconds=result['parentProcessCpuNs']/NS,
                  elapsedSeconds=result['elapsedMonotonicNs']/NS,
                  actualAttackDurationSeconds=(attack[1]-attack[0])/NS if attack else None)
    if model is not None:
        import pandas as pd
        eligible = [(s, overlap(s['observationStartMonotonicNs'], s['observationEndMonotonicNs'], attack))
                    for s in obs.values()
                    if not (attack and s['observationStartMonotonicNs'] < attack[1] < s['observationEndMonotonicNs'])]
        require(bool(eligible), 'No eligible fresh observations')
        frame = pd.DataFrame([{k: s['values'][k] for k in FEATURES} for s,_ in eligible], columns=FEATURES)
        pred = model.predict(frame)
        output['freshCollectorReference'] = metrics([(y,int(p)) for (_,y),p in zip(eligible,pred)])
        output['freshCollectorExcludedClosureWindows'] = len(obs)-len(eligible)
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('runs', nargs='+', type=Path)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--fresh-reference', action='store_true')
    args = p.parse_args()
    model = None
    if args.fresh_reference and not any('primaryDetectorContract' in load(r/'integration-manifest.json') for r in args.runs):
        import joblib
        path = Path('models/frozen_detector/model.joblib')
        require(hashlib.sha256(path.read_bytes()).hexdigest() == MODEL_SHA, 'Frozen checksum mismatch')
        bundle = joblib.load(path)
        require(list(bundle['features']) == FEATURES, 'Unexpected frozen features')
        model = bundle['model']
    results, invalid = [], []
    for root in args.runs:
        try:
            reference=model
            if args.fresh_reference and 'primaryDetectorContract' in load(root/'integration-manifest.json'):
                from live_rf_w6 import load_model
                reference=load_model()
            elif args.fresh_reference and reference is None:
                import joblib
                path=Path('models/frozen_detector/model.joblib')
                require(hashlib.sha256(path.read_bytes()).hexdigest()==MODEL_SHA,'Frozen checksum mismatch')
                bundle=joblib.load(path);require(list(bundle['features'])==FEATURES,'Unexpected frozen features')
                reference=bundle['model']
            results.append(evaluate(root,reference))
        except ValueError as exc:
            invalid.append(dict(trial=str(root), invalidationReason=str(exc)))
    require(len({r['runId'] for r in results}) == len(results), 'Duplicate trial IDs')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(results,indent=2,allow_nan=False)+'\n')
    args.output.with_suffix('.invalid.json').write_text(json.dumps(invalid,indent=2)+'\n')
    for r in results:
        print(r['runId'], json.dumps({k:r[k] for k in ('currentState','attackEvent','serviceReadAttempts','decisions','unavailableReadOutcomes','availability')},allow_nan=False))
    print('Saved:',args.output)


if __name__ == '__main__':
    main()


