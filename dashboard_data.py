"""Read-only adapters for existing experiment journals; no Ditto or model calls."""
import json
import math
import time
from collections import Counter
from pathlib import Path

import evaluate_experiment as evaluator

FILES = ('integration-manifest.json', 'integration-results.json', 'dataset-trial.json',
         'probe-ground-truth.json', 'collector.jsonl', 'delivery.jsonl', 'twin-reads.jsonl')
CONFIG_KEYS = ('duration', 'sample_interval', 'update_interval', 'read_interval', 'delay', 'loss', 'seed', 'ditto')


def signature(root):
    result = []
    for name in FILES:
        try:
            s = (Path(root)/name).stat()
            result.append((name, s.st_mtime_ns, s.st_size))
        except OSError:
            result.append((name, None, None))
    return tuple(result)


def discover(root):
    try:
        return sorted((p for p in Path(root).iterdir() if p.is_dir() and any((p/f).exists() for f in FILES)),
                      key=lambda p: p.name, reverse=True)
    except OSError:
        return []


def read_json(path, warnings):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, UnicodeError):
        warnings.append(f'{path.name}: unavailable or incomplete JSON')
        return {}


def read_rows(path, warnings):
    rows = []
    try:
        with path.open(encoding='utf-8') as handle:
            for number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError()
                    rows.append(row)
                except ValueError:
                    warnings.append(f'{path.name}: skipped incomplete/invalid record {number}')
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError):
        warnings.append(f'{path.name}: cannot read journal')
    return rows


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def load_run(root):
    root = Path(root)
    warnings = []
    before = signature(root)
    manifest = read_json(root/'integration-manifest.json', warnings)
    result = read_json(root/'integration-results.json', warnings)
    meta = read_json(root/'dataset-trial.json', warnings)
    truth = read_json(root/'probe-ground-truth.json', warnings)
    run_id = manifest.get('runId')
    journals = {}
    for key, name in [('collector', 'collector.jsonl'), ('delivery', 'delivery.jsonl'), ('reads', 'twin-reads.jsonl')]:
        records = read_rows(root/name, warnings)
        journals[key] = [r for r in records if run_id and r.get('runId') == run_id]
        if len(journals[key]) != len(records):
            warnings.append(f'{name}: records with missing/mismatched run ID excluded from preview')
    if before != signature(root):
        warnings.append('Files changed during read; preview is provisional')
    times = [r.get(k) for records in journals.values() for r in records for k in
             ('observationEndMonotonicNs', 'readStartMonotonicNs', 'selectedMonotonicNs') if number(r.get(k))]
    origin = result.get('measurementStartMonotonicNs')
    if not number(origin):
        origin = min(times) if times else None
    return dict(root=root, manifest=manifest, result=result, meta=meta, truth=truth,
                warnings=warnings, origin=origin,
                available={key:(root/name).is_file() for key,name in
                           [('collector','collector.jsonl'),('delivery','delivery.jsonl'),('reads','twin-reads.jsonl')]},
                **journals)


def final_evaluation(root, expected_signature):
    """Delegate unchanged, strict evaluator. Never sanitize logs before final metrics."""
    if signature(root) != expected_signature:
        return None, 'Logs are changing; final evaluation deferred'
    try:
        output = evaluator.evaluate(Path(root))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        # Evaluator ValueErrors contain validation reasons, not full journal contents.
        return None, str(exc) if isinstance(exc, ValueError) else f'Incomplete or unsupported logs ({type(exc).__name__})'
    if signature(root) != expected_signature:
        return None, 'Logs changed during evaluation; final metrics withheld'
    return output, None


def disposition(data, now=None):
    result = data['result']
    if result.get('invalidTrialReasons') or result.get('integrationPassed') is False:
        return 'Invalid'
    if result and data['meta']:
        return 'Completed'
    stamps = [stamp/1e9 for _, stamp, _ in signature(data['root']) if stamp is not None]
    if stamps and (time.time() if now is None else now)-max(stamps) < 30:
        return 'Running / finalizing (inferred from file activity)'
    return 'Unavailable / stopped (no completion evidence)'


def entities(data):
    return sorted({r['streamId'] for key in ('collector', 'delivery', 'reads') for r in data[key]
                   if isinstance(r.get('streamId'), str)})


