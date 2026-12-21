import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import live_rf_w6 as live
from test_prospective_reconstruction import fixture
from reconstruct_prospective_windows import aggregate
from corrected_live_contract import read_contract,MODEL_SHA

class CorrectedLiveTests(unittest.TestCase):
    def test_one_source_offline_parity(self):
        obs,spec,ctx,_=fixture()
        with patch.object(live,'WIDTH',1),patch.object(live,'SCHEMA','http-corrected-lr-w1-v1'):
            a=live.ServiceAggregator('fixture-run');got=[a.offer(s) for s in obs]
            want,_=aggregate(obs,spec,None,ctx,1,'sha')
            self.assertEqual(len(got),len(want))
            for x,y in zip(got,want):
                self.assertEqual([x['values'][f] for f in live.FEATURES],[y[f] for f in live.FEATURES])
                self.assertEqual(x['sourceSequenceIds'],y['source_sequence_ids'])
                self.assertEqual(x['featureReadyMonotonicNs'],y['feature_available_ns'])
                self.assertEqual(x['observationStartMonotonicNs'],y['window_start_ns'])
                self.assertEqual(x['observationEndMonotonicNs'],y['window_end_ns'])
            self.assertEqual(a.tail()['sourceObservationCount'],0)
    def test_one_source_gap_run_and_schema(self):
        obs,_,_,_=fixture()
        with patch.object(live,'WIDTH',1):
            a=live.ServiceAggregator('fixture-run');snap=a.offer(obs[0])
            bad=copy.deepcopy(snap);bad['sourceSequenceIds']=[1]
            with self.assertRaises(ValueError):live.validate_aggregate(bad)
            with self.assertRaises(ValueError):a.offer(obs[2])
            with self.assertRaises(ValueError):live.ServiceAggregator('other').offer(obs[0])
    def test_strict_selection_hash(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'selection.json';p.write_text('{}')
            with self.assertRaisesRegex(ValueError,'checksum'):read_contract(p,live.FEATURES,live.UNITS)
    def test_units_threshold_and_order_contract(self):
        import corrected_live_contract as c
        record=dict(features=live.FEATURES,units=live.UNITS,nominal_window_s=1,
            classifier='LogisticRegression',model_sha256=MODEL_SHA,threshold=dict(attack_probability=.5,tie='class 0'))
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'selection.json'
            for field,value in [('units',['rate']*5),('features',list(reversed(live.FEATURES))),
                ('nominal_window_s',6),('threshold',dict(attack_probability=.6,tie='class 0'))]:
                bad=dict(record);bad[field]=value;p.write_text(json.dumps(bad))
                with patch.object(c,'SELECTION_SHA',hashlib.sha256(p.read_bytes()).hexdigest()):
                    with self.assertRaisesRegex(ValueError,'schema'):read_contract(p,live.FEATURES,live.UNITS)

if __name__=='__main__':unittest.main()
