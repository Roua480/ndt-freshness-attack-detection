"""Shared bounded testbed workloads and precise legitimate HTTP outcomes."""
import errno
import http.client
import json
import random
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path


def classify_request_error(exc, phase):
    cause = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    if isinstance(cause, (TimeoutError, socket.timeout)):
        return 'timeout'
    if isinstance(exc, urllib.error.HTTPError):
        return 'response_failure'
    if isinstance(cause, http.client.HTTPException):
        return 'response_failure'
    if isinstance(cause, (ConnectionRefusedError, ConnectionResetError,
                                               ConnectionAbortedError, socket.gaierror)):
        return 'connection_failure'
    if isinstance(cause, OSError) and cause.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH):
        return 'connection_failure'
    if isinstance(cause, OSError):
        return 'connection_failure' if phase == 'connect' else 'response_failure'
    return 'unexpected_error'


def legitimate_request():
    """Full-response background request; retain phase and typed errors."""
    start = time.monotonic_ns()
    phase, size, code = 'connect', 0, None
    response = None
    outcome, error_type = 'ok', None
    try:
        response = urllib.request.urlopen('http://10.10.2.10:8000/', timeout=2)
        code = response.status
        phase = 'response'
        size = len(response.read())
    except Exception as exc:
        outcome, error_type = classify_request_error(exc, phase), type(exc).__name__
        if isinstance(exc, urllib.error.HTTPError):
            code = exc.code
            exc.close()
    finally:
        if response is not None:
            response.close()
    return dict(startMonotonicNs=start, endMonotonicNs=time.monotonic_ns(),
                status='ok' if outcome == 'ok' else 'failed', outcome=outcome,
                phase=phase, errorType=error_type, httpStatus=code, responseBytes=size,
                successDefinition='full HTTP response read')


def run_background(seed, duration):
    rng = random.Random(seed)
    end = time.monotonic()+duration
    while time.monotonic() < end:
        print(json.dumps(legitimate_request()), flush=True)
        time.sleep(1.0+rng.uniform(0, .2))


def background_code(seed, duration):
    return (f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); "
            f"from workloads import run_background; run_background({seed!r}, {duration!r})")


def probe_code():
    return (f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})\n" + PROBE)

# Executed only in the emulated attacker's Linux network namespace.
PROBE = r'''
import json, socket, sys, time
from workloads import classify_request_error
mode, count_s, hold_s, interval_s = sys.argv[1:]
count = int(count_s); hold = float(hold_s); interval = float(interval_s)
sockets = []
request_starts = {}
request_indices = {}
first_send = None
keepalive_writes = 0
failed_writes = 0
benign_completed = 0
benign_failed = 0
request_outcomes = []
try:
    for i in range(count):
        request_start = time.monotonic_ns()
        try:
            s = socket.create_connection(('10.10.2.10', 8000), timeout=3)
            sockets.append(s)
            s.settimeout(3)
        except OSError as exc:
            request_outcomes.append(dict(connectionIndex=i, startMonotonicNs=request_start,
                endMonotonicNs=time.monotonic_ns(), phase='connect',
                outcome=classify_request_error(exc, 'connect'), errorType=type(exc).__name__))
            continue
        # Deliberately omit the empty line that terminates HTTP headers.
        try:
            s.sendall(b'GET / HTTP/1.1\r\nHost: 10.10.2.10\r\nX-Telemetry-Probe: pending')
        except OSError as exc:
            request_outcomes.append(dict(connectionIndex=i, startMonotonicNs=request_start,
                endMonotonicNs=time.monotonic_ns(), phase='send',
                outcome=classify_request_error(exc, 'send'), errorType=type(exc).__name__))
            sockets.remove(s); s.close()
            continue
        now = time.monotonic_ns()
        request_starts[id(s)] = request_start
        request_indices[id(s)] = i
        if first_send is None:
            first_send = now
    print(json.dumps({'firstPacketEmittedMonotonicNs': first_send,
                      'opened': len(sockets), 'mode': mode}), flush=True)
    deadline = time.monotonic() + hold
    if mode == 'attack':
        # Slowloris mechanism: periodically extend the unfinished header block,
        # without ever sending the final CRLF CRLF. Bounded to the testbed.
        serial = 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(interval, remaining))
            if time.monotonic() >= deadline:
                break
            serial += 1
            for s in sockets:
                try:
                    s.sendall(('\r\nX-Keepalive-%d: still-pending' % serial).encode('ascii'))
                    keepalive_writes += 1
                except OSError:
                    failed_writes += 1
    else:
        # Legitimate slow clients gradually send a header value,
        # then finish the request and receive a valid response.
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(2.0, remaining))
            if time.monotonic() < deadline:
                for s in sockets:
                    try:
                        s.sendall(b'\r\nAccept-Language: en')
                    except OSError as exc:
                        benign_failed += 1
                        request_outcomes.append(dict(connectionIndex=request_indices[id(s)],
                            startMonotonicNs=request_starts[id(s)], endMonotonicNs=time.monotonic_ns(),
                            phase='header_extension', outcome=classify_request_error(exc, 'send'),
                            errorType=type(exc).__name__))
        for i, s in enumerate(sockets):
            response_start = time.monotonic_ns()
            phase = 'send'
            outcome, error_type, status_code = 'response_failure', None, None
            try:
                s.sendall(b'\r\n\r\n')
                phase = 'response'
                status = s.recv(256).split(b'\r\n', 1)[0]
                status_fields = status.split()
                if len(status_fields) >= 2 and status_fields[1].isdigit():
                    status_code = int(status_fields[1])
                if status.startswith(b'HTTP/') and b' 200 ' in status:
                    benign_completed += 1
                    outcome, status_code = 'ok', 200
                else:
                    benign_failed += 1
            except OSError as exc:
                benign_failed += 1
                outcome, error_type = classify_request_error(exc, phase), type(exc).__name__
            request_outcomes.append(dict(connectionIndex=request_indices[id(s)],
                requestStartMonotonicNs=request_starts[id(s)], startMonotonicNs=response_start,
                endMonotonicNs=time.monotonic_ns(), phase=phase, outcome=outcome,
                httpStatus=status_code, errorType=error_type,
                successDefinition='HTTP 200 status observed; full body not measured'))
finally:
    for s in sockets:
        try: s.close()
        except OSError: pass
    print(json.dumps({'connectionsClosedMonotonicNs': time.monotonic_ns(),
                      'closed': len(sockets), 'keepaliveWrites': keepalive_writes,
                      'failedKeepaliveWrites': failed_writes,
                       'benignCompletedRequests': benign_completed,
                       'benignFailedRequests': benign_failed,
                       'requestOutcomes': request_outcomes}), flush=True)
'''