def matching(data, key, stream):
    return [r for r in data[key] if r.get('streamId') == stream]


def latest(rows, *keys):
    return max(rows, key=lambda r: next((r[k] for k in keys if number(r.get(k))), -1), default=None)


def twin_snapshot(data, stream, source):
    if source == 'Observed twin read':
        row = latest(matching(data, 'reads', stream), 'readEndMonotonicNs', 'readStartMonotonicNs')
        if row:
            observation = next((r for r in matching(data, 'collector', stream)
                                if r.get('kind') == 'observation' and r.get('sequenceId') == row.get('sequenceId')), {})
            row = dict(row)
            for key in ('observationStartMonotonicNs', 'observationEndMonotonicNs'):
                if key in observation:
                    row[key] = observation[key]
        return row, 'Values logged by the observer; not a direct current Ditto query.'
    delivery = latest([r for r in matching(data, 'delivery', stream) if r.get('status') == 'accepted'],
                      'acknowledgedMonotonicNs', 'releasedMonotonicNs')
    if not delivery:
        return None, 'No accepted publication logged.'
    identity = delivery.get('sequenceId')
    row = next((r for r in matching(data, 'collector', stream) if r.get('kind') == 'observation'
                and r.get('sequenceId') == identity), None)
    return (dict(row, acceptedMonotonicNs=delivery.get('acknowledgedMonotonicNs')) if row else None,
            'Collector values reconstructed by run/stream/sequence match to a confirmed accepted write; not a new Ditto read.')


def decisions(data):
    return [r for r in matching(data, 'reads', 'service_A') if r.get('kind') == 'twin_model_decision']


def sync_summary(data, stream=None):
    delivery = data['delivery'] if stream is None else matching(data, 'delivery', stream)
    collected = data['collector'] if stream is None else matching(data, 'collector', stream)
    counts = Counter(r.get('status') for r in delivery)
    selected = counts['queued']+counts['configured_drop']
    available = data.get('available', {})
    accepted = [r for r in delivery if r.get('status') == 'accepted']
    payload = (sum(r['jsonPayloadBytes'] for r in accepted)
               if all(number(r.get('jsonPayloadBytes')) for r in accepted) else None)
    return dict(collected=sum(r.get('kind') == 'observation' for r in collected) if available.get('collector') else None,
                queued=counts['queued'] if available.get('delivery') else None,
                accepted=counts['accepted'] if available.get('delivery') else None,
                dropped=counts['configured_drop'] if available.get('delivery') else None,
                realizedLoss=counts['configured_drop']/selected if selected else None,
                acceptedPayloadBytes=payload if available.get('delivery') else None,
                outcomes=dict(counts))


def preview_freshness(data):
    rows = decisions(data)
    ages = sorted(r['decisionObservationAgeNs']/1e9 for r in rows
                  if number(r.get('decisionObservationAgeNs')) and r['decisionObservationAgeNs'] >= 0)
    attempts = matching(data, 'reads', 'service_A')
    return dict(meanAgeSeconds=sum(ages)/len(ages) if ages else None,
                maxAgeSeconds=max(ages) if ages else None,
                p95AgeSeconds=ages[math.ceil(.95*len(ages))-1] if ages else None,
                availability=len(rows)/len(attempts) if attempts else None)


def feature_contract():
    # Read existing evaluator metadata, never unpickle or execute the trained model.
    return list(getattr(evaluator, 'FEATURES', []))


def topology_dot(plan):
    """Render recorded links, not an invented fixed topology. JSON quotes escape DOT labels."""
    q = json.dumps
    nodes = {r['name']: r for r in plan.get('clients', []) if 'name' in r}
    for r in [plan.get('victim', {}), plan.get('gateway', {})]+plan.get('switches', []):
        if r.get('name'):
            nodes[r['name']] = r
    lines = ['graph network { rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#edf5fa", fontname="Arial"];']
    for name, r in nodes.items():
        label = name+'\n'+r.get('role', '')+'\n'+r.get('ip', '')
        label += ''.join('\n'+i['name']+' '+i['ip'] for i in r.get('interfaces', []))
        lines.append(f'{q(name)} [label={q(label)}];')
    for link in plan.get('links', []):
        lines.append(f'{q(link["a"])} -- {q(link["b"])};')
    return '\n'.join(lines+['}'])
