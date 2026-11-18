"""Classify recorded twin reads by age; never infer attacks or modify Ditto."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from statistics import mean


def classify(record, threshold_seconds):
    if not math.isfinite(threshold_seconds) or threshold_seconds <= 0:
        raise ValueError('Threshold must be finite and greater than zero.')
    if record.get('kind') == 'twin_read_error':
        return 'read_error', None
    if record.get('kind') != 'twin_read_not_model_decision':
        return 'invalid_record', None
    if record.get('initialized') is False:
        return 'uninitialized', None
    if record.get('initialized') is not True:
        return 'invalid_record', None
    age = record.get('observationAgeNs')
    if (isinstance(age, bool) or not isinstance(age, (int, float))
            or not math.isfinite(age) or age < 0):
        return 'invalid_record', None
    seconds = age / 1e9
    return ('stale' if seconds > threshold_seconds else 'within_threshold'), seconds


def summarize(directory, threshold_seconds):
    # Empty/missing logs are not evidence of zero warnings.
    if not math.isfinite(threshold_seconds) or threshold_seconds <= 0:
        raise ValueError('Threshold must be finite and greater than zero.')
    manifest = json.loads((directory / 'integration-manifest.json').read_text(encoding='utf-8'))
    run_id = manifest['runId']
    resources = manifest.get('resources') or {}
    expected = set(resources.get('device_things', {}))
    if not expected:
        raise ValueError('This report requires a Ditto run with declared observation streams.')
    counters = {stream: Counter() for stream in sorted(expected)}
    ages = {stream: [] for stream in sorted(expected)}
    for number, line in enumerate((directory / 'twin-reads.jsonl').read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get('runId') != run_id:
            raise ValueError(f'Line {number}: record belongs to another run.')
        stream = record.get('streamId')
        if stream not in expected:
            raise ValueError(f'Line {number}: undeclared stream.')
        status, age = classify(record, threshold_seconds)
        counters[stream][status] += 1
        if age is not None:
            ages[stream].append(age)
    streams = {}
    statuses = ('within_threshold', 'stale', 'uninitialized', 'read_error', 'invalid_record')
    for stream in sorted(expected):
        counts = {key: counters[stream][key] for key in statuses}
        valid = counts['within_threshold'] + counts['stale']
        streams[stream] = {
            'status': 'reads_present' if sum(counts.values()) else 'no_reads',
            'counts': counts,
            'staleFractionOfValidReads': counts['stale'] / valid if valid else None,
            'meanReadAgeSeconds': mean(ages[stream]) if ages[stream] else None,
            'maxReadAgeSeconds': max(ages[stream]) if ages[stream] else None,
        }
    return {
        'runId': run_id,
        'thresholdSeconds': threshold_seconds,
        'rule': 'stale iff recorded observation age > threshold; equality is within threshold',
        'streams': streams,
        'limits': [
            'Offline classification of recorded twin reads; not a live warning service.',
            'Threshold is an analysis choice, not a validated attack threshold.',
            'Fractions count valid reads, not time spent stale or independent observations.',
            'Repeated reads of the same snapshot remain separate read events.',
            'Read errors, uninitialized state and invalid records are separate from stale state.',
            'No attack predictions or model metrics are produced.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directories', nargs='+', type=Path)
    parser.add_argument('--threshold-seconds', required=True, type=float)
    args = parser.parse_args()
    try:
        reports = [summarize(path, args.threshold_seconds) for path in args.directories]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f'Cannot produce freshness report: {exc}\n')
    print(json.dumps(reports, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
