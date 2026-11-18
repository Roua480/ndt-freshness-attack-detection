"""Summarize actual diagnostic logs. Does not manufacture classification metrics."""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics


def records(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]


def summarize(directory):
    manifest = json.loads((directory/'integration-manifest.json').read_text(encoding='utf-8'))
    results = json.loads((directory/'integration-results.json').read_text(encoding='utf-8'))
    delivery = records(directory/'delivery.jsonl')
    reads = records(directory/'twin-reads.jsonl')
    ages = [x['observationAgeNs']/1e6 for x in reads
            if x.get('initialized') and x.get('observationAgeNs') is not None]
    if any(x < 0 for x in ages):
        raise ValueError('Negative age found; check the shared-clock contract.')
    summary = dict(runId=manifest['runId'], integrationPassed=results['integrationPassed'],
                   deliveryCounts=dict(Counter(x['status'] for x in delivery)),
                   initializedTwinReads=len(ages),
                   readErrors=sum(x.get('kind') == 'twin_read_error' for x in reads),
                   meanSampledReadAgeMs=statistics.mean(ages) if ages else None,
                   maxSampledReadAgeMs=max(ages) if ages else None,
                   medianSampledReadAgeMs=statistics.median(ages) if ages else None,
                   confirmedJsonPayloadBytes=sum(x.get('jsonPayloadBytes', 0) for x in delivery
                                                 if x['status'] == 'accepted'),
                   detectionRecall=None, falseAlertRate=None, attackToAlertDelay=None,
                   classificationStatus='not_available_no_model_or_attack_executed',
                   limits=['ages are event/read sampled, not a time-weighted AoDT estimate',
                           'JSON payload bytes exclude transport/protocol overhead and read requests',
                           'no classification, MLP compatibility, or live attack performance is measured'])
    (directory/'diagnostic-summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.directory), indent=2))
