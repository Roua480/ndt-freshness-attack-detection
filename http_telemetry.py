"""Convert instrumented HTTP status into timestamped one-second snapshots."""
import json
from pathlib import Path
import time

GAUGES = ('active_http_connections', 'incomplete_http_requests', 'max_incomplete_age_seconds', 'mean_incomplete_age_seconds', 'std_incomplete_age_seconds', 'mean_pending_header_lines')
COUNTERS = ('accepted_connections_total', 'completed_requests_total', 'header_lines_received_total', 'incomplete_requests_terminated_total')

def read_status(path):
    started = time.monotonic_ns()
    current = json.loads(Path(path).read_text(encoding='utf-8'))
    ended = time.monotonic_ns()
    if current.get('schemaId') != 'http-header-status-v3':
        raise ValueError('Unexpected HTTP status schema')
    if not all(isinstance(current.get(k), (int, float)) and current[k] >= 0 for k in GAUGES+COUNTERS):
        raise ValueError('Missing or negative HTTP status value')
    when = current.get('statusMonotonicNs')
    if not isinstance(when, int) or when > ended or ended-when > 2_000_000_000:
        raise ValueError('HTTP status file stale or timestamp invalid')
    return current, started, ended

def http_observation(previous, current, started, ended, run_id, sequence):
    if previous is None:
        return None
    old, old_read_end = previous
    duration_ns = ended-old_read_end
    if duration_ns <= 0:
        raise ValueError('Nonadvancing HTTP observation time')
    values = {k: current[k] for k in GAUGES}
    for k in COUNTERS:
        delta = current[k]-old[k]
        if delta < 0:
            raise ValueError('HTTP cumulative counter reset')
        values[k.replace('_total','_per_window')] = delta
    return {
        'runId': run_id, 'streamId':'service_A', 'sequenceId': sequence,
        'schemaId':'http-header-features-v3', 'initialized':True,
        'observationStartMonotonicNs': old_read_end,
        'observationEndMonotonicNs': ended,
        'counterReadStartMonotonicNs':started,
        'counterReadEndMonotonicNs':ended,
        'featureReadyMonotonicNs':time.monotonic_ns(),
        'windowDurationNs':duration_ns,
        'values':values,
        'sourceStatusMonotonicNs':current['statusMonotonicNs'],
        'modelInputValidated':False
    }


def raw_http_provenance(previous, current):
    """Raw journal only: do not add counters to detector values or twin payloads."""
    if previous is None:
        return {}
    old, _ = previous
    return dict(cumulativeCountersStart={k: old[k] for k in COUNTERS},
                cumulativeCountersEnd={k: current[k] for k in COUNTERS},
                sourceStatusStartMonotonicNs=old['statusMonotonicNs'],
                sourceStatusEndMonotonicNs=current['statusMonotonicNs'])
