"""Mininet counter collection, benign traffic, and optional real Ditto I/O."""
from collections import Counter
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time
import uuid

from pipeline import DittoClient, DeliverySchedule, counter_values, observation
from http_telemetry import read_status, http_observation, raw_http_provenance
from workloads import background_code
from detector_client import detector_session, DetectorError
from live_rf_w6 import ServiceAggregator,contract,validate_aggregate


def log_record(handle, record):
    handle.write(json.dumps(record, allow_nan=False)+'\n')
    handle.flush()


def read_counters(node, interface):
    start = time.monotonic_ns()
    child = node.popen(['ip', '-s', '-j', 'link', 'show', 'dev', interface],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        stdout, stderr = child.communicate(timeout=2)
    except subprocess.TimeoutExpired:
        child.kill(); child.communicate()
        raise RuntimeError('Interface counter query timed out.') from None
    end = time.monotonic_ns()
    if child.returncode:
        raise RuntimeError(f'Interface counter query failed for {interface}.')
    return counter_values(stdout.decode()), start, end


def run_demo(net, plan, directory, config):
    run_id = config['run_id'] or 'run-'+uuid.uuid4().hex[:12]
    streams = [entry['name'] for entry in plan['clients'] if entry['role'] == 'iot_device']+['gw', 'service_A']
    detector_enabled = (
        config['ditto'] and
        os.environ.get('EECE499_DETECTOR') == '1'
    )
    use_w6 = detector_enabled or config.get('service_window_observations') == 6
    if detector_enabled and config.get('service_window_observations',6)!=contract()['sourceObservationCount']:
        raise ValueError('Primary detector observation configuration mismatch')
    if use_w6 and (config['sample_interval'] != 1 or (detector_enabled and config['read_interval'] != 1)):
        raise ValueError('Frozen W6 requires nominal one-second source sampling and detector polling')
    aggregator = ServiceAggregator(run_id) if use_w6 else None
    client = None
    resources = None
    if config['ditto']:
        client = DittoClient.from_environment()
        subject = os.environ.get('DITTO_SUBJECT', '')
        resources = client.create_resources(run_id, streams, subject, plan)
    manifest = dict(runId=run_id, config=config, topology=plan, resources=resources,
                    telemetrySchema='interface-counters-v1', mlpExecuted=False,
                    attackGenerated=None, classificationMetricsAvailable=False,
                    randomForestEnabled=detector_enabled,
                    detectorSource='ditto_service_A' if detector_enabled else None,
                    clock='shared host monotonic_ns; not comparable across reboots')
    if use_w6:manifest['primaryDetectorContract']=contract()
    (directory/'integration-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    inbox = queue.Queue()
    stop = threading.Event()
    stats = Counter()
    worker_errors = []
    invalid_reasons = []
    detector_initialized = False
    start_ns = time.monotonic_ns()
    end_ns = start_ns+int(config['duration']*1e9)
    schedule = DeliverySchedule(int(config['update_interval']*1e9),
                                int(config['delay']*1e9), config['loss'],
                                config['seed'], next_due_ns=start_ns)
    if use_w6:
        # Expose the existing grid; never re-anchor it to a source group or attack.
        with (directory/'timing-origin.json').open('x',encoding='utf-8') as timing:
            json.dump(dict(runId=run_id,measurementStartMonotonicNs=start_ns,
                           plannedMeasurementEndMonotonicNs=end_ns,
                           synchronizationAnchorMonotonicNs=start_ns,
                           updateIntervalNs=schedule.interval_ns,
                           clock='shared host monotonic_ns'),timing)

    def sender():
        try:
            with (directory/'delivery.jsonl').open('w', encoding='utf-8') as log:
                while not stop.is_set():
                    while True:
                        try:
                            superseded=schedule.offer(inbox.get_nowait())
                            if superseded:
                                log_record(log,dict(superseded,runId=run_id));stats[superseded['status']]+=1
                        except queue.Empty:
                            break
                    now = time.monotonic_ns()
                    ready, events = schedule.tick(now)
                    for event in events:
                        log_record(log, dict(event, runId=run_id))
                        stats[event['status']] += 1
                    for snapshot in ready:
                        if stop.is_set() or time.monotonic_ns() >= end_ns:
                            stats['cancelled_at_horizon'] += 1
                            log_record(log, dict(runId=run_id, streamId=snapshot['streamId'],
                                                 sequenceId=snapshot['sequenceId'], status='cancelled_at_horizon'))
                            continue
                        released = time.monotonic_ns()
                        event = dict(runId=run_id, streamId=snapshot['streamId'],
                                     sequenceId=snapshot['sequenceId'],
                                     observationEndMonotonicNs=snapshot['observationEndMonotonicNs'],
                                     selectedMonotonicNs=snapshot['selectedMonotonicNs'],
                                     releasedMonotonicNs=released,
                                     releaseLatenessNs=released-snapshot['releaseDueMonotonicNs'],
                                     realizedSelectionToReleaseNs=released-snapshot['selectedMonotonicNs'])
                        event.update({k:snapshot[k] for k in ('aggregateId','sourceSequenceIds','featureReadyMonotonicNs',
                                      'observationStartMonotonicNs','releaseDueMonotonicNs','aggregateCompletedMonotonicNs') if k in snapshot})
                        if client is None:
                            outcome = dict(status='collector_only_no_ditto', confirmed=False)
                        else:
                            try:
                                outcome = client.update_snapshot(
                                    resources['device_things'][snapshot['streamId']], snapshot)
                            except Exception as exc:
                                outcome = dict(status='delivery_failed_or_unconfirmed',
                                               confirmed=False, error=str(exc))
                        stats[outcome['status']] += 1
                        log_record(log, dict(event, **outcome))
                    stop.wait(.02)
                for _, _, snapshot in schedule.pending:
                    stats['cancelled_at_horizon'] += 1
                    log_record(log, dict(runId=run_id, streamId=snapshot['streamId'],
                                         sequenceId=snapshot['sequenceId'], status='cancelled_at_horizon'))
                while not inbox.empty():
                    superseded=schedule.offer(inbox.get_nowait())
                    if superseded:log_record(log,dict(superseded,runId=run_id));stats[superseded['status']]+=1
                for stream,snapshot in schedule.latest.items():
                    if snapshot['sequenceId']>schedule.selected.get(stream,-1):
                        stats['unscheduled_at_horizon']+=1
                        log_record(log,dict(runId=run_id,streamId=stream,sequenceId=snapshot['sequenceId'],
                                            aggregateId=snapshot.get('aggregateId'),status='unscheduled_at_horizon'))
        except Exception as exc:
            worker_errors.append('sender: '+str(exc)); stop.set()

    def observer():
        nonlocal detector_initialized
        try:
            next_read = start_ns
            last_read_sequence = {}
            with detector_session(detector_enabled,expected_contract=contract() if use_w6 else None) as predict, \
                 (directory/'twin-reads.jsonl').open('w', encoding='utf-8') as log:
                detector_initialized = predict is not None
                while not stop.is_set():
                    now = time.monotonic_ns()
                    if now < next_read:
                        stop.wait(min(.1, (next_read-now)/1e9)); continue
                    next_read = now+int(config['read_interval']*1e9)
                    for stream, thing in resources['device_things'].items():
                        if stop.is_set(): break
                        read_begin = time.monotonic_ns()
                        try:
                            snapshot, _ = client.read_snapshot(thing)
                            read_end = time.monotonic_ns()
                            if snapshot.get('runId') != run_id:
                                raise RuntimeError('Twin observation belongs to another run epoch.')
                            initialized = snapshot.get('initialized', False)
                            age = read_end-snapshot['observationEndMonotonicNs'] if initialized else None
                            if age is not None and age < 0:
                                raise RuntimeError('Negative observation age; clock contract failed.')
                            event = dict(kind='twin_read_not_model_decision', runId=run_id,
                                         streamId=stream, sequenceId=snapshot.get('sequenceId'),
                                         readStartMonotonicNs=read_begin, readEndMonotonicNs=read_end,
                                         observationAgeNs=age, initialized=initialized,
                                         values=snapshot.get('values'), counters=snapshot.get('counters'),
                                         prediction=None,
                                         detectorStatus='not_applicable' if stream != 'service_A' else
                                         'uninitialized' if not initialized else 'disabled')
                            if initialized:
                                event.update({key:snapshot[key] for key in (
                                    'aggregateId','sourceSequenceIds','observationStartMonotonicNs',
                                    'observationEndMonotonicNs','featureReadyMonotonicNs','schemaId',
                                    'nominalWindowSeconds','sourceObservationCount','featureNames','featureUnits','aggregateCompletedMonotonicNs') if key in snapshot})
                                event['repeatedObservation']=last_read_sequence.get(stream)==snapshot['sequenceId']
                                last_read_sequence[stream]=snapshot['sequenceId']

                            if predict is not None and stream == 'service_A' and initialized:
                                if use_w6:
                                    try:validate_aggregate(snapshot)
                                    except ValueError as exc:raise DetectorError(str(exc)) from exc
                                decision_begin = time.monotonic_ns()

                                result = predict(snapshot if use_w6 else snapshot['values'])
                                decision_end = time.monotonic_ns()

                                event.update(
                                    kind='twin_model_decision',
                                    prediction=result['prediction'],
                                    attackScore=result['attackScore'],
                                    detectorStatus='executed',
                                    detectorSource='ditto_service_A',
                                    decisionStartMonotonicNs=decision_begin,
                                    decisionEndMonotonicNs=decision_end,
                                    inferenceDurationNs=decision_end-decision_begin,
                                    decisionObservationAgeNs=decision_end-snapshot['observationEndMonotonicNs']
                                )
                                if use_w6:
                                    event['modelSha256']=result['modelSha256']
                                    event['featureReadyToDecisionNs']=decision_end-snapshot['featureReadyMonotonicNs']
                                if decision_end > end_ns:
                                    event.update(kind='decision_outside_measurement',detectorStatus='outside_measurement')
                        except DetectorError:
                            raise
                        except Exception as exc:
                            event = dict(kind='twin_read_error', runId=run_id, streamId=stream,
                                         error=str(exc), readStartMonotonicNs=read_begin)
                        log_record(log, event)
        except Exception as exc:
            if detector_enabled:
                invalid_reasons.append('Detector observer failed: '+str(exc))
            worker_errors.append('observer: '+str(exc)); stop.set()

    threads = [threading.Thread(target=sender, name='telemetry-delivery')]
    if client:
        threads.append(threading.Thread(target=observer, name='twin-observer'))
    children, logs = [], []
    cpu_begin = time.process_time_ns()
    collection_errors = 0
    previous = {}
    sequence = Counter()
    samples = Counter()
    try:
        with tempfile.TemporaryDirectory(prefix='eece499-benign-') as temp:
            Path(temp, 'index.html').write_text('eece499-benign-response\n'+'x'*4096, encoding='utf-8')
            server_log = (directory/'benign-server.log').open('w', encoding='utf-8'); logs.append(server_log)
            children.append(net['victim'].popen(
                ['python3', '-u', str(Path(__file__).with_name('instrumented_http_server.py')),
                 '--host', '10.10.2.10', '--port', '8000',
                 '--directory', temp, '--status-file', str(directory/'http-status.json')],
                stdout=server_log, stderr=subprocess.STDOUT))
            for _ in range(50):
                if (directory/'http-status.json').exists():
                    break
                time.sleep(.1)
            else:
                raise RuntimeError('HTTP status file was not created; inspect benign-server.log')
            for i, stream in enumerate(streams):
                if stream in ('gw', 'service_A'): continue
                log = (directory/(stream+'-benign.jsonl')).open('w', encoding='utf-8'); logs.append(log)
                # Low-rate HTTP activity is a benign integration workload, not a realistic-IoT claim.
                workload = background_code(config['seed']+i, config['duration'])
                children.append(net[stream].popen(['python3', '-u', '-c', workload],
                                                 stdout=log, stderr=subprocess.STDOUT))
            for thread in threads: thread.start()
            next_sample = start_ns
            with (directory/'collector.jsonl').open('w', encoding='utf-8') as log, \
                 (directory/'service-aggregates.jsonl').open('x',encoding='utf-8') as aggregates_log:
                while time.monotonic_ns() < end_ns and not stop.is_set():
                    now = time.monotonic_ns()
                    if now < next_sample:
                        stop.wait(min(.05, (next_sample-now)/1e9)); continue
                    lateness = now-next_sample
                    interval = int(config['sample_interval']*1e9)
                    next_sample += ((now-next_sample)//interval+1)*interval
                    for stream in streams:
                        try:
                            if stream == 'service_A':
                                values, begin, end = read_status(directory/'http-status.json')
                                raw = raw_http_provenance(previous.get(stream), values)
                                snap = http_observation(previous.get(stream), values, begin, end,
                                                        run_id, sequence[stream])
                                previous[stream] = values, end
                                interface = 'victim-http-status'
                            else:
                                raw = {}
                                node = net[stream]
                                interface = 'gw-eth0' if stream == 'gw' else str(node.defaultIntf())
                                values, begin, end = read_counters(node, interface)
                                snap = observation(previous.get(stream), values, begin, end,
                                                   run_id, stream, sequence[stream])
                                previous[stream] = values, end
                            if snap:
                                if use_w6 and snap['featureReadyMonotonicNs']>end_ns:
                                    continue
                                snap['interface'] = interface
                                snap['samplingLatenessNs'] = lateness
                                sequence[stream] += 1; samples[stream] += 1
                                log_record(log, dict(kind='observation', **snap, **raw))
                                if stream == 'service_A' and aggregator:
                                    aggregate=aggregator.offer(dict(snap,**raw))
                                    if aggregate:
                                        aggregate['aggregateCompletedMonotonicNs']=time.monotonic_ns()
                                        log_record(aggregates_log,dict(kind='completed_aggregate',**aggregate))
                                        inbox.put(aggregate)
                                else:
                                    inbox.put(snap)
                            else:
                                log_record(log, dict(kind='initial_counter_baseline', streamId=stream,
                                                     runId=run_id, counters=values, readEndMonotonicNs=end))
                        except Exception as exc:
                            collection_errors += 1; previous.pop(stream, None)
                            log_record(log, dict(kind='collection_error', streamId=stream,
                                                 runId=run_id, error=str(exc)))
                            if stream == 'service_A' and aggregator:
                                invalid_reasons.append('Service aggregation/source failed: '+str(exc));stop.set()
                if aggregator:log_record(aggregates_log,aggregator.tail())
            stop.set()
            for thread in threads:
                thread.join(timeout=15)
                if thread.is_alive():
                    worker_errors.append(thread.name+' failed to stop in time')
            for child in children:
                child.terminate()
                try: child.wait(timeout=3)
                except subprocess.TimeoutExpired: child.kill(); child.wait()
            children.clear()
    finally:
        stop.set()
        for thread in threads:
            if thread.ident and thread.is_alive(): thread.join(timeout=15)
        for child in children:
            child.terminate()
            try: child.wait(timeout=3)
            except subprocess.TimeoutExpired: child.kill(); child.wait()
        for log in logs: log.close()
    finished = time.monotonic_ns()
    benign_successes = {}
    for stream in streams:
        if stream in ('gw', 'service_A'): continue
        path = directory/(stream+'-benign.jsonl')
        try:
            records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]
            benign_successes[stream] = sum(x.get('status') == 'ok' for x in records)
        except (OSError, ValueError):
            benign_successes[stream] = 0
    confirmed_by_stream = Counter()
    for line in (directory/'delivery.jsonl').read_text(encoding='utf-8').splitlines():
        record = json.loads(line)
        if record.get('status') == 'accepted': confirmed_by_stream[record['streamId']] += 1
    read_versions = {stream: set() for stream in streams}
    model_decisions = 0
    twin_read_errors = 0
    read_path = directory/'twin-reads.jsonl'
    if read_path.exists():
        for line in read_path.read_text(encoding='utf-8').splitlines():
            record = json.loads(line)
            if record.get('kind')=='twin_read_error':twin_read_errors+=1
            if record.get('kind') == 'twin_model_decision':
                model_decisions += 1
            if record.get('initialized'):
                read_versions[record['streamId']].add(record['sequenceId'])
    if detector_enabled and not detector_initialized:
        invalid_reasons.append('Detector initialization unsuccessful')
    if use_w6 and twin_read_errors:invalid_reasons.append('Unexpected twin read errors: '+str(twin_read_errors))
    intended_unavailability=bool(use_w6 and not model_decisions and aggregator.next_aggregate>0
        and not confirmed_by_stream['service_A'] and (config['loss']>0 or config['delay']>0)
        and (stats['configured_drop'] or stats['cancelled_at_horizon']))
    if detector_enabled and not model_decisions and not intended_unavailability:
        invalid_reasons.append('Detector executed no inference decisions')
    result = dict(runId=run_id, samplesPerStream=dict(samples), delivery=dict(stats),
                  measurementStartMonotonicNs=start_ns,
                  measurementEndMonotonicNs=min(end_ns, finished),
                  detectorInitialized=detector_initialized,
                  invalidTrialReasons=invalid_reasons,
                  collectionErrors=collection_errors, workerErrors=worker_errors,
                  parentProcessCpuNs=time.process_time_ns()-cpu_begin,
                  elapsedMonotonicNs=finished-start_ns,
                  modelExecuted=bool(model_decisions),
                  modelDecisionCount=model_decisions,
                  attackGenerated=None,
                  confirmedDittoUpdates=stats['accepted'],
                  confirmedUpdatesPerStream=dict(confirmed_by_stream),
                  observedTwinVersionsPerStream={key: len(val) for key, val in read_versions.items()},
                  successfulBenignRequestsPerHost=benign_successes,
                  note='Integration results; detection metrics computed separately.')
    if aggregator:
        result.update(completedServiceAggregates=aggregator.next_aggregate,
                      incompleteServiceAggregateSources=len(aggregator.pending),
                      twinReadErrors=twin_read_errors,
                      noInferenceDueToConfiguredUnavailability=intended_unavailability)
    result['integrationPassed'] = bool(client and all(confirmed_by_stream[s] >= 2 for s in streams)
                                      and all(len(read_versions[s]) >= 2 for s in streams)
                                      and all(x > 0 for x in benign_successes.values())
                                      and not collection_errors and not worker_errors and not invalid_reasons
                                      and not stats['delivery_failed_or_unconfirmed']
                                      and not stats['write_unconfirmed'])
    if use_w6:
        # Integration validity does not require intended delay/loss to yield decisions or twin versions.
        result['integrationPassed']=bool(client and all(x>0 for x in benign_successes.values())
            and not collection_errors and not worker_errors and not invalid_reasons
            and not any(stats[k] for k in ('delivery_failed_or_unconfirmed','write_unconfirmed','concurrent_change_rejected')))
    (directory/'integration-results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))
    if client:
        return 0 if result['integrationPassed'] else 1
    return 0 if samples and not collection_errors and not worker_errors else 1

