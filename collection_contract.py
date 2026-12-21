"""Prospective collection contracts; no network execution or model selection."""
import hashlib
import json
import math
import re
from http_telemetry import COUNTERS, GAUGES

CATEGORIES = {'normal': ('normal', None), 'slow': ('legitimate-slow', 4),
              'low': ('attack', 2), 'medium': ('attack', 6), 'high': ('attack', 10)}
SPLITS = ['train'] * 6 + ['validation'] * 3 + ['test'] * 3
HOLDS = [6, 10, 15] * 4
ONSETS = [20, 27, 34, 41, 48, 55, 22, 37, 52, 24, 39, 54]
FROZEN_CONTRACT_SHA256 = '09b02a0665a322980dec6e206258d4b82dac02183fadb02475354a9e17ff3ef8'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(document):
    return hashlib.sha256(json.dumps(document, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def validate_manifest(document):
    if document.get('schema')=='eece499-collection-v2':
        from revised_workload_contract import validate_manifest_v2
        return validate_manifest_v2(document)
    require(document['schema'] == 'eece499-collection-v1', 'Unknown manifest schema')
    purpose = document['purpose']
    require(purpose in ('pilot', 'prospective'), 'Unknown collection purpose')
    require(document['status'] == 'provisional-pilot-validation-required', 'Unrecognized status')
    rows = document['trials']
    require(len(rows) == (60 if purpose == 'prospective' else 8), 'Wrong manifest size')
    ids, seeds = set(), set()
    for row in rows:
        identity = row['trialId']
        require(re.fullmatch(r'[A-Za-z0-9_-]{1,48}', identity), 'Unsafe trial identity')
        require(identity.startswith('prospective-v1-' if purpose == 'prospective' else 'pilot-v1-'),
                'Pilot/prospective identity mismatch')
        require(identity not in ids and row['seed'] not in seeds, 'Duplicate identity or seed')
        ids.add(identity); seeds.add(row['seed'])
        category = row['category']
        require(category in CATEGORIES, 'Unknown workload category')
        mode, count = CATEGORIES[category]
        require(row['mode'] == mode and row['connections'] == count, 'Category/mode/intensity mismatch')
        require(type(row['seed']) is int, 'Seed must be an integer')
        require(row['split'] in (('train', 'validation', 'test') if purpose == 'prospective' else ('pilot',)),
                'Pilot records cannot enter prospective splits')
        for key in ('durationSeconds', 'onsetSeconds', 'attributionHorizonSeconds',
                    'headerIntervalSeconds', 'sampleIntervalSeconds'):
            require(type(row[key]) in (int, float) and math.isfinite(row[key]), 'Invalid timing')
        require(row['durationSeconds'] == 120 and row['sampleIntervalSeconds'] == 1,
                'Collection uses the approved 120-second, one-second contract')
        require(row['headerIntervalSeconds'] == 2 and row['attributionHorizonSeconds'] == 60,
                'Unexpected collection timing contract')
        require(8 <= row['onsetSeconds'] <= 55, 'Onset outside approved bounds')
        require(row['onsetSeconds'] + row['attributionHorizonSeconds'] < row['durationSeconds'],
                'Insufficient nominal measurement horizon')
        require(row['holdSeconds'] is None if mode == 'normal' else
                row['holdSeconds'] in (6, 10, 15), 'Unexpected hold duration')
    if purpose == 'prospective':
        for c, (category, (mode, count)) in enumerate(CATEGORIES.items()):
            for r in range(1, 13):
                expected = dict(trialId=f'prospective-v1-{category}-{r:02}', category=category,
                                mode=mode, connections=count, split=SPLITS[r-1],
                                seed=41000+100*c+r, durationSeconds=120, onsetSeconds=ONSETS[r-1],
                                holdSeconds=None if mode == 'normal' else HOLDS[r-1],
                                headerIntervalSeconds=2, attributionHorizonSeconds=60,
                                sampleIntervalSeconds=1)
                require(expected in rows, 'Prospective identity, split, or parameters changed')
    return document


def load_manifest(path):
    raw = path.read_bytes()
    document = validate_manifest(json.loads(raw))
    return document, hashlib.sha256(raw).hexdigest()


def authorize_trial(document, identity, execute=False, frozen_contract=None):
    matches = [r for r in document['trials'] if r['trialId'] == identity]
    require(len(matches) == 1, 'Trial not found exactly once')
    row = matches[0]
    if execute:
        if document['purpose'] != 'pilot':
            require(frozen_contract is not None, 'Prospective execution is locked without the frozen Stage 2B contract')
            validate_frozen_contract(document, frozen_contract)
    return row.copy()


def validate_frozen_contract(document, contract):
    if document.get('schema')=='eece499-collection-v2':
        from corrected_collection import validate_authorization
        return validate_authorization(document,contract)
    require(digest(contract) == FROZEN_CONTRACT_SHA256, 'Frozen contract changed')
    validate_manifest(document)
    require(document['purpose'] == 'prospective', 'Frozen authorization is prospective only')
    require(digest(document) == contract['manifestCanonicalSha256'], 'Frozen manifest changed')
    return contract


def validate_observations(rows, run_id, start, end):
    require(type(start) is int and type(end) is int and start < end, 'Invalid measurement boundaries')
    require(bool(rows), 'No service observations')
    previous = None
    for row in rows:
        a, b = row['observationStartMonotonicNs'], row['observationEndMonotonicNs']
        require(row['runId'] == run_id and row['streamId'] == 'service_A', 'Observation identity mismatch')
        require(type(a) is int and type(b) is int and start <= a < b <= end,
                'Observation outside measurement boundaries')
        require(row['windowDurationNs'] == b-a, 'Incorrect observation duration')
        require(a <= row['counterReadStartMonotonicNs'] <= b, 'Invalid counter read timestamps')
        require(row['counterReadEndMonotonicNs'] == b <= row['featureReadyMonotonicNs'],
                'Invalid readiness timestamps')
        require(type(row['sourceStatusStartMonotonicNs']) is int
                and type(row['sourceStatusEndMonotonicNs']) is int
                and row['sourceStatusStartMonotonicNs'] <= a
                and row['sourceStatusStartMonotonicNs'] <= row['sourceStatusEndMonotonicNs'] <= b,
                'Invalid source status timestamps')
        require(type(row['sequenceId']) is int and row['sequenceId'] == (0 if previous is None else previous['sequenceId']+1),
                'Missing observation or sequence gap')
        if previous:
            require(a == previous['observationEndMonotonicNs'], 'Noncontiguous observation boundaries')
            require(row['cumulativeCountersStart'] == previous['cumulativeCountersEnd'], 'Counter boundary mismatch')
        require(set(row['cumulativeCountersStart']) == set(COUNTERS)
                == set(row['cumulativeCountersEnd']), 'Missing cumulative counters')
        require(all(type(row['values'][k]) in (int, float) and math.isfinite(row['values'][k])
                    and row['values'][k] >= 0 for k in GAUGES), 'Invalid gauge')
        for key, before in row['cumulativeCountersStart'].items():
            after = row['cumulativeCountersEnd'][key]
            require(all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in (before, after))
                    and after >= before, 'Invalid/reset cumulative counter')
            require(row['values'][key.replace('_total', '_per_window')] == after-before, 'Counter delta mismatch')
        previous = row
    return rows[0]['observationStartMonotonicNs']


def collection_validity(spec, result, rows, run_id, truth=None):
    """Source collection validity is independent of predictions and twin availability."""
    reasons = []
    try:
        require(result['runId'] == run_id, 'Integration run mismatch')
        require(not result['collectionErrors'] and not result['workerErrors'], 'Collection/worker failure')
        require(not result.get('invalidTrialReasons'), 'Integration technical failure')
        require(result.get('modelExecuted') is False and result.get('modelDecisionCount') == 0,
                'Collection detector must be intentionally disabled')
        require(result.get('detectorInitialized') is False, 'Unexpected detector initialization')
        start, end = result['measurementStartMonotonicNs'], result['measurementEndMonotonicNs']
        anchor = validate_observations(rows, run_id, start, end)
        require(end-start >= int(spec['durationSeconds']*1e9), 'Truncated measurement')
        if spec['mode'] != 'normal':
            require(truth is not None and truth['mode'] == spec['mode'], 'Missing/wrong workload ground truth')
            a, b = truth['actualStartMonotonicNs'], truth['actualEndMonotonicNs']
            require(type(a) is int and type(b) is int and start <= a < b <= end, 'Invalid workload timestamps')
            require(a >= anchor + int(spec['onsetSeconds']*1e9), 'Workload started before scheduled onset')
            require(max(b, a+int(spec['attributionHorizonSeconds']*1e9)) <= end,
                    'Incomplete attribution horizon')
            require(truth['opened'] > 0, 'Workload not realized: no emitted request')
        require(all(result['samplesPerStream'].get(s, 0) > 0 for s in
                    ('iot1', 'iot2', 'iot3', 'iot4', 'gw', 'service_A')), 'Missing telemetry stream')
    except (KeyError, TypeError, ValueError) as exc:
        reasons.append(str(exc))
    return dict(collectionValid=not reasons, invalidCollectionReasons=reasons,
                workloadExecutionStatus=('not_applicable_normal' if spec['mode'] == 'normal' else
                    'not_realized' if not truth or not truth.get('opened') else
                    'realized' if truth['opened'] == spec['connections'] else 'partially_realized'),
                detectionEvaluation='not_applicable_intentionally_disabled',
                twinAvailabilityIsValidityCriterion=False)
