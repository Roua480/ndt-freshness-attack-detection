"""Pure design/phase/freeze tests; no Mininet, Ditto, raw dataset or inference."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from sync_campaign_contract import build,validate,POLICY,PHASES,digest,onset_offset,planned_duration_requirement
from sync_campaign_pilot import authorize_pilot,actual_phase,verify_design,write_new
from sync_campaign_analysis import wilson,stats


class CampaignTests(unittest.TestCase):
    def test_counts_shared_baseline_fallback_subset_and_pilot_separation(self):
        full,fallback,pilot=build()
        self.assertEqual((len(full),len(fallback),len(pilot)),(200,100,6))
        self.assertEqual(sum(r['conditionId']=='B0' for r in full),20)
        self.assertEqual(fallback,[r for r in full if r['repetition']<=2])
        self.assertTrue({r['trialId'] for r in full}.isdisjoint(r['trialId'] for r in pilot))
        self.assertEqual(pilot[0]['category'],'normal')

    def test_complete_deterministic_order_and_matched_seeds(self):
        full,fallback,pilot=build();self.assertEqual((full,fallback,pilot),build())
        for category in ('normal','slow','low','medium','high'):
            for rep in range(1,5):
                self.assertEqual(len({r['seed'] for r in full if r['category']==category and r['repetition']==rep}),1)
        bases={r['seed'] for r in full};self.assertEqual(len(bases),20)
        self.assertEqual(len({s+i for s in bases for i in range(4)}),80)

    def test_four_balanced_phases_opposite_fallback(self):
        full,fallback,_=build()
        for category in ('normal','slow','low','medium','high'):
            for condition in {r['conditionId'] for r in full}:
                self.assertEqual({r['phaseFraction'] for r in full if r['conditionId']==condition and r['category']==category},set(PHASES))
                self.assertEqual({r['phaseFraction'] for r in fallback if r['conditionId']==condition and r['category']==category},{.125,.625})

    def test_grid_anchor_rule_and_horizon_budget(self):
        full,_,_=build()
        self.assertEqual(onset_offset(18,.875),69.75)
        self.assertEqual(onset_offset(24,.625),63)
        self.assertEqual(max(r['plannedOnsetOffsetSeconds'] for r in full),69.75)
        self.assertEqual(max(planned_duration_requirement(r) for r in full),168)
        self.assertTrue(all(r['plannedOnsetOffsetSeconds']+3+60<174 for r in full))

    def test_phase_uses_actual_emission_and_handles_cycle_wrap(self):
        origin=10**12;planned=origin+int(53.25*1e9)
        truth=dict(actualStartMonotonicNs=planned+int(.9e9),actualEndMonotonicNs=planned+int(15.9e9))
        p=actual_phase(origin,planned,truth,6,.875)
        self.assertAlmostEqual(p['actualPhaseFraction'],.025)
        self.assertAlmostEqual(p['onsetLatenessSeconds'],.9)
        self.assertEqual(p['actualPhaseBin'],0);self.assertEqual(p['plannedPhaseBin'],3)

    def test_main_ids_never_authorized_for_pilot_execution(self):
        full,_,pilot=build()
        with self.assertRaisesRegex(ValueError,'locked'):authorize_pilot(pilot,full[0]['trialId'])
        self.assertEqual(authorize_pilot(pilot,pilot[0]['trialId']),pilot[0])

    def test_changed_treatment_workload_or_horizon_rejected(self):
        for key,value in [('loss',.5),('connections',15),('measuredDurationSeconds',90),('plannedOnsetOffsetSeconds',1)]:
            full,fallback,pilot=build();bad=copy.deepcopy(full)
            target=next(r for r in bad if r['conditionId']=='D5' and r['category']=='medium')
            target[key]=value
            with self.assertRaises(ValueError):validate(bad,fallback,pilot)

    def test_freeze_hash_tampering_rejected_without_raw_access(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);model=root/'model.joblib';model.write_bytes(b'fixture')
            full,fallback,pilot=build()
            write_new(root/'campaign-configuration.json',dict(policy=POLICY,sourceSha256={}))
            for name,rows in [('main-full-ledger.jsonl',full),('main-fallback-ledger.jsonl',fallback),('pilot-ledger.jsonl',pilot)]:
                (root/name).write_text(''.join(json.dumps(r)+'\n' for r in rows))
            hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir() if p.name!='model.joblib'}
            write_new(root/'design-seal.json',dict(policySha256=digest(POLICY),fileSha256=hashes,mainExecutionAuthorized=False))
            with patch('sync_campaign_pilot.model_path',return_value=model),patch('sync_campaign_pilot.MODEL_SHA',hashlib.sha256(b'fixture').hexdigest()):
                verify_design(root)
                (root/'pilot-ledger.jsonl').write_text('tampered\n')
                with self.assertRaisesRegex(ValueError,'changed'):verify_design(root)

    def test_misses_have_no_imputed_delay_and_wilson_denominator(self):
        self.assertEqual(stats([])['n'],0);self.assertIsNone(stats([])['median'])
        self.assertEqual(wilson(0,0),[None,None])
        low,high=wilson(0,4);self.assertAlmostEqual(low,0);self.assertGreater(high,0)
        low,high=wilson(4,4);self.assertLess(low,1);self.assertAlmostEqual(high,1)


if __name__=='__main__':unittest.main()
