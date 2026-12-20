"""Synthetic protocol and aggregation tests; no live workloads."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from live_rf_w6 import ServiceAggregator,validate_aggregate,FEATURES,UNITS,load_model
from test_prospective_reconstruction import fixture
from reconstruct_prospective_windows import aggregate
from pipeline import DeliverySchedule
from evaluate_live_w6 import event
from controlled_live_w6 import conflicting_pid


class LiveAggregationTests(unittest.TestCase):
    def test_process_preflight_header_empty_rows_and_conflicts(self):
        self.assertIsNone(conflicting_pid('    PID COMMAND\n 11 python3 controlled_live_w6.py\n',set()))
        self.assertEqual(conflicting_pid('PID COMMAND\n42 /usr/bin/python3 /test/topology.py\n',set()),42)
        self.assertIsNone(conflicting_pid('42 python3 topology.py\n',{42}))

    def test_exact_offline_parity_and_tail(self):
        obs,spec,ctx,_=fixture();a=ServiceAggregator('fixture-run');actual=[]
        for r in obs:
            v=a.offer(r)
            if v:actual.append(v)
        frozen,audit=aggregate(obs,spec,None,ctx,6,'sha')
        self.assertEqual(len(actual),4);self.assertEqual(a.tail()['sourceSequenceIds'],[24,25])
        for n,(x,y) in enumerate(zip(actual,frozen)):
            self.assertEqual(x['sequenceId'],n);self.assertEqual(x['sourceSequenceIds'],y['source_sequence_ids'])
            self.assertEqual([x['values'][f] for f in FEATURES],[y[f] for f in FEATURES])
            for left,right in [('featureReadyMonotonicNs','feature_available_ns'),('windowDurationNs','actual_window_duration_ns'),
                ('observationStartMonotonicNs','window_start_ns'),('observationEndMonotonicNs','window_end_ns')]:self.assertEqual(x[left],y[right])
            self.assertFalse(any('attack' in k.lower() or 'label' in k.lower() for k in x))

    def test_invalid_missing_run_or_counter_invalidates_session(self):
        for field,value in [('sequenceId',2),('runId','other'),('initialized',False),('featureReadyMonotonicNs',0)]:
            obs,_,_,_=fixture();a=ServiceAggregator('fixture-run');a.offer(obs[0]);bad=copy.deepcopy(obs[1]);bad[field]=value
            with self.assertRaises(ValueError):a.offer(bad)
            with self.assertRaisesRegex(ValueError,'invalidated'):a.offer(obs[1])
        for mutate in [lambda r:r['values'].update(accepted_connections_per_window=99),
                       lambda r:r['cumulativeCountersEnd'].update(accepted_connections_total=0),
                       lambda r:r.update(observationStartMonotonicNs=0)]:
            obs,_,_,_=fixture();a=ServiceAggregator('fixture-run');a.offer(obs[0]);mutate(obs[1])
            with self.assertRaises(ValueError):a.offer(obs[1])

    def test_partial_never_published_and_runs_independent(self):
        obs,_,_,_=fixture();a=ServiceAggregator('fixture-run')
        self.assertTrue(all(a.offer(r) is None for r in obs[:5]))
        self.assertEqual(a.next_aggregate,0)
        b=ServiceAggregator('other-run');r=copy.deepcopy(obs[0]);r['runId']='other-run'
        self.assertIsNone(b.offer(r));self.assertEqual(b.next_aggregate,0)

    def test_schema_units_order_and_constituents_rejected(self):
        obs,_,_,_=fixture();a=ServiceAggregator('fixture-run');snap=None
        for r in obs[:6]:snap=a.offer(r)
        for field,value in [('featureNames',list(reversed(FEATURES))),('featureUnits',['rate']*5),
                ('nominalWindowSeconds',1),('sourceObservationCount',5),('sourceSequenceIds',[0,1,2,4,5,6])]:
            bad=copy.deepcopy(snap);bad[field]=value
            with self.assertRaises(ValueError):validate_aggregate(bad)

    def test_model_hash_mismatch_is_fatal(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/'bad.joblib';p.write_bytes(b'not the selected model')
            with patch.dict('os.environ',EECE499_MODEL_PATH=str(p)):
                with self.assertRaisesRegex(ValueError,'checksum'):load_model()

    def test_schedule_skips_are_not_configured_losses(self):
        s=DeliverySchedule(100)
        def snap(seq):return dict(runId='r',streamId='service_A',sequenceId=seq)
        s.offer(snap(0));superseded=s.offer(snap(1));self.assertEqual(superseded['status'],'scheduling_superseded')
        ready,events=s.tick(0);self.assertEqual(events[0]['status'],'queued');self.assertEqual(ready[0]['sequenceId'],1)
        with self.assertRaisesRegex(ValueError,'epochs'):s.offer(dict(snap(2),runId='different'))

    def test_operational_stale_positive_requires_source_overlap_witness_and_deadline(self):
        obs,_,_,_=fixture();a=ServiceAggregator('fixture-run');snap=None
        for r in obs[:6]:snap=a.offer(r)
        source={r['sequenceId']:r for r in obs};attack=(2*10**9,4*10**9)
        d=dict(prediction=1,decisionEndMonotonicNs=7*10**9)
        result=event(attack,[(d,snap)],{0:snap},source)
        self.assertEqual(result['outcome'],'late')
        d['decisionEndMonotonicNs']=63*10**9
        self.assertEqual(event(attack,[(d,snap)],{0:snap},source)['outcome'],'missed')
        d['decisionEndMonotonicNs']=7*10**9
        self.assertEqual(event((7*10**9,8*10**9),[(d,snap)],{0:snap},source)['outcome'],'missed')


if __name__=='__main__':unittest.main()
