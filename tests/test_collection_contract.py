"""Non-network collection contract tests. All records are temporary test fixtures."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import urllib.error
import http.client

from collection_contract import (authorize_trial, collection_validity, load_manifest,
                                 validate_manifest, validate_observations)
from http_telemetry import COUNTERS, GAUGES, http_observation, raw_http_provenance
from prospective_collect import (audit_requests, execute_pilot, ground_truth, main, records, reserve_attempt)
from workloads import classify_request_error, legitimate_request, probe_code
import dataset_trial
import experiment_trial

ROOT = Path(__file__).resolve().parents[1]
NS = 1_000_000_000


def fixture():
    old = dict({k: 0 for k in COUNTERS+GAUGES}, statusMonotonicNs=0)
    rows = []
    for seq in range(119):
        current = dict(old, statusMonotonicNs=(seq+1)*NS-1,
                       accepted_connections_total=seq+1)
        row = http_observation((old, seq*NS), current, (seq+1)*NS-1, (seq+1)*NS, 'r', seq)
        row.update(raw_http_provenance((old, seq*NS), current))
        rows.append(row)
        old = current
    result = dict(runId='r', measurementStartMonotonicNs=0, measurementEndMonotonicNs=120*NS,
                  collectionErrors=0, workerErrors=[], invalidTrialReasons=[],
                  detectorInitialized=False, modelExecuted=False, modelDecisionCount=0,
                  samplesPerStream={s: 119 for s in ('iot1','iot2','iot3','iot4','gw','service_A')},
                  integrationPassed=False)
    return rows, result


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.doc, self.sha = load_manifest(ROOT/'manifests/prospective-v1.json')
        self.pilot, _ = load_manifest(ROOT/'manifests/pilot-v1.json')

    def test_sixty_independent_trials_and_preserved_splits(self):
        self.assertEqual(len({r['trialId'] for r in self.doc['trials']}), 60)
        self.assertEqual(len({r['seed'] for r in self.doc['trials']}), 60)
        for category in ('normal','slow','low','medium','high'):
            rows = [r for r in self.doc['trials'] if r['category'] == category]
            self.assertEqual([sum(r['split']==s for r in rows) for s in ('train','validation','test')], [6,3,3])

    def test_identity_split_seed_and_mode_are_frozen(self):
        for field, value in [('trialId','prospective-v1-evil'), ('split','test'),
                             ('seed',99), ('mode','attack'), ('onsetSeconds',21)]:
            doc = copy.deepcopy(self.doc)
            doc['trials'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_manifest(doc)

    def test_duplicate_and_unsafe_ids_rejected(self):
        for identity in (self.doc['trials'][1]['trialId'], '../escape'):
            doc = copy.deepcopy(self.doc); doc['trials'][0]['trialId'] = identity
            with self.assertRaises(ValueError): validate_manifest(doc)

    def test_pilot_and_prospective_cannot_mix(self):
        doc = copy.deepcopy(self.pilot); doc['trials'][0]['split'] = 'train'
        with self.assertRaises(ValueError): validate_manifest(doc)
        self.assertTrue(all(r['split']=='pilot' for r in self.pilot['trials']))
        self.assertFalse({r['seed'] for r in self.pilot['trials']} & {r['seed'] for r in self.doc['trials']})

    def test_prospective_execution_including_holdout_is_locked(self):
        for row in self.doc['trials']:
            with self.assertRaisesRegex(ValueError, 'locked'):
                authorize_trial(self.doc, row['trialId'], execute=True)
        self.assertEqual(authorize_trial(self.pilot, self.pilot['trials'][0]['trialId'], True)['split'], 'pilot')

    def test_attempts_are_exclusive_and_contract_immutable(self):
        spec = self.pilot['trials'][0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = reserve_attempt(root, self.pilot, self.sha, spec, 'a01')
            with self.assertRaises(FileExistsError): reserve_attempt(root,self.pilot,self.sha,spec,'a01')
            b = reserve_attempt(root,self.pilot,self.sha,spec,'a02')
            self.assertNotEqual(a,b)
            with self.assertRaises(ValueError): reserve_attempt(root,self.pilot,'changed',spec,'a03')
            with self.assertRaises(ValueError): reserve_attempt(root,self.pilot,self.sha,spec,'../x')

    def test_validate_cli_does_not_start_subprocess(self):
        with patch('prospective_collect.subprocess.Popen') as process, patch('sys.stdout',new=io.StringIO()):
            self.assertEqual(main(['--manifest',str(ROOT/'manifests/pilot-v1.json')]),0)
            process.assert_not_called()


class ProvenanceTests(unittest.TestCase):
    def test_one_second_values_unchanged_and_raw_counters_are_separate(self):
        rows,_ = fixture(); row=rows[0]
        self.assertEqual(row['windowDurationNs'],NS)
        self.assertEqual(row['values']['accepted_connections_per_window'],1)
        self.assertEqual(row['values']['completed_requests_per_window'],0)
        self.assertNotIn('accepted_connections_total',row['values'])
        self.assertEqual(row['cumulativeCountersEnd']['accepted_connections_total'],1)
        self.assertEqual(set(row['values']),set(GAUGES)|{k.replace('_total','_per_window') for k in COUNTERS})

    def test_contiguous_observation_boundaries(self):
        rows,result=fixture()
        self.assertEqual(validate_observations(rows,'r',0,120*NS),0)
        for key,value in [('observationEndMonotonicNs',121*NS),('counterReadStartMonotonicNs',-1),
                          ('featureReadyMonotonicNs',0),('sourceStatusEndMonotonicNs',121*NS)]:
            bad=copy.deepcopy(rows);bad[0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):validate_observations(bad,'r',0,120*NS)

    def test_sequence_gaps_missing_rows_and_trial_isolation(self):
        rows,_=fixture()
        for bad in (rows[1:],rows[:5]+rows[6:]):
            with self.assertRaises(ValueError):validate_observations(bad,'r',0,120*NS)
        with self.assertRaises(ValueError):validate_observations(rows,'other',0,120*NS)

    def test_counter_reset_and_delta_validation(self):
        rows,_=fixture()
        for key,value in [('accepted_connections_total',-1),('accepted_connections_total',float('nan'))]:
            bad=copy.deepcopy(rows);bad[0]['cumulativeCountersEnd'][key]=value
            with self.assertRaises(ValueError):validate_observations(bad,'r',0,120*NS)
        rows[0]['values']['accepted_connections_per_window']=2
        with self.assertRaises(ValueError):validate_observations(rows,'r',0,120*NS)

    def test_no_twin_versions_no_incomplete_requests_or_detection_required(self):
        rows,result=fixture()
        spec=load_manifest(ROOT/'manifests/pilot-v1.json')[0]['trials'][2]
        truth=dict(mode='attack',opened=1,actualStartMonotonicNs=20*NS,actualEndMonotonicNs=26*NS)
        self.assertTrue(collection_validity(spec,result,rows,'r',truth)['collectionValid'])
        result['workerErrors']=['collector crashed']
        self.assertFalse(collection_validity(spec,result,rows,'r',truth)['collectionValid'])

    def test_bad_ground_truth_and_incomplete_horizon_rejected(self):
        rows,result=fixture();spec=load_manifest(ROOT/'manifests/pilot-v1.json')[0]['trials'][2]
        for a,b in [(19*NS,26*NS),(61*NS,67*NS),(20*NS,20*NS),(None,26*NS)]:
            truth=dict(mode='attack',opened=1,actualStartMonotonicNs=a,actualEndMonotonicNs=b)
            self.assertFalse(collection_validity(spec,result,rows,'r',truth)['collectionValid'])

    def test_detector_unexpected_execution_is_failure(self):
        rows,result=fixture();spec=load_manifest(ROOT/'manifests/pilot-v1.json')[0]['trials'][0]
        result.update(modelExecuted=True,modelDecisionCount=1)
        self.assertFalse(collection_validity(spec,result,rows,'r')['collectionValid'])

    def test_partial_journal_tail_is_only_ignored_while_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'log';p.write_text('{"a":1}\n{"unfinished":')
            self.assertEqual(records(p,partial=True),[{'a':1}])
            with self.assertRaises(ValueError):records(p)
            p.write_text('bad\n{"a":1}\n')
            with self.assertRaises(ValueError):records(p,partial=True)

    def test_closure_exclusion_and_original_csv_semantics(self):
        rows,_=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'collector.jsonl').write_text(''.join(json.dumps(dict(kind='observation',**r))+'\n' for r in rows))
            n=experiment_trial.append_csv(p,'r','attack',20*NS,26*NS+1,p/'rows.csv')
            self.assertEqual(n,118)
            import csv
            with (p/'rows.csv').open() as handle:
                output=list(csv.DictReader(handle))
            self.assertEqual(sum(int(r['label']) for r in output),6)


class RequestTests(unittest.TestCase):
    def test_legitimate_slow_protocol_with_mocked_sockets_only(self):
        class Clock:
            value = 1.0
            def sleep(self, seconds): self.value += seconds
            def monotonic(self): return self.value
            def ns(self): return int(self.value*NS)
        for response_error, expected in [(None,'ok'),(TimeoutError(),'timeout')]:
            clock=Clock(); connection=Mock()
            connection.recv.return_value=b'HTTP/1.0 200 OK\r\n'
            connection.recv.side_effect=response_error
            output=io.StringIO()
            with patch('sys.argv',['probe','legitimate-slow','1','6','2']), \
                 patch('socket.create_connection',return_value=connection), \
                 patch('time.monotonic',side_effect=clock.monotonic), \
                 patch('time.monotonic_ns',side_effect=clock.ns), \
                 patch('time.sleep',side_effect=clock.sleep),patch('sys.stdout',new=output):
                exec(compile(probe_code(),'<mocked benign slow>','exec'),{})
            first,last=[json.loads(line) for line in output.getvalue().splitlines()]
            self.assertEqual(first['opened'],1)
            self.assertLess(first['firstPacketEmittedMonotonicNs'],last['connectionsClosedMonotonicNs'])
            self.assertEqual(last['requestOutcomes'][-1]['outcome'],expected)
            self.assertIn(b'\r\nAccept-Language: en',[c.args[0] for c in connection.sendall.call_args_list])
            connection.close.assert_called_once()

    def test_shared_generators_compile_without_execution(self):
        self.assertEqual(dataset_trial.PROBE,experiment_trial.PROBE)
        self.assertEqual(dataset_trial.PROBE,probe_code())
        compile(probe_code(),'<namespace workload>','exec')

    def test_typed_failures_and_success_no_network(self):
        cases=[(TimeoutError(),'timeout'),(ConnectionRefusedError(),'connection_failure'),
               (urllib.error.URLError(TimeoutError()),'timeout'),
               (http.client.IncompleteRead(b'x',2),'response_failure')]
        for error,expected in cases:
            self.assertEqual(classify_request_error(error,'response'),expected)
        self.assertEqual(classify_request_error(http.client.RemoteDisconnected(),'connect'),'response_failure')
        self.assertEqual(classify_request_error(RuntimeError(),'connect'),'unexpected_error')
        response=Mock(status=200);response.read.return_value=b'abc'
        with patch('workloads.urllib.request.urlopen',return_value=response):
            result=legitimate_request()
        self.assertEqual((result['outcome'],result['httpStatus'],result['responseBytes']),('ok',200,3))
        response.close.assert_called_once()
        with patch('workloads.urllib.request.urlopen',side_effect=TimeoutError()):
            result=legitimate_request()
        self.assertEqual((result['outcome'],result['errorType']),('timeout','TimeoutError'))

    def test_bad_http_status_and_failed_body_are_response_failures(self):
        error=urllib.error.HTTPError('http://test.invalid',503,'unavailable',{},None)
        with patch('workloads.urllib.request.urlopen',side_effect=error):
            result=legitimate_request()
        self.assertEqual((result['outcome'],result['httpStatus']),('response_failure',503))
        response=Mock(status=200);response.read.side_effect=http.client.IncompleteRead(b'',1)
        with patch('workloads.urllib.request.urlopen',return_value=response):
            self.assertEqual(legitimate_request()['outcome'],'response_failure')


class RunnerTests(unittest.TestCase):
    def test_complete_normal_attempt_uses_disabled_detector_without_network(self):
        document,sha=load_manifest(ROOT/'manifests/pilot-v1.json')
        spec=document['trials'][0]
        rows,result=fixture()
        run_id=spec['trialId']+'-a01'
        for row in rows: row['runId']=run_id
        result.update(runId=run_id,delivery={})
        # All Mininet, socket and Ditto work is replaced by a file-writing process stub.
        def fake_popen(command, **kwargs):
            self.assertEqual(kwargs['env']['EECE499_DETECTOR'],'0')
            run=Path(command[command.index('--output')+1]);run.mkdir()
            (run/'collector.jsonl').write_text(''.join(json.dumps(dict(kind='observation',**row))+'\n'
                for row in rows)+''.join(json.dumps(dict(kind='observation',streamId=s,runId=run_id))+'\n'
                for s in ('iot1','iot2','iot3','iot4','gw') for _ in range(119)))
            (run/'integration-results.json').write_text(json.dumps(result))
            (run/'integration-manifest.json').write_text(json.dumps(dict(randomForestEnabled=False)))
            (run/'twin-reads.jsonl').write_text('')
            for s in ('iot1','iot2','iot3','iot4'):
                (run/(s+'-benign.jsonl')).write_text(json.dumps(dict(startMonotonicNs=NS,
                    endMonotonicNs=2*NS,status='failed',outcome='timeout'))+'\n')
            process=Mock();process.poll.return_value=None
            def wait(**kwargs):
                process.returncode=1
                process.poll.return_value=1
                return 1
            process.wait.side_effect=wait
            return process
        with tempfile.TemporaryDirectory() as tmp, patch('prospective_collect.os.geteuid',return_value=0,create=True), \
             patch.dict('os.environ',DITTO_USERNAME='fixture',DITTO_PASSWORD='fixture',DITTO_SUBJECT='fixture'), \
             patch('prospective_collect.provenance',return_value={'fixture':True}), \
             patch('prospective_collect.subprocess.Popen',side_effect=fake_popen) as popen, \
             patch('prospective_collect.time.monotonic_ns',return_value=200*NS), \
             patch('sys.stdout',new=io.StringIO()):
            self.assertEqual(execute_pilot(ROOT,document,sha,spec,Path(tmp),'a01'),0)
            base=Path(tmp)/'pilot'/spec['trialId']/'a01'
            final=json.loads((base/'collection-result.json').read_text())
            self.assertTrue(final['collectionValid'])
            self.assertFalse(final['legacyIntegrationPassed'])
            self.assertEqual(final['sampleCount'],119)
            events=records(base/'attempt-events.jsonl')
            self.assertEqual(events[0]['status'],'started')
            self.assertEqual(events[-1]['status'],'finished')
            popen.assert_called_once()

    def test_ground_truth_preserves_real_emission_and_failed_responses(self):
        spec=load_manifest(ROOT/'manifests/pilot-v1.json')[0]['trials'][1]
        rows=[dict(mode='legitimate-slow',opened=1,firstPacketEmittedMonotonicNs=20*NS),
              dict(closed=1,connectionsClosedMonotonicNs=35*NS,keepaliveWrites=0,failedKeepaliveWrites=0,
                   benignCompletedRequests=0,benignFailedRequests=1,requestOutcomes=[{'outcome':'timeout'}])]
        truth=ground_truth(spec,rows)
        self.assertEqual(truth['actualStartMonotonicNs'],20*NS)
        self.assertEqual(truth['requestOutcomes'][0]['outcome'],'timeout')
        with self.assertRaises(ValueError):ground_truth(spec,rows[:1])


if __name__=='__main__':
    unittest.main()
