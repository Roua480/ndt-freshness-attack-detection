"""Diagnostic telemetry and controlled delivery. No ML inference or attack code."""
import base64
import copy
import heapq
import json
import math
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field


class DittoError(RuntimeError):
    pass


class DittoClient:
    def __init__(self, url, username, password, timeout=3):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            raise ValueError('Ditto URL must be http:// or https:// with a host.')
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('Use environment credentials, not credentials/query strings in the URL.')
        if not username or not password:
            raise ValueError('DITTO_USERNAME and DITTO_PASSWORD are required.')
        self.url = url.rstrip('/')
        self.timeout = timeout
        self.auth = 'Basic '+base64.b64encode((username+':'+password).encode()).decode()

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get('DITTO_URL', 'http://localhost:8080'),
                   os.environ.get('DITTO_USERNAME', ''), os.environ.get('DITTO_PASSWORD', ''))

    def request(self, method, path, payload=None, headers=None):
        data = None if payload is None else json.dumps(payload, allow_nan=False).encode()
        hdr = dict(Authorization=self.auth, Accept='application/json')
        if data is not None:
            hdr['Content-Type'] = 'application/json'
        hdr.update(headers or {})
        req = urllib.request.Request(self.url+'/api/2/'+path, data=data, headers=hdr, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None, dict(response.headers)
        except urllib.error.HTTPError as exc:
            # Do not dump credentials, response bodies, or HTTP request headers into logs.
            if exc.code in (404, 412):
                return exc.code, None, dict(exc.headers)
            raise DittoError(f'{method} {path}: HTTP {exc.code}') from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise DittoError(f'{method} {path}: connection failed ({type(exc).__name__})') from None

    @staticmethod
    def encoded(value):
        return urllib.parse.quote(value, safe='')

    def create_resources(self, run_id, streams, subject, topology_plan):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', run_id):
            raise ValueError('Run ID must contain 1-64 letters, digits, hyphens, or underscores.')
        if ':' not in subject or not subject.strip():
            raise ValueError('Set DITTO_SUBJECT to the subject used by your deployed authentication.')
        policy_id = f'eece499:{run_id}-policy'
        policy = {'entries': {'owner': {
            'subjects': {subject: {'type': 'EECE499 experiment owner'}},
            'resources': {'thing:/': {'grant': ['READ', 'WRITE'], 'revoke': []},
                          'policy:/': {'grant': ['READ', 'WRITE'], 'revoke': []}}}}}
        code, _, _ = self.request('PUT', 'policies/'+self.encoded(policy_id), policy,
                                   {'If-None-Match': '*'})
        if code != 201:
            raise DittoError('Run policy already exists or could not be created; use a new run ID.')
        ids = {}
        for stream in streams:
            thing_id = f'eece499:{run_id}-{stream}'
            body = {'policyId': policy_id,
                    'attributes': {'runId': run_id, 'subsetId': 'A', 'deviceId': stream,
                                   'representation': ('http-header-features' if stream == 'service_A' else 'diagnostic-interface-counters'),
                                   'modelInputValidated': False},
                    'features': {'telemetry': {'properties': {
                        'runId': run_id, 'streamId': stream, 'sequenceId': -1,
                        'initialized': False, 'schemaId': ('http-header-features-v3' if stream == 'service_A' else 'interface-counters-v1'),
                        'values': None}}}}
            code, _, _ = self.request('PUT', 'things/'+self.encoded(thing_id), body,
                                       {'If-None-Match': '*'})
            if code != 201:
                raise DittoError('Device Thing creation failed; existing state was not overwritten.')
            ids[stream] = thing_id
        network_id = f'eece499:{run_id}-network'
        code, _, _ = self.request('PUT', 'things/'+self.encoded(network_id),
                                   {'policyId': policy_id, 'attributes': {
                                       'runId': run_id, 'configurationOnly': True,
                                       'topology': topology_plan}}, {'If-None-Match': '*'})
        if code != 201:
            raise DittoError('Network Thing creation failed.')
        return dict(policy_id=policy_id, network_thing_id=network_id, device_things=ids)

    def read_snapshot(self, thing_id):
        path = 'things/'+self.encoded(thing_id)+'/features/telemetry'
        code, body, headers = self.request('GET', path)
        if code != 200 or not isinstance(body, dict) or 'properties' not in body:
            raise DittoError('Expected telemetry feature not found.')
        etag = next((v for k, v in headers.items() if k.lower() == 'etag'), None)
        if not etag:
            raise DittoError('Telemetry ETag missing; cannot safely apply the update guard.')
        return body['properties'], etag

    def update_snapshot(self, thing_id, snapshot):
        current, etag = self.read_snapshot(thing_id)
        if current.get('runId') != snapshot['runId']:
            raise DittoError('Refusing update across different run epochs.')
        if current.get('streamId') != snapshot['streamId']:
            raise DittoError('Refusing update across different observation streams.')
        if current.get('sequenceId', -1) >= snapshot['sequenceId']:
            return dict(status='obsolete_or_duplicate', confirmed=False)
        payload = copy.deepcopy(snapshot)
        payload['ingestionSentMonotonicNs'] = time.monotonic_ns()
        path = 'things/'+self.encoded(thing_id)+'/features/telemetry'
        code, _, _ = self.request('PUT', path, {'properties': payload}, {'If-Match': etag})
        if code == 412:
            return dict(status='concurrent_change_rejected', confirmed=False)
        if code not in (201, 204):
            raise DittoError('Unexpected telemetry update response.')
        ack = time.monotonic_ns()
        stored, _ = self.read_snapshot(thing_id)
        confirmed = (stored.get('runId') == payload['runId']
                     and stored.get('streamId') == payload['streamId']
                     and stored.get('sequenceId') == payload['sequenceId']
                     and stored.get('values') == payload['values'])
        return dict(status='accepted' if confirmed else 'write_unconfirmed',
                    confirmed=confirmed, acknowledgedMonotonicNs=ack,
                    ingestionSentMonotonicNs=payload['ingestionSentMonotonicNs'],
                    confirmedMonotonicNs=time.monotonic_ns(),
                    jsonPayloadBytes=len(json.dumps({'properties': payload}, allow_nan=False).encode()))


def counter_values(ip_link_output):
    rows = json.loads(ip_link_output)
    if len(rows) != 1:
        raise ValueError('Expected exactly one interface record.')
    row = rows[0]
    stats = row.get('stats64') or row.get('stats')
    if not stats:
        raise ValueError('ip output does not contain interface statistics.')
    result = {}
    for direction in ('rx', 'tx'):
        for key in ('bytes', 'packets', 'dropped', 'errors'):
            value = stats[direction][key]
            if not isinstance(value, int) or value < 0:
                raise ValueError('Interface counters must be nonnegative integers.')
            result[f'{direction}_{key}'] = value
    return result


def observation(previous, counters, read_start_ns, read_end_ns, run_id, stream, sequence):
    if read_end_ns < read_start_ns:
        raise ValueError('Invalid observation read bounds.')
    if previous is None:
        return None
    old, old_end = previous
    elapsed = read_end_ns-old_end
    if elapsed <= 0:
        raise ValueError('Observation clock must advance.')
    deltas = {key: counters[key]-old[key] for key in counters}
    if any(value < 0 for value in deltas.values()):
        raise ValueError('Counter reset detected; establish a new baseline.')
    seconds = elapsed/1e9
    values = {key+'_delta': val for key, val in deltas.items()}
    for key in ('rx_bytes', 'tx_bytes', 'rx_packets', 'tx_packets'):
        values[key+'_per_second'] = deltas[key]/seconds
    return dict(runId=run_id, streamId=stream, sequenceId=sequence,
                schemaId='interface-counters-v1', initialized=True,
                observationStartMonotonicNs=old_end, observationEndMonotonicNs=read_end_ns,
                counterReadStartMonotonicNs=read_start_ns,
                counterReadEndMonotonicNs=read_end_ns,
                featureReadyMonotonicNs=time.monotonic_ns(),
                windowDurationNs=elapsed, counters=counters, values=values,
                modelInputValidated=False)


@dataclass
class DeliverySchedule:
    interval_ns: int
    delay_ns: int = 0
    loss: float = 0
    seed: int = 42
    next_due_ns: int = 0
    latest: dict = field(default_factory=dict)
    selected: dict = field(default_factory=dict)
    pending: list = field(default_factory=list)
    serial: int = 0

    def __post_init__(self):
        if self.interval_ns <= 0 or self.delay_ns < 0 or not 0 <= self.loss <= 1:
            raise ValueError('Invalid synchronization interval, delay, or loss.')
        self.rng = random.Random(self.seed)

    def offer(self, snapshot):
        stream = snapshot['streamId']
        old = self.latest.get(stream)
        if old is not None and old['runId']!=snapshot['runId']:
            raise ValueError('Delivery schedule cannot mix run epochs')
        if old is None or snapshot['sequenceId'] > old['sequenceId']:
            self.latest[stream] = copy.deepcopy(snapshot)
            if old is not None and old['sequenceId']>self.selected.get(stream,-1):
                return dict(streamId=stream,sequenceId=old['sequenceId'],
                            aggregateId=old.get('aggregateId'),status='scheduling_superseded',
                            supersededBySequenceId=snapshot['sequenceId'],offeredMonotonicNs=time.monotonic_ns())
        return None

    def tick(self, now_ns):
        events = []
        if now_ns >= self.next_due_ns:
            # Skip missed opportunities rather than bursting/replaying old schedules.
            scheduled = self.next_due_ns
            self.next_due_ns += ((now_ns-self.next_due_ns)//self.interval_ns+1)*self.interval_ns
            for stream, snapshot in sorted(self.latest.items()):
                seq = snapshot['sequenceId']
                if seq <= self.selected.get(stream, -1):
                    continue
                self.selected[stream] = seq
                event = dict(streamId=stream, sequenceId=seq, selectedMonotonicNs=now_ns,
                             scheduledOpportunityMonotonicNs=scheduled,
                             schedulingLatenessNs=now_ns-scheduled)
                event.update({k:snapshot[k] for k in ('aggregateId','sourceSequenceIds','featureReadyMonotonicNs',
                              'observationStartMonotonicNs','observationEndMonotonicNs','aggregateCompletedMonotonicNs') if k in snapshot})
                if self.rng.random() < self.loss:
                    events.append(dict(event, status='configured_drop'))
                    continue
                payload = copy.deepcopy(snapshot)
                payload.update(event)
                payload['releaseDueMonotonicNs'] = now_ns+self.delay_ns
                self.serial += 1
                heapq.heappush(self.pending, (now_ns+self.delay_ns, self.serial, payload))
                events.append(dict(event, status='queued'))
        ready = []
        while self.pending and self.pending[0][0] <= now_ns:
            _, _, payload = heapq.heappop(self.pending)
            ready.append(payload)
        return ready, events


def finite_positive(text):
    number = float(text)
    if not math.isfinite(number) or number <= 0:
        raise ValueError('Expected a finite positive value.')
    return number
