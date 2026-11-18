#!/usr/bin/env python3
"""Isolated Mininet HTTP victim with header-wait telemetry (no attack generator)."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import statistics
import threading
import time

class Counters:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = set()
        self.pending = {}
        self.pending_lines = {}
        self.incomplete_terminated = 0
        self.accepted = 0
        self.completed = 0
        self.header_lines = 0
        self.failed = 0

    def connected(self, key):
        with self.lock:
            self.active.add(key)
            self.accepted += 1

    def waiting(self, key):
        with self.lock:
            self.pending[key] = time.monotonic_ns()
            self.pending_lines[key] = 0

    def headers_received(self, key):
        with self.lock:
            self.pending.pop(key, None)
            self.pending_lines.pop(key, None)

    def request_ended(self, key):
        with self.lock:
            if key in self.pending:
                self.incomplete_terminated += 1
                self.pending.pop(key, None)
                self.pending_lines.pop(key, None)

    def header_line_received(self, key):
        with self.lock:
            if key in self.pending:
                self.header_lines += 1
                self.pending_lines[key] += 1

    def request_completed(self):
        with self.lock:
            self.completed += 1

    def disconnected(self, key):
        with self.lock:
            if key in self.pending:
                self.incomplete_terminated += 1
            self.pending.pop(key, None)
            self.pending_lines.pop(key, None)
            self.active.discard(key)

    def snapshot(self):
        now = time.monotonic_ns()
        with self.lock:
            now = time.monotonic_ns()
            ages = [(now-t)/1e9 for t in self.pending.values()]
            lines = list(self.pending_lines.values())
            return {
                'schemaId': 'http-header-status-v3',
                'mean_incomplete_age_seconds': statistics.mean(ages) if ages else 0.0,
                'std_incomplete_age_seconds': statistics.pstdev(ages) if ages else 0.0,
                'mean_pending_header_lines': statistics.mean(lines) if lines else 0.0,
                'incomplete_requests_terminated_total': self.incomplete_terminated,
                'statusMonotonicNs': now,
                'active_http_connections': len(self.active),
                'incomplete_http_requests': len(self.pending),
                'max_incomplete_age_seconds': round(max(((now-t)/1e9 for t in self.pending.values()), default=0.0), 6),
                'accepted_connections_total': self.accepted,
                'completed_requests_total': self.completed,
                'header_lines_received_total': self.header_lines,
            }

class CountingReader:
    def __init__(self, wrapped, telemetry, key):
        self.wrapped = wrapped
        self.telemetry = telemetry
        self.key = key

    def readline(self, *args, **kwargs):
        line = self.wrapped.readline(*args, **kwargs)
        if line.endswith(b'\n'):
            self.telemetry.header_line_received(self.key)
        return line

    def __getattr__(self, name):
        return getattr(self.wrapped, name)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, telemetry, directory, **kwargs):
        self.telemetry = telemetry
        self.connection_key = id(self)
        super().__init__(*args, directory=directory, **kwargs)

    def setup(self):
        self.request.settimeout(12)
        super().setup()
        self.rfile = CountingReader(
            self.rfile, self.telemetry, self.connection_key
        )
        self.telemetry.connected(self.connection_key)

    def handle_one_request(self):
        self.telemetry.waiting(self.connection_key)
        try:
            return super().handle_one_request()
        finally:
            self.telemetry.request_ended(self.connection_key)

    def parse_request(self):
        parsed = super().parse_request()
        if parsed:
            self.telemetry.headers_received(self.connection_key)
        return parsed

    def do_GET(self):
        super().do_GET()
        self.telemetry.request_completed()

    def finish(self):
        try:
            super().finish()
        finally:
            self.telemetry.disconnected(self.connection_key)

    def log_message(self, fmt, *args):
        return

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='10.10.2.10')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--status-file', type=Path, required=True)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    stats = Counters()
    status_path = args.status_file.resolve()
    stop = threading.Event()

    def publish():
        while not stop.is_set():
            tmp = status_path.with_name(status_path.name+'.tmp')
            tmp.write_text(json.dumps(stats.snapshot())+'\n', encoding='utf-8')
            os.replace(tmp, status_path)
            stop.wait(.2)

    threading.Thread(target=publish, daemon=True).start()
    handler = partial(Handler, telemetry=stats, directory=str(args.directory))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    server.daemon_threads = True
    try:
        server.serve_forever(poll_interval=.2)
    finally:
        stop.set()
        server.server_close()

if __name__ == '__main__':
    main()
