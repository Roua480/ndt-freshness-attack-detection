#!/usr/bin/env python3
"""Validate a manifest or execute ONE explicitly selected pilot in existing Mininet."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import signal
import subprocess
import sys
import time
from urllib.parse import urlsplit

from collection_contract import authorize_trial, collection_validity, digest, load_manifest, require
from experiment_trial import PROBE, append_csv, read_json


def write_new(path, document):
    with path.open('x', encoding='utf-8') as handle:
        handle.write(json.dumps(document, indent=2, allow_nan=False)+'\n')


def records(path, partial=False):
    if partial and not path.exists():
        return []
    lines = path.read_text(encoding='utf-8').splitlines(keepends=True)
    output = []
    for index, line in enumerate(lines):
        try:
            output.append(json.loads(line))
        except json.JSONDecodeError:
            if partial and index == len(lines)-1 and not line.endswith('\n'):
                break
            raise
    return output


def reserve_attempt(root, document, manifest_hash, spec, attempt):
    require(re.fullmatch(r'[A-Za-z0-9_-]{1,8}', attempt), 'Unsafe attempt identity')
    trial_root = root/document['purpose']/spec['trialId']
    trial_root.mkdir(parents=True, exist_ok=True)
    identity = dict(manifestSha256=manifest_hash, manifestCanonicalSha256=digest(document),
                    purpose=document['purpose'], trial=spec)
    lock = trial_root/'identity.json'
    try:
        write_new(lock, identity)
    except FileExistsError:
        require(read_json(lock) == identity, 'Immutable trial contract differs from prior attempt')
    path = trial_root/attempt
    path.mkdir(exist_ok=False)
    write_new(path/'manifest.json', document)
    return path


def ground_truth(spec, probe_rows):
    require(len(probe_rows) == 2, 'Incomplete workload output')
    first, last = probe_rows
    require(first['mode'] == spec['mode'], 'Probe mode mismatch')
    return dict(mode=spec['mode'], intendedConnectionCount=spec['connections'],
                intendedHoldSeconds=spec['holdSeconds'], headerIntervalSeconds=spec['headerIntervalSeconds'],
                opened=first['opened'], closed=last['closed'],
                actualStartMonotonicNs=first['firstPacketEmittedMonotonicNs'],
                actualEndMonotonicNs=last['connectionsClosedMonotonicNs'],
                keepaliveWrites=last['keepaliveWrites'], failedKeepaliveWrites=last['failedKeepaliveWrites'],
                benignCompletedRequests=last['benignCompletedRequests'],
                benignFailedRequests=last['benignFailedRequests'], requestOutcomes=last['requestOutcomes'],
                truthDefinition='sender emission and socket closure; not proof of service disruption')


def audit_requests(run_dir, start, end):
    counts = {}
    for stream in ('iot1', 'iot2', 'iot3', 'iot4'):
        rows = records(run_dir/(stream+'-benign.jsonl'))
        require(bool(rows), 'Missing legitimate client execution evidence: '+stream)
        for row in rows:
            require(start <= row['startMonotonicNs'] <= row['endMonotonicNs'], 'Invalid request timestamps')
            require(row['outcome'] in ('ok', 'timeout', 'connection_failure', 'response_failure'),
                    'Unexpected legitimate client error')
            require(row['status'] == ('ok' if row['outcome'] == 'ok' else 'failed'), 'Request status mismatch')
        # Keep straddling records for audit; do not call them in-bound service measurements.
        counts[stream] = dict(allRecorded=dict(Counter(r['outcome'] for r in rows)),
                             withinMeasurement=dict(Counter(r['outcome'] for r in rows
                                                            if r['endMonotonicNs'] <= end)))
    return counts


def provenance(root):
    def git(*args):
        from revised_workload_contract import git_as_owner
        return git_as_owner(root,*args)
    sources = ('topology.py', 'integration.py', 'pipeline.py', 'http_telemetry.py',
               'instrumented_http_server.py', 'workloads.py', 'collection_contract.py',
               'prospective_collect.py', 'experiment_trial.py', 'prospective_batch.py',
               'collection_audit.py')
    endpoint = urlsplit(os.environ.get('DITTO_URL', 'http://localhost:8080'))
    safe_endpoint = f'{endpoint.scheme}://{endpoint.hostname}' + (f':{endpoint.port}' if endpoint.port else '')
    return dict(gitCommit=git('rev-parse', 'HEAD'), branch=git('branch', '--show-current'),
                workingTreeStatus=git('status', '--short'), python=sys.version,
                platform=platform.platform(), hostname=platform.node(),
                bootId=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                sourceSha256={name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in sources},
                dittoUrl=safe_endpoint,
                detectorEnabled=False, detectorDisableReason='source dataset/pilot collection',
                synchronization=dict(updateIntervalSeconds=1, addedDelaySeconds=0, updateLoss=0),
                clock='shared host monotonic_ns; boot ID identifies epoch')


def execute_pilot(root, document, sha, spec, output, attempt, frozen_contract=None):
    require(authorize_trial(document, spec['trialId'], execute=True,
                            frozen_contract=frozen_contract) == spec, 'Trial authorization mismatch')
    require(os.geteuid() == 0, 'Mininet collection requires sudo -E in the research VM')
    require(all(os.environ.get(k) for k in ('DITTO_USERNAME', 'DITTO_PASSWORD', 'DITTO_SUBJECT')),
            'Ditto credentials/subject must already be configured; credentials are never logged')
    path = reserve_attempt(output, document, sha, spec, attempt)
    run_dir = path/'run'
    run_id = spec['trialId']+'-'+attempt
    context = dict(trialId=spec['trialId'], runId=run_id, attemptId=attempt,
                   purpose=document['purpose'], split=spec['split'], category=spec['category'],
                   manifestSha256=sha, manifestCanonicalSha256=digest(document),
                   planned=spec, provenance=provenance(root))
    write_new(path/'attempt.json', context)
    process, truth = None, None
    outcome = dict(collectionValid=False, invalidCollectionReasons=[])
    with (path/'attempt-events.jsonl').open('x', encoding='utf-8') as ledger:
        def event(status, **extra):
            ledger.write(json.dumps(dict(status=status, monotonicNs=time.monotonic_ns(),
                utc=datetime.now(timezone.utc).isoformat(), **extra), allow_nan=False)+'\n')
            ledger.flush(); os.fsync(ledger.fileno())
        event('started')
        try:
            env = dict(os.environ, EECE499_DETECTOR='0')
            command = [sys.executable, str(root/'topology.py'), '--telemetry-demo', '--ditto',
                       '--duration', str(spec['durationSeconds']), '--sample-interval', '1',
                       '--update-interval', '1', '--read-interval', '1', '--delay', '0', '--loss', '0',
                       '--seed', str(spec['seed']), '--run-id', run_id, '--output', str(run_dir)]
            with (path/'console.log').open('x', encoding='utf-8') as console:
                process = subprocess.Popen(command, cwd=root, env=env, stdout=console, stderr=subprocess.STDOUT)
                deadline = time.monotonic()+45
                while True:
                    require(process.poll() is None, 'Integration stopped before first service observation')
                    service = [r for r in records(run_dir/'collector.jsonl', partial=True)
                               if r.get('kind') == 'observation' and r.get('streamId') == 'service_A']
                    if service:
                        break
                    require(time.monotonic() < deadline, 'Service observation startup exceeded 45 seconds')
                    time.sleep(.1)
                anchor = service[0]['observationStartMonotonicNs']
                target = anchor+int(spec['onsetSeconds']*1e9)
                event('observation_anchor', observationAnchorMonotonicNs=anchor,
                      plannedWorkloadStartMonotonicNs=target)
                while time.monotonic_ns() < target:
                    require(process.poll() is None, 'Integration stopped before workload')
                    time.sleep(.02)
                if spec['mode'] != 'normal':
                    runtime = read_json(run_dir/'runtime-manifest.json')
                    require(runtime['plan']['victim']['ip'] == '10.10.2.10/24', 'Unexpected victim topology')
                    q = subprocess.run(['mnexec', '-a', str(runtime['nodes']['atk']['pid']), sys.executable,
                                        '-c', PROBE, spec['mode'], str(spec['connections']),
                                        str(spec['holdSeconds']), str(spec['headerIntervalSeconds'])],
                                       capture_output=True, text=True, timeout=spec['holdSeconds']+30)
                    (path/'probe-output.jsonl').write_text(q.stdout, encoding='utf-8')
                    # Do not persist arbitrary stderr that might contain environment details.
                    event('workload_finished', returncode=q.returncode)
                    require(q.returncode == 0, 'Namespace workload failed; inspect saved probe output')
                    truth = ground_truth(spec, records(path/'probe-output.jsonl'))
                    write_new(run_dir/'probe-ground-truth.json', truth)
                rc = process.wait(timeout=spec['durationSeconds']+35)
                result = read_json(run_dir/'integration-results.json')
                manifest = read_json(run_dir/'integration-manifest.json')
                require(manifest['randomForestEnabled'] is False, 'Detector disablement unverified')
                raw_rows = records(run_dir/'collector.jsonl')
                observed_counts = Counter(r['streamId'] for r in raw_rows if r.get('kind') == 'observation')
                require(dict(observed_counts) == result['samplesPerStream'], 'Collector/report count mismatch')
                require(all(r['runId'] == run_id for r in raw_rows), 'Collector run identity mismatch')
                service = [r for r in raw_rows
                           if r.get('kind') == 'observation' and r.get('streamId') == 'service_A']
                outcome = collection_validity(spec, result, service, run_id, truth)
                # Legacy integration exit 1 may mean insufficient twin versions/successes;
                # collection audit below independently rejects actual errors.
                require(rc in (0, 1), 'Abnormal integration exit')
                require(not result['delivery'].get('delivery_failed_or_unconfirmed', 0)
                        and not result['delivery'].get('write_unconfirmed', 0), 'Ditto publication failure')
                reads = records(run_dir/'twin-reads.jsonl')
                require(not any(r.get('kind') == 'twin_read_error' for r in reads), 'Ditto read failure')
                outcome['legitimateRequestOutcomes'] = audit_requests(run_dir,
                    result['measurementStartMonotonicNs'], result['measurementEndMonotonicNs'])
                outcome['legacyIntegrationPassed'] = result['integrationPassed']
                outcome['processReturnCode'] = rc
                if service:
                    outcome['sourceCoverage'] = dict(
                        observationCount=len(service),
                        observationAnchorMonotonicNs=anchor,
                        lastObservationEndMonotonicNs=service[-1]['observationEndMonotonicNs'],
                        minimumWindowDurationNs=min(r['windowDurationNs'] for r in service),
                        maximumWindowDurationNs=max(r['windowDurationNs'] for r in service),
                        note='Actual durations retained; nominal one-second sampling is not exact periodicity')
                if outcome['collectionValid']:
                    count = append_csv(run_dir, spec['trialId'], spec['mode'],
                        truth['actualStartMonotonicNs'] if spec['mode'] == 'attack' else None,
                        truth['actualEndMonotonicNs'] if spec['mode'] == 'attack' else None,
                        run_dir/'labeled-service-A.csv')
                    outcome['sampleCount'] = count
                write_new(run_dir/'collection-trial.json', dict(context, groundTruth=truth, validity=outcome))
        except (Exception, KeyboardInterrupt) as exc:
            outcome['collectionValid'] = False
            outcome['invalidCollectionReasons'].append(type(exc).__name__+': '+str(exc))
        finally:
            if process is not None and process.poll() is None:
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill(); process.wait(timeout=5)
                event('forced_cleanup', returncode=process.returncode)
            event('finished', **outcome)
            write_new(path/'collection-result.json', outcome)
    print(json.dumps(dict(attemptPath=str(path), **outcome), indent=2))
    return 0 if outcome['collectionValid'] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--trial-id')
    parser.add_argument('--execute', action='store_true', help='Explicitly run one pilot; never prospective trials')
    parser.add_argument('--output-root', type=Path)
    parser.add_argument('--attempt-id')
    args = parser.parse_args(argv)
    try:
        document, sha = load_manifest(args.manifest)
        spec = authorize_trial(document, args.trial_id, args.execute) if args.trial_id else None
        if not args.execute:
            print(json.dumps(dict(purpose=document['purpose'], trials=len(document['trials']),
                                  manifestSha256=sha, selected=spec, executed=False), indent=2))
            return 0
        require(spec is not None and args.output_root and args.attempt_id,
                '--execute requires --trial-id, --output-root and --attempt-id')
        return execute_pilot(Path(__file__).resolve().parent, document, sha, spec,
                             args.output_root.resolve(), args.attempt_id)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
