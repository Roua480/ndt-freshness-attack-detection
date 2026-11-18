import copy
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest
from urllib.parse import unquote

from pipeline import (DeliverySchedule, DittoClient, DittoError,
                      counter_values, observation)


class CounterTests(unittest.TestCase):
    def test_measured_interval_and_counter_deltas(self):
        counters = {f'{d}_{k}': 20 for d in ('rx', 'tx')
                    for k in ('bytes', 'packets', 'dropped', 'errors')}
        old = {key: 10 for key in counters}
        sample = observation((old, 1_000_000_000), counters, 2_900_000_000,
                             3_000_000_000, 'run1', 'iot1', 0)
        self.assertEqual(sample['windowDurationNs'], 2_000_000_000)
        self.assertEqual(sample['values']['tx_bytes_per_second'], 5)
        self.assertFalse(sample['modelInputValidated'])

    def test_reset_and_nonadvancing_clock_rejected(self):
        with self.assertRaises(ValueError):
            observation(({'tx_bytes': 10}, 10), {'tx_bytes': 1}, 19, 20, 'r', 's', 0)
        with self.assertRaises(ValueError):
            observation(({'tx_bytes': 10}, 10), {'tx_bytes': 11}, 10, 10, 'r', 's', 0)

    def test_stats64_and_legacy_stats_parse(self):
        counts = dict(bytes=1, packets=2, dropped=0, errors=0)
        for name in ('stats', 'stats64'):
            self.assertEqual(counter_values(json.dumps([
                {name: dict(rx=counts, tx=counts)}]))['tx_packets'], 2)
        with self.assertRaises(ValueError):
            counter_values('[]')


def snapshot(seq, stream='iot1'):
    return dict(runId='test', streamId=stream, sequenceId=seq,
                observationEndMonotonicNs=100+seq, initialized=True,
                values={'packets': seq}, modelInputValidated=False)


class ScheduleTests(unittest.TestCase):
    def test_newest_snapshot_selected(self):
        schedule = DeliverySchedule(10)
        schedule.offer(snapshot(0)); schedule.offer(snapshot(2)); schedule.offer(snapshot(1))
        ready, events = schedule.tick(0)
        self.assertEqual([x['sequenceId'] for x in ready], [2])
        self.assertEqual(events[0]['status'], 'queued')
        self.assertEqual(schedule.tick(10)[0], [])

    def test_dropped_snapshot_is_not_retried(self):
        schedule = DeliverySchedule(10, loss=1)
        schedule.offer(snapshot(0))
        ready, events = schedule.tick(0)
        self.assertEqual(ready, [])
        self.assertEqual(events[0]['status'], 'configured_drop')
        self.assertEqual(schedule.tick(10), ([], []))

    def test_queued_older_snapshot_survives_later_selection(self):
        schedule = DeliverySchedule(10, delay_ns=30)
        schedule.offer(snapshot(0)); self.assertEqual(schedule.tick(0)[0], [])
        schedule.offer(snapshot(1)); schedule.tick(10)
        self.assertEqual([x['sequenceId'] for x in schedule.tick(30)[0]], [0])
        self.assertEqual([x['sequenceId'] for x in schedule.tick(40)[0]], [1])

    def test_late_schedule_does_not_burst(self):
        schedule = DeliverySchedule(10, next_due_ns=100)
        schedule.offer(snapshot(1))
        ready, events = schedule.tick(136)
        self.assertEqual(len(ready), 1)
        self.assertEqual(schedule.next_due_ns, 140)
        self.assertEqual(events[0]['schedulingLatenessNs'], 36)

    def test_seeded_drops_reproducible_given_same_offers(self):
        def run():
            schedule = DeliverySchedule(10, loss=.4, seed=7)
            output = []
            for i in range(10):
                schedule.offer(snapshot(i)); output.extend(schedule.tick(i*10)[1])
            return output
        self.assertEqual(run(), run())

    def test_invalid_configuration(self):
        for args in [(0, 0, 0), (1, -1, 0), (1, 0, 2)]:
            with self.assertRaises(ValueError):
                DeliverySchedule(*args)


class DittoContractTests(unittest.TestCase):
    """Real loopback HTTP requests against an explicitly fake Ditto contract server."""
    @classmethod
    def setUpClass(cls):
        cls.state = {}
        cls.bump_before_put = False
        outer = cls

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, status, body=None, revision=1):
                self.send_response(status)
                self.send_header('ETag', f'"{revision}"')
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                if body is not None:
                    self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                key = unquote(self.path)
                item = outer.state.get(key)
                if not item:
                    return self.answer(404)
                self.answer(200, item['body'], item['revision'])

            def do_PUT(self):
                key = unquote(self.path)
                payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                old = outer.state.get(key)
                if self.headers.get('If-None-Match') == '*' and old:
                    return self.answer(412)
                if '/features/telemetry' in key:
                    if outer.bump_before_put and old:
                        old['revision'] += 1
                    if not old or self.headers.get('If-Match') != f'"{old["revision"]}"':
                        return self.answer(412)
                revision = old['revision']+1 if old else 1
                outer.state[key] = dict(body=payload, revision=revision)
                if '/things/' in key and '/features/' not in key and 'features' in payload:
                    outer.state[key+'/features/telemetry'] = dict(
                        body=copy.deepcopy(payload['features']['telemetry']), revision=1)
                self.answer(204 if old else 201)

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def setUp(self):
        self.state.clear(); type(self).bump_before_put = False
        self.client = DittoClient(f'http://127.0.0.1:{self.server.server_port}', 'test', 'test')
        self.ids = self.client.create_resources('test', ['iot1'], 'nginx:test', {})
        self.thing = self.ids['device_things']['iot1']

    def test_create_write_read_and_reject_older_update(self):
        outcome = self.client.update_snapshot(self.thing, snapshot(2))
        self.assertTrue(outcome['confirmed'])
        self.assertEqual(outcome['status'], 'accepted')
        self.assertEqual(self.client.update_snapshot(self.thing, snapshot(1))['status'],
                         'obsolete_or_duplicate')
        current, _ = self.client.read_snapshot(self.thing)
        self.assertEqual(current['sequenceId'], 2)

    def test_run_id_collision_does_not_overwrite(self):
        with self.assertRaises(DittoError):
            self.client.create_resources('test', ['iot1'], 'nginx:test', {})

    def test_different_clock_epoch_rejected(self):
        bad = snapshot(0); bad['runId'] = 'other'
        with self.assertRaises(DittoError):
            self.client.update_snapshot(self.thing, bad)

    def test_different_stream_rejected(self):
        with self.assertRaises(DittoError):
            self.client.update_snapshot(self.thing, snapshot(0, stream='iot2'))

    def test_etag_conflict_does_not_overwrite_or_retry(self):
        type(self).bump_before_put = True
        self.assertEqual(self.client.update_snapshot(self.thing, snapshot(0))['status'],
                         'concurrent_change_rejected')
        current, _ = self.client.read_snapshot(self.thing)
        self.assertEqual(current['sequenceId'], -1)


if __name__ == '__main__':
    unittest.main()
